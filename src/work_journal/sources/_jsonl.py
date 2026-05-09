"""Defensive line-by-line JSONL reader shared by claude.py and copilot.py.

Mitigates Pitfall #7 (JSONL traps) and the file/line size caps from D-13:
  - Open with encoding='utf-8-sig' so a leading UTF-8 BOM is consumed silently.
  - Iterate line-by-line; per-line try/except -> log + skip on JSONDecodeError.
  - Skip any line longer than MAX_LINE_BYTES; log a warning with line number.
  - Skip the final line if it is unterminated (no trailing newline) AND fails to
    parse - a session that's mid-write commonly produces a half-flushed last line.
  - Caller checks file size before opening (helper exposes MAX_FILE_BYTES constant).
  - On the file being locked / unreadable: callers should `shutil.copy2` to a temp
    first if mtime is within the last 60s. The helper itself does NOT take that
    snapshot - keeping snapshot policy with the caller lets it tune per-source
    (claude vs copilot).
"""
from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from work_journal.obs import get_logger

log = get_logger(__name__)

MAX_LINE_BYTES = 1 * 1024 * 1024       # 1 MB per line
MAX_FILE_BYTES = 200 * 1024 * 1024     # 200 MB per file (D-13)


def stream_jsonl(path: Path) -> Iterator[dict[str, Any]]:
    """Yield each parseable line of `path` as a dict. Skip-with-log on every failure.

    Caller is expected to have already checked `path.stat().st_size <= MAX_FILE_BYTES`
    and (for active sessions where mtime is recent) snapshotted to a temp file.
    """
    try:
        f = open(path, "r", encoding="utf-8-sig", errors="replace")
    except OSError as e:
        log.warning("jsonl.open_failed", path=str(path), error=str(e))
        return

    last_line_terminated = True
    try:
        with f:
            for line_no, raw in enumerate(f, start=1):
                last_line_terminated = raw.endswith("\n")
                line = raw.rstrip("\n").rstrip("\r")
                if not line:
                    continue
                if len(line.encode("utf-8", errors="ignore")) > MAX_LINE_BYTES:
                    log.warning(
                        "jsonl.line_too_large",
                        path=str(path),
                        line_no=line_no,
                        bytes=len(line),
                    )
                    continue
                try:
                    parsed = json.loads(line)
                except json.JSONDecodeError as e:
                    # If this is the last line and it's not newline-terminated,
                    # treat as a partial-write tail. The end-of-file logger below
                    # will note the partial-line skip.
                    if not last_line_terminated:
                        log.debug(
                            "jsonl.parse_failed_possible_partial",
                            path=str(path),
                            line_no=line_no,
                            error=str(e),
                        )
                    else:
                        log.warning(
                            "jsonl.parse_failed",
                            path=str(path),
                            line_no=line_no,
                            error=str(e),
                        )
                    continue
                if isinstance(parsed, dict):
                    yield parsed
                else:
                    log.warning(
                        "jsonl.non_object_line",
                        path=str(path),
                        line_no=line_no,
                        type=type(parsed).__name__,
                    )
    except OSError as e:
        log.warning("jsonl.read_failed", path=str(path), error=str(e))
        return

    if not last_line_terminated:
        log.info("jsonl.partial_last_line_skipped", path=str(path))
