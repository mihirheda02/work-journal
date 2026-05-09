"""Claude Code session source - emits one ActivityItem(kind=coding_session) per JSONL file in window.

Discovery: ~/.claude/projects/<encoded-cwd>/*.jsonl (path-encoded directory name is LOSSY -
`:`, `\\`, `/` all collapse to `-`, so we MUST source project_path from the JSONL `cwd` field,
not the directory name).

Drops (D-13):
  - file mtime outside (start_utc, end_utc) window
  - file size > MAX_FILE_BYTES (200MB) - log + skip
  - zero user-prompt entries (abandoned session)

Payload (D-14): tool, project_path, session_start_ts, session_end_ts, intent,
files_modified, commands_run, prompt_count. NO raw assistant outputs, NO tool_results.

Sidechain caveat: entries with isSidechain=True contribute to commands_run/files_modified
but NOT to prompt_count (they're derived, not user-authored).

Active-session race (Pitfall #7): if a file's mtime is within the last 60s, snapshot
via shutil.copy2 to a temp file before parsing - avoids torn reads while another
Claude Code instance is appending.
"""
from __future__ import annotations

import os
import shutil
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dateutil.parser import isoparse

from work_journal.obs import get_logger
from work_journal.sources._jsonl import MAX_FILE_BYTES, stream_jsonl
from work_journal.sources.base import ActivityItem, FetchResult, FetchStats

log = get_logger(__name__)

INTENT_MAX_CHARS = 500
LIST_CAP = 50
ACTIVE_SESSION_MTIME_WINDOW_SEC = 60.0

EDIT_TOOL_NAMES = {"Edit", "Write", "NotebookEdit"}
BASH_TOOL_NAMES = {"Bash"}


def _default_claude_root() -> Path:
    return Path.home() / ".claude" / "projects"


