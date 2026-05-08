"""Atomic monthly markdown writer for OneDrive.

Pattern (per JOUR-03 + RESEARCH Subsystem 2):
  1. acquire per-month exclusive lock (msvcrt.locking on .lock sibling file)
  2. read whole file (with errno-22 retry for OneDrive Files-On-Demand hydration)
  3. check line-anchored idempotency on `## YYYY-MM-DD` header (JOUR-05)
  4. splice new section in memory
  5. write to .tmp.{pid} sibling, fsync
  6. os.replace(.tmp, target) - atomic rename
  7. release lock

NEVER open the journal file in append mode - would race with OneDrive sync on placeholder files.
"""
from __future__ import annotations

import logging
import msvcrt
import os
import time
from datetime import date
from pathlib import Path

log = logging.getLogger(__name__)

DAY_HEADER_PREFIX = "## "
READ_RETRY_ATTEMPTS = 3
READ_RETRY_BASE_DELAY_SEC = 0.5
ONEDRIVE_HYDRATING_ERRNO = 22  # OSError errno 22 (Invalid argument) during FilesOnDemand download


def _read_with_filesondemand_retry(path: Path) -> str:
    """Read file as UTF-8; retry up to 3x on errno 22 (OneDrive Files-On-Demand hydration)."""
    last_err: OSError | None = None
    for attempt in range(READ_RETRY_ATTEMPTS):
        try:
            return path.read_text(encoding="utf-8")
        except OSError as e:
            if e.errno == ONEDRIVE_HYDRATING_ERRNO and attempt < READ_RETRY_ATTEMPTS - 1:
                time.sleep(READ_RETRY_BASE_DELAY_SEC * (attempt + 1))
                last_err = e
                continue
            raise
    # Should not reach here, but defensive:
    assert last_err is not None
    raise last_err


def _splice(existing: str, header_line: str, body: str) -> str:
    """Append `\\n{header_line}\\n\\n{body}\\n` ensuring single trailing newline + blank line separator."""
    out = existing
    if out and not out.endswith("\n"):
        out += "\n"
    out += f"\n{header_line}\n\n{body.rstrip()}\n"
    return out


def append_day(month_md: Path, day: date, body_md: str) -> bool:
    """Append a daily entry to the monthly markdown file. Atomic + idempotent.

    Returns True if appended, False if a `## YYYY-MM-DD` header for this day
    already exists (idempotent no-op per JOUR-05).
    """
    month_md.parent.mkdir(parents=True, exist_ok=True)
    header_line = f"{DAY_HEADER_PREFIX}{day.isoformat()}"

    lock_path = month_md.with_suffix(month_md.suffix + ".lock")
    # 'a+b' creates the lock if missing; binary mode required by msvcrt.locking
    with open(lock_path, "a+b") as lock_fp:
        msvcrt.locking(lock_fp.fileno(), msvcrt.LK_LOCK, 1)
        try:
            existing = ""
            if month_md.exists():
                existing = _read_with_filesondemand_retry(month_md)
                # Line-anchored idempotency check (RESEARCH gotcha: avoid false positives
                # when a future entry quotes the header inside a code block).
                if f"\n{header_line}\n" in f"\n{existing}":
                    return False

            new_content = _splice(existing, header_line, body_md)

            tmp = month_md.with_name(f"{month_md.name}.tmp.{os.getpid()}")
            # UTF-8 NO BOM (encoding="utf-8" - never the BOM-emitting variant), LF endings (newline="\n")
            with open(tmp, "w", encoding="utf-8", newline="\n") as f:
                f.write(new_content)
                f.flush()
                os.fsync(f.fileno())
            # os.replace is atomic ON SAME VOLUME - tmp must be sibling, not in %TEMP%
            os.replace(tmp, month_md)
            return True
        finally:
            try:
                msvcrt.locking(lock_fp.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass  # already unlocked or fd closed; safe to ignore on cleanup
