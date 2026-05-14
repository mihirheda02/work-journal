"""`work-journal run` -- daily catch-up entrypoint (CLI-03).

Thin composition root for the Phase 4 orchestrator. Per D-08, this subcommand
takes NO flags: Task Scheduler invokes `work-journal run` bare and the
orchestrator does the rest (state load -> window planning -> per-day pipeline
-> per-day atomic state save -> notify-on-abort).

Exit code mapping (handled by `cli/__init__.py` top-level handler):
  0  success or idempotent no-op (RunResult returned cleanly)
  1  ConfigError (caught here, mirrors dry_run.py pattern); RunAborted /
     other WorkJournalError (propagated, mapped by main()); unexpected
     Exception (propagated)
  2  AuthExpired (propagated, mapped to EXIT_AUTH_EXPIRED by main())

Per D-04 the notify ladder fires from inside the orchestrator on the first
abort; cli/__init__.py's `_safe_notify` will ALSO fire for WorkJournalError
subclasses. The double-fire is acceptable (CONTEXT §Claude's Discretion +
04-04 PLAN <interfaces>): notify rungs are idempotent at the user-visible
level (a duplicate Teams self-message or duplicate Event Log entry is
benign) and the alternative is suppressing the fail-safe top-level handler.
"""
from __future__ import annotations

import sys
from datetime import datetime, timezone

from work_journal import state
from work_journal.config import Config, ConfigError, load_dotenv_if_present
from work_journal.obs import get_logger
from work_journal.orchestrator import run_catchup
from work_journal.sources.registry import build_sources

log = get_logger(__name__)


def cmd_run(run_id: str) -> int:
    """Daily catch-up entrypoint. See module docstring for exit code map."""
    env = load_dotenv_if_present()
    try:
        cfg = Config.from_env(env=env)
    except ConfigError as e:
        # Mirror dry_run.py: config errors print to stderr and exit 1
        # without notify-laddering (config failure is a setup mistake,
        # not a runtime abort worthy of paging the user).
        print(f"ERROR: config -- {e}", file=sys.stderr)
        return 1

    # state.load may raise StateSchemaMismatch; let it propagate so the
    # top-level handler in cli/__init__.py emits the canonical remediation
    # message and returns EXIT_GENERIC_ERROR.
    s = state.load()

    # Source construction errors propagate; cli/__init__.py's top-level
    # handler maps WorkJournalError -> EXIT_GENERIC_ERROR (+ notify) and
    # unexpected Exception -> EXIT_GENERIC_ERROR (+ notify).
    sources = build_sources(cfg)

    now_utc = datetime.now(timezone.utc)

    log.info(
        "cli.run.invoked",
        run_id=run_id,
        now_utc=now_utc.isoformat(),
        last_successful_run_utc=(
            s.last_successful_run_utc.isoformat()
            if s.last_successful_run_utc is not None
            else None
        ),
    )

    # No try/except for AuthExpired or RunAborted here. Per D-04 + the plan
    # <interfaces>, the orchestrator owns the single notify_failure call on
    # first abort, and cli/__init__.py owns the exit code mapping
    # (AuthExpired -> 2, WorkJournalError -> 1).
    result = run_catchup(
        run_id=run_id,
        state=s,
        cfg=cfg,
        now_utc=now_utc,
        sources=sources,
    )

    days_written = sum(1 for d in result.days_processed if d.outcome == "written")
    days_skipped = sum(
        1 for d in result.days_processed if d.outcome == "idempotent_skip"
    )
    days_empty = sum(
        1 for d in result.days_processed if d.outcome == "empty_written"
    )
    log.info(
        "cli.run.complete",
        run_id=run_id,
        days_written=days_written,
        days_skipped=days_skipped,
        days_empty=days_empty,
        aborted=result.aborted,
    )
    return 0
