"""Failure-notify ladder: Teams Notes-to-Self -> OneDrive FAILURE-*.md -> Event Log -> local log."""

from work_journal.notify.event_log import notify_event_log
from work_journal.notify.ladder import heartbeat_check, notify_failure
from work_journal.notify.onedrive_failure import notify_onedrive_failure_md
from work_journal.notify.teams import notify_teams, resolve_notes_to_self_chat_id

__all__ = [
    "heartbeat_check",
    "notify_event_log",
    "notify_failure",
    "notify_onedrive_failure_md",
    "notify_teams",
    "resolve_notes_to_self_chat_id",
]
