"""Rung 3: Windows Event Log via eventcreate.exe (no extra deps)."""
from __future__ import annotations

import subprocess
from typing import Callable

from work_journal.notify._sanitize import sanitize_for_notification

EVENT_SOURCE = "WorkJournal"
EVENT_ID = "1000"
EVENT_LOG = "APPLICATION"
SUBPROCESS_TIMEOUT_SEC = 10
MAX_MESSAGE_CHARS = 500


def notify_event_log(
    error: BaseException,
    run_id: str,
    *,
    run: Callable = subprocess.run,
) -> None:
    """Write an ERROR event to Windows APPLICATION log via eventcreate.exe.

    Source `WorkJournal` is auto-registered on first use. ID 1000 (must be 1-1000 range).
    Message capped at 500 chars (Windows hard limit is much higher but stay terse).
    """
    sanitized = sanitize_for_notification(str(error))
    msg = f"work-journal failure (run {run_id}): {sanitized}"
    if len(msg) > MAX_MESSAGE_CHARS:
        msg = msg[: MAX_MESSAGE_CHARS - 3] + "..."
    run(
        [
            "eventcreate.exe",
            "/T", "ERROR",
            "/ID", EVENT_ID,
            "/L", EVENT_LOG,
            "/SO", EVENT_SOURCE,
            "/D", msg,
        ],
        check=True,
        timeout=SUBPROCESS_TIMEOUT_SEC,
        capture_output=True,
        encoding="utf-8",
    )
