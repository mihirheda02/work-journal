"""Copilot CLI session source — emits one ActivityItem(kind=coding_session) per session dir in window.

Discovery: ~/.copilot/session-state/<uuid>/{events.jsonl, workspace.yaml}.
The UUID directory does NOT encode the cwd (unlike Claude Code) — workspace.yaml
carries `cwd` explicitly. Use it.

Drops (D-13, parallel to claude.py):
  - workspace.yaml.updated_at outside (start_utc, end_utc) window
  - events.jsonl size > MAX_FILE_BYTES (200MB)
  - zero user.message entries (abandoned session)
  - missing/unparseable workspace.yaml

Payload (D-14, with payload.tool="copilot"):
  tool, project_path, session_start_ts, session_end_ts, intent, files_modified,
  commands_run, prompt_count.

Schema is undocumented and may drift across copilotVersion values (RESEARCH.md
confidence: HIGH on top-level event types, MEDIUM on per-event payload shapes).
Defensive parsing absorbs unknown fields per SESS-05.

NOTE on JSONL streaming: the shared `_jsonl.py` helper is owned by plan 02-04
(parallel wave). To keep this module self-contained at write time, a minimal
defensive line-by-line reader is inlined here (`_stream_jsonl`). When 02-04
lands, this can be swapped to `from work_journal.sources._jsonl import
stream_jsonl` without behavioral change — the same BOM/partial-line/oversized
tolerances are honored here.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml
from dateutil.parser import isoparse

from work_journal.obs import get_logger
from work_journal.sources.base import ActivityItem, FetchResult, FetchStats

log = get_logger(__name__)

INTENT_MAX_CHARS = 500
LIST_CAP = 50
ACTIVE_SESSION_MTIME_WINDOW_SEC = 60.0
MAX_FILE_BYTES = 200 * 1024 * 1024  # 200MB — D-13 oversized-file drop
MAX_LINE_BYTES = 1 * 1024 * 1024    # 1MB — SESS-03 oversized-line drop

# Schema-drift tolerance for tool.execution_start events (Copilot CLI 1.0.39+).
# Names lowercased before matching.
_SHELL_TOOLS = {"powershell", "bash", "cmd", "sh", "shell"}
_EDITOR_TOOLS = {
    "edit",
    "write",
    "multiedit",
    "notebookedit",
    "str_replace_editor",
    "create",
    "patch",
}
UTF8_BOM = b"\xef\xbb\xbf"


def _default_copilot_root() -> Path:
    return Path.home() / ".copilot" / "session-state"


def _stream_jsonl(path: Path) -> Iterator[dict]:
    """Defensive line-by-line JSONL reader.

    - Strips a leading UTF-8 BOM on the first line.
    - Skips the trailing line if it does not end in a newline (partial write).
    - Skips lines larger than MAX_LINE_BYTES.
    - Skips blank lines and JSON parse errors silently.
    - Yields only dict entries (other JSON shapes are skipped).

    Will be replaced by `work_journal.sources._jsonl.stream_jsonl` once plan
    02-04 merges; the surface contract is identical.
    """
    try:
        with path.open("rb") as f:
            data = f.read()
    except OSError:
        return
    if not data:
        return
    if data.startswith(UTF8_BOM):
        data = data[len(UTF8_BOM):]
    # Detect partial last line: file does NOT end with \n -> drop the trailing
    # incomplete line.
    trailing_complete = data.endswith(b"\n")
    raw_lines = data.split(b"\n")
    # split leaves an empty trailing element if data ended with \n; drop it.
    if trailing_complete and raw_lines and raw_lines[-1] == b"":
        raw_lines = raw_lines[:-1]
    elif not trailing_complete and raw_lines:
        # Last element is incomplete -> drop it.
        raw_lines = raw_lines[:-1]

    for line in raw_lines:
        if not line.strip():
            continue
        if len(line) > MAX_LINE_BYTES:
            continue
        try:
            obj = json.loads(line.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            continue
        if isinstance(obj, dict):
            yield obj


@dataclass
class CopilotSource:
    root: Path = field(default_factory=_default_copilot_root)
    name: str = "copilot"

    def fetch(self, window: tuple[datetime, datetime]) -> FetchResult:
        start, end = window
        dropped: dict[str, int] = {}
        items: list[ActivityItem] = []
        try:
            if not self.root.exists():
                log.info("copilot.root_missing", root=str(self.root))
                return _empty_ok(self.name, dropped)

            for session_dir in self.root.iterdir():
                if not session_dir.is_dir():
                    continue
                events_path = session_dir / "events.jsonl"
                workspace_path = session_dir / "workspace.yaml"
                if not events_path.exists() or not workspace_path.exists():
                    _bump(dropped, "missing_session_files")
                    continue
                item = self._process_session(
                    events_path, workspace_path, start, end, dropped
                )
                if item is not None:
                    items.append(item)
        except Exception as exc:  # pragma: no cover - defensive whole-source guard
            log.error(
                "copilot.fetch_failed",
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

        return FetchResult(
            items=items,
            stats=FetchStats(
                source_name=self.name,
                raw_count=len(items) + sum(dropped.values()),
                kept_count=len(items),
                dropped_breakdown=dropped,
                fetch_status="ok",
                error=None,
            ),
        )

    def _process_session(
        self,
        events_path: Path,
        workspace_path: Path,
        start: datetime,
        end: datetime,
        dropped: dict[str, int],
    ) -> ActivityItem | None:
        # Read workspace.yaml first — cheap window filter.
        try:
            ws = yaml.safe_load(workspace_path.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError) as e:
            log.warning(
                "copilot.workspace_yaml_unparseable",
                path=str(workspace_path),
                error=str(e),
            )
            _bump(dropped, "workspace_yaml_unparseable")
            return None
        if not isinstance(ws, dict):
            _bump(dropped, "workspace_yaml_unparseable")
            return None

        updated_at = _parse_iso(ws.get("updated_at"))
        if updated_at is None:
            _bump(dropped, "workspace_yaml_missing_updated_at")
            return None
        if not (start <= updated_at < end):
            _bump(dropped, "outside_window")
            return None

        # Prefer git_root over cwd when present (per test contract).
        project_path = ws.get("git_root") or ws.get("cwd")
        if not isinstance(project_path, str):
            _bump(dropped, "workspace_yaml_missing_cwd")
            return None

        try:
            stat = events_path.stat()
        except OSError:
            _bump(dropped, "stat_failed")
            return None

        if stat.st_size > MAX_FILE_BYTES:
            log.warning(
                "copilot.events_too_large",
                path=str(events_path),
                size=stat.st_size,
            )
            _bump(dropped, "file_too_large")
            return None

        mtime = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc)
        now_utc = datetime.now(timezone.utc)
        read_path = events_path
        tmp_path: Path | None = None
        if (now_utc - mtime).total_seconds() < ACTIVE_SESSION_MTIME_WINDOW_SEC:
            fd, tmp_str = tempfile.mkstemp(suffix=".jsonl", prefix="wj-copilot-")
            os.close(fd)
            tmp_path = Path(tmp_str)
            try:
                shutil.copy2(events_path, tmp_path)
                read_path = tmp_path
            except OSError as e:
                log.warning(
                    "copilot.snapshot_failed",
                    path=str(events_path),
                    error=str(e),
                )
                _bump(dropped, "snapshot_failed")
                if tmp_path.exists():
                    tmp_path.unlink(missing_ok=True)
                return None

        try:
            return self._roll_up(read_path, ws, project_path, dropped)
        finally:
            if tmp_path is not None:
                tmp_path.unlink(missing_ok=True)

    def _roll_up(
        self,
        events_path: Path,
        ws: dict[str, Any],
        project_path: str,
        dropped: dict[str, int],
    ) -> ActivityItem | None:
        user_messages: list[tuple[datetime, str]] = []
        files_modified: list[str] = []
        commands_run: list[str] = []
        session_start: datetime | None = None
        session_end: datetime | None = None
        prompt_count = 0

        for entry in _stream_jsonl(events_path):
            etype = entry.get("type")
            ts_raw = entry.get("timestamp")
            ts = _parse_iso(ts_raw) if isinstance(ts_raw, str) else None
            data = entry.get("data") or {}
            if not isinstance(data, dict):
                data = {}

            if ts is not None:
                if session_start is None or ts < session_start:
                    session_start = ts
                if session_end is None or ts > session_end:
                    session_end = ts

            if etype == "user.message":
                # Copilot CLI 1.0.39+ uses data.content; legacy/test fixtures use data.text.
                text = data.get("content") or data.get("text")
                if isinstance(text, str):
                    prompt_count += 1
                    if ts is not None:
                        user_messages.append((ts, text))

            elif etype == "shell_completed":
                cmd = data.get("command")
                if isinstance(cmd, str):
                    commands_run.append(cmd)

            elif etype == "file":
                # `file` events represent context-changed-by-file.
                fp = data.get("path") or data.get("file_path")
                if isinstance(fp, str):
                    files_modified.append(fp)

            elif etype == "tool.execution_start":
                # Schema drifts across copilotVersion. Real shape (1.0.39+ + agency wrapper):
                #   data.toolName + data.arguments.{file_path,path,command}
                # Legacy/fixture shape:
                #   data.path / data.file_path / data.input.{file_path,path}
                tool_name = data.get("toolName") or data.get("tool_name") or ""
                tool_name_lc = tool_name.lower() if isinstance(tool_name, str) else ""
                args = data.get("arguments") if isinstance(data.get("arguments"), dict) else {}

                if tool_name_lc and tool_name_lc in _SHELL_TOOLS:
                    cmd = args.get("command") if args else None
                    if not isinstance(cmd, str):
                        cmd = data.get("command")
                    if isinstance(cmd, str):
                        commands_run.append(cmd)
                else:
                    # Treat as file-modifying tool if name matches editor set,
                    # otherwise still try to extract a file_path defensively for
                    # unknown tools that happen to carry one (no-op if absent).
                    fp = None
                    if args:
                        fp = args.get("file_path") or args.get("path")
                    if not isinstance(fp, str):
                        fp = data.get("path") or data.get("file_path")
                    if not isinstance(fp, str):
                        tinp = data.get("input") or {}
                        if isinstance(tinp, dict):
                            cand = tinp.get("file_path") or tinp.get("path")
                            if isinstance(cand, str):
                                fp = cand
                    if isinstance(fp, str) and (
                        not tool_name_lc or tool_name_lc in _EDITOR_TOOLS
                    ):
                        files_modified.append(fp)

            # All other event types ignored (SESS-05 schema-drift tolerance).

        if prompt_count == 0:
            _bump(dropped, "abandoned_session")
            return None

        files_modified = _dedup_cap(files_modified, LIST_CAP)
        commands_run = _dedup_cap(commands_run, LIST_CAP)

        if user_messages:
            _, longest = max(user_messages, key=lambda t: len(t[1]))
            intent = longest[:INTENT_MAX_CHARS]
        else:
            intent = ""

        # session_end_ts: prefer events.jsonl's last timestamp; fall back to
        # workspace.yaml.updated_at.
        ws_updated_at = _parse_iso(ws.get("updated_at"))
        ws_created_at = _parse_iso(ws.get("created_at"))
        session_end = session_end or ws_updated_at
        session_start = session_start or ws_created_at or session_end

        payload: dict[str, Any] = {
            "tool": "copilot",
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


def _parse_iso(raw: Any) -> datetime | None:
    if isinstance(raw, datetime):
        dt = raw
    elif isinstance(raw, str):
        try:
            dt = isoparse(raw)
        except (ValueError, TypeError):
            return None
    else:
        return None
    return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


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
