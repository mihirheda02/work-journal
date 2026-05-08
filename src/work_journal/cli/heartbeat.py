"""`work-journal heartbeat`: NOTIF-03 / D-07 weekly staleness check."""
from __future__ import annotations

from work_journal import state
from work_journal.notify.ladder import heartbeat_check
from work_journal.obs import get_logger

log = get_logger(__name__)


def cmd_heartbeat(run_id: str) -> int:
    s = state.load()  # may raise StateSchemaMismatch — main() handles it
    rc = heartbeat_check(s)
    log.info("heartbeat.complete", exit_code=rc)
    return rc
