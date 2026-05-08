"""Atomic OneDrive markdown journal writer."""

from work_journal.journal.onedrive import month_path, resolve_onedrive_root
from work_journal.journal.writer import append_day

__all__ = ["append_day", "month_path", "resolve_onedrive_root"]