@dataclass
class ClaudeSource:
    """Source adapter that emits one coding_session ActivityItem per JSONL session file in window."""

    root: Path = field(default_factory=_default_claude_root)
    name: str = "claude"

    def fetch(self, window: tuple[datetime, datetime]) -> FetchResult:
        start, end = window
        dropped: dict[str, int] = {}
        items: list[ActivityItem] = []
        try:
            if not self.root.exists():
                log.info("claude.root_missing", root=str(self.root))
                return _empty_ok(self.name, dropped)

            for jsonl_path in self.root.glob("*/*.jsonl"):
                item = self._process_file(jsonl_path, start, end, dropped)
                if item is not None:
                    items.append(item)
        except Exception as exc:  # programming error or unforeseen IO at glob level
            log.error(
                "claude.fetch_failed",
                error=str(exc),
                error_type=type(exc).__name__,
            )
            return FetchResult(
                items=[],
                stats=FetchStats(
                    source_name=self.name,
                    raw_count=0,
                    kept_count=0,
                    dropped_breakdown=dropped,
                    fetch_status="failed",
                    error=str(exc),
                ),
            )

        raw_count = len(items) + sum(dropped.values())
        return FetchResult(
            items=items,
            stats=FetchStats(
                source_name=self.name,
                raw_count=raw_count,
                kept_count=len(items),
                dropped_breakdown=dropped,
                fetch_status="ok",
                error=None,
            ),
        )

    def _process_file(
        self,
        path: Path,
        start: datetime,
        end: datetime,
        dropped: dict[str, int],
    ) -> ActivityItem | None:
        try:
            stat = path.stat()
        except OSError:
            _bump(dropped, "stat_failed")
            return None

        mtime = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc)
        if not (start <= mtime < end):
            _bump(dropped, "outside_window")
            return None

        if stat.st_size > MAX_FILE_BYTES:
            log.warning("claude.file_too_large", path=str(path), size=stat.st_size)
            _bump(dropped, "file_too_large")
            return None

        # Snapshot if actively being written (mtime within last 60s).
        # Comparison is filesystem-clock vs filesystem-mtime, NOT a window decision.
        now_utc = datetime.now(timezone.utc)
        read_path = path
        tmp_path: Path | None = None
        if (now_utc - mtime).total_seconds() < ACTIVE_SESSION_MTIME_WINDOW_SEC:
            fd, tmp_str = tempfile.mkstemp(suffix=".jsonl", prefix="wj-claude-")
            os.close(fd)
            tmp_path = Path(tmp_str)
            try:
                shutil.copy2(path, tmp_path)
                read_path = tmp_path
            except OSError as e:
                log.warning("claude.snapshot_failed", path=str(path), error=str(e))
                _bump(dropped, "snapshot_failed")
                if tmp_path.exists():
                    tmp_path.unlink(missing_ok=True)
                return None

        try:
            return self._roll_up(read_path, mtime, dropped)
        finally:
            if tmp_path is not None:
                tmp_path.unlink(missing_ok=True)

    def _roll_up(
        self,
        path: Path,
        mtime: datetime,
        dropped: dict[str, int],
    ) -> ActivityItem | None:
        project_path: str | None = None
        user_prompts: list[tuple[datetime | None, str]] = []
        files_modified: list[str] = []
        commands_run: list[str] = []
        session_start: datetime | None = None
        session_end: datetime | None = None
        prompt_count = 0

        for entry in stream_jsonl(path):
            if not isinstance(entry, dict):
                continue

            ts = _parse_ts(entry.get("timestamp"))

            cwd = entry.get("cwd")
            if isinstance(cwd, str) and project_path is None:
                project_path = cwd

            if ts is not None:
                if session_start is None or ts < session_start:
                    session_start = ts
                if session_end is None or ts > session_end:
                    session_end = ts

            etype = entry.get("type")
            msg = entry.get("message")
            role = msg.get("role") if isinstance(msg, dict) else None
            content = msg.get("content") if isinstance(msg, dict) else None
            is_sidechain = bool(entry.get("isSidechain", False))

            # User prompt (NOT slash-command preamble, NOT sidechain).
            if (
                etype == "user"
                and role == "user"
                and isinstance(content, str)
                and not content.startswith("<command-message>")
                and not is_sidechain
            ):
                prompt_count += 1
                user_prompts.append((ts, content))

            # Tool-use blocks live inside assistant message.content as a list of blocks.
            # Sidechain assistant entries also contribute commands/files (per RESEARCH.md).
            if etype == "assistant" and isinstance(content, list):
                for block in content:
                    if not isinstance(block, dict):
                        continue
                    if block.get("type") != "tool_use":
                        continue
                    tname = block.get("name")
                    binp = block.get("input")
                    if not isinstance(binp, dict):
                        continue
                    if tname in EDIT_TOOL_NAMES:
                        fp = binp.get("file_path")
                        if isinstance(fp, str):
                            files_modified.append(fp)
                    elif tname in BASH_TOOL_NAMES:
                        cmd = binp.get("command")
                        if isinstance(cmd, str):
                            commands_run.append(cmd)

        if prompt_count == 0:
            _bump(dropped, "abandoned_session")
            return None

        if project_path is None:
            # No cwd seen - fall back to parent dir of the jsonl, but flag it.
            _bump(dropped, "missing_cwd_field")
            project_path = str(path.parent)

        files_modified = _dedup_cap(files_modified, LIST_CAP)
        commands_run = _dedup_cap(commands_run, LIST_CAP)

        # intent = longest user-prompt content (first one wins on ties), trimmed.
        if user_prompts:
            longest = max(user_prompts, key=lambda t: len(t[1]))[1]
            intent = longest[:INTENT_MAX_CHARS]
        else:
            intent = ""

        # Fall back to file mtime when entries lack timestamps.
        session_end = session_end or mtime
        session_start = session_start or session_end

        payload: dict[str, Any] = {
            "tool": "claude",
            "project_path": project_path,
            "session_start_ts": session_start,
            "session_end_ts": session_end,
            "intent": intent,
            "files_modified": files_modified,
            "commands_run": commands_run,
            "prompt_count": prompt_count,
        }

        return ActivityItem(
            kind="coding_session",
            source=self.name,
            occurred_at=session_end,
            payload=payload,
        )


def _parse_ts(raw: Any) -> datetime | None:
    if not isinstance(raw, str):
        return None
    try:
        ts = isoparse(raw)
    except (ValueError, TypeError):
        return None
    if ts.tzinfo is None:
        return ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(timezone.utc)


def _empty_ok(name: str, dropped: dict[str, int]) -> FetchResult:
    return FetchResult(
        items=[],
        stats=FetchStats(
            source_name=name,
            raw_count=0,
            kept_count=0,
            dropped_breakdown=dropped,
            fetch_status="ok",
            error=None,
        ),
    )


def _bump(d: dict[str, int], key: str) -> None:
    d[key] = d.get(key, 0) + 1


def _dedup_cap(seq: list[str], cap: int) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for s in seq:
        if s in seen:
            continue
        seen.add(s)
        out.append(s)
        if len(out) >= cap:
            break
    return out
