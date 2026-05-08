"""Five-rung failure-notify ladder + heartbeat staleness check."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from work_journal.notify.event_log import notify_event_log as _default_eventlog
from work_journal.notify.onedrive_failure import (
    notify_onedrive_failure_md as _default_onedrive,
)
from work_journal.notify.teams import notify_teams as _default_teams
from work_journal.notify.toast import notify_toast as _default_toast
from work_journal.obs import get_logger

log = get_logger(__name__)

HEARTBEAT_MAX_AGE_DAYS = 7
HEARTBEAT_STALE_EXIT_CODE = 3  # Per RESEARCH Subsystem 5: exit codes 0/1/2/3


def notify_failure(
    error: BaseException,
    run_id: str,
    state: Any,
    *,
    teams_fn: Callable | None = None,
    toast_fn: Callable | None = None,
    onedrive_fn: Callable | None = None,
    eventlog_fn: Callable | None = None,
    logger: Any = None,
) -> str | None:
    """Cascade through 5 rungs. Returns name of first successful rung, or None if all failed.

    Rungs:
      1. Teams Notes-to-Self (Graph Chat.ReadWrite — currently unavailable under az auth;
         cascades to rung 2 via ChatScopeMissing/RungUnavailable)
      2. Windows toast notification (PowerShell + Windows.UI.Notifications COM; zero deps)
      3. OneDrive FAILURE-*.md (requires OneDrive reachable)
      4. Windows Event Log via eventcreate.exe (requires no auth, no network)
      5. Local rotating logfile (already configured by obs.setup_logging)
    """
    teams = teams_fn if teams_fn is not None else _default_teams
    toast = toast_fn if toast_fn is not None else _default_toast
    onedrive = onedrive_fn if onedrive_fn is not None else _default_onedrive
    eventlog = eventlog_fn if eventlog_fn is not None else _default_eventlog
    lg = logger if logger is not None else log

    rungs: list[tuple[str, Callable[[], None]]] = [
        ("teams", lambda: teams(error, run_id, state)),
        ("toast", lambda: toast(error, run_id)),
        ("onedrive_failure_md", lambda: onedrive(error, run_id)),
        ("event_log", lambda: eventlog(error, run_id)),
        (
            "local_log",
            lambda: lg.error(
                "notify_failure_final_rung",
                error=str(error),
                run_id=run_id,
            ),
        ),
    ]
    for name, fn in rungs:
        try:
            fn()
            try:
                lg.info("notify.rung_succeeded", rung=name, run_id=run_id)
            except Exception:
                pass
            return name
        except Exception as inner:
            try:
                lg.warning(
                    "notify.rung_failed", rung=name, error=str(inner), run_id=run_id
                )
            except Exception:
                pass
            continue
    # Even the local log handler raised — extreme failure
    return None


def heartbeat_check(
    state: Any,
    *,
    now: Callable[[], datetime] | None = None,
    max_age_days: int = HEARTBEAT_MAX_AGE_DAYS,
    eventlog_fn: Callable | None = None,
) -> int:
    """NOTIF-03 / D-07: check last_successful_run_utc; if stale, fire Event Log + return 3.

    Returns the process exit code (0 fresh, 3 stale). Designed for `work-journal heartbeat`
    subcommand; Task Scheduler "Last Run Result" surfaces non-zero exit as a backup signal.
    """
    now_fn = now if now is not None else (lambda: datetime.now(timezone.utc))
    eventlog = eventlog_fn if eventlog_fn is not None else _default_eventlog

    last = state.last_successful_run_utc
    if last is None:
        age = timedelta(days=max_age_days + 1)
        stale = True
    else:
        age = now_fn() - last
        stale = age > timedelta(days=max_age_days)

    if stale:
        err = RuntimeError(
            f"work-journal has not had a successful run in {age.days} days "
            f"(threshold: {max_age_days}). Run `work-journal doctor` to investigate."
        )
        try:
            eventlog(err, "heartbeat")
        except Exception as inner:
            log.warning("heartbeat.eventlog_failed", error=str(inner))
        log.warning("heartbeat.stale", age_days=age.days, max_age_days=max_age_days)
        return HEARTBEAT_STALE_EXIT_CODE

    log.info("heartbeat.fresh", age_days=age.days)
    return 0
