"""Rung 2: write FAILURE-{timestamp}.md to <OneDrive>/work-journal/."""
from __future__ import annotations

import os
import traceback
from datetime import datetime, timezone
from pathlib import Path

from work_journal.journal.onedrive import JOURNAL_SUBDIR, resolve_onedrive_root
from work_journal.notify._sanitize import sanitize_for_notification


def _atomic_write(path: Path, content: str) -> None:
    """Atomic temp+replace; same pattern as journal/writer.py but for standalone files."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(content)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def notify_onedrive_failure_md(
    error: BaseException,
    run_id: str,
    *,
    env: dict[str, str] | None = None,
    now: datetime | None = None,
) -> Path:
    """Write a per-incident FAILURE-*.md to OneDrive root.

    Returns the path written. Raises if OneDrive is unreachable (per OneDriveOffline);
    the ladder catches and cascades to rung 3.
    """
    root = resolve_onedrive_root(env=env)
    ts = (now if now is not None else datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H%M%S")
    target = root / JOURNAL_SUBDIR / f"FAILURE-{ts}.md"
    trace = "".join(traceback.format_exception(type(error), error, error.__traceback__))
    sanitized_trace = sanitize_for_notification(trace)
    sanitized_msg = sanitize_for_notification(str(error))
    content = (
        f"# work-journal failure\n\n"
        f"- run_id: {run_id}\n"
        f"- timestamp_utc: {ts}\n"
        f"- error: {sanitized_msg}\n\n"
        f"```\n{sanitized_trace}\n```\n"
    )
    _atomic_write(target, content)
    return target
