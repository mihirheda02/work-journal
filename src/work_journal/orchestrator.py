"""Phase 4 orchestrator: per-day catch-up loop composing Phase 1-3 ports.

This module is the entire production behavior of `work-journal run`. It is
deliberately a *pure-ish*, test-injectable composition of existing modules:
no new HTTP, no new file IO, no new timewindow math. `cli/run.py` (Plan 04)
is a thin argparse + composition root that delegates to `run_catchup`.

Mirrors the orchestration sequence proven by `cli/dry_run.py:cmd_dry_run`,
with `journal/writer.append_day` appended and per-day atomic state save
inserted between days.

Key invariants (from 04-CONTEXT.md):
  * D-01: sequential — no asyncio / no concurrent.futures.
  * D-03: abort classes = SummarizerUnavailable | PromptOutputInvalid |
    OSError (writer or state-save) | AuthExpired (re-raised).
  * D-04: `notify_failure` fires exactly ONCE per run, on first abort.
  * D-09: first-ever run (`state.last_successful_run_utc is None`) is
    today-only in local-tz — never 7 days back.
  * D-11: `state.last_successful_run_utc = chunk_end_utc` is saved AFTER
    each day's `append_day` returns, BEFORE the next day starts.
  * STATE-04 / STATE-05: per-day windowing + 7-day cap composed from
    `util/timewindow.partition_by_local_day` + `clamp_to_max_days`.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Literal

from work_journal.config import Config
from work_journal.exceptions import (
    AuthExpired,
    PromptOutputInvalid,
    RunAborted,
    SummarizerUnavailable,
)
from work_journal.filter.inclusion import filter_harvest
from work_journal.journal.onedrive import JOURNAL_SUBDIR
from work_journal.journal.writer import append_day
from work_journal.notify.ladder import notify_failure
from work_journal.obs import get_logger
from work_journal.sources.base import Source
from work_journal.sources.harvest import harvest_all
from work_journal.state.models import RunState
from work_journal.state.store import save as state_save
from work_journal.summarize.copilot import run_copilot
from work_journal.summarize.post_validate import validate_output
from work_journal.summarize.prompt import build_prompt
from work_journal.summarize.render import render_body
from work_journal.util.timewindow import (
    DEFAULT_MAX_CATCHUP_DAYS,
    clamp_to_max_days,
    ensure_aware_utc,
    partition_by_local_day,
)

log = get_logger(__name__)

# Structured-log event names. Centralized as module constants so tests can
# assert on them without string drift, and so a future grep over logs
# doesn't have to chase typos.
EVENT_RUN_START = "orchestrator.run.start"
EVENT_DAY_START = "orchestrator.day.start"
EVENT_DAY_EMPTY = "orchestrator.day.empty"
EVENT_DAY_IDEMPOTENT_SKIP = "orchestrator.day.idempotent_skip"
EVENT_DAY_END = "orchestrator.day.end"
EVENT_ABORT = "orchestrator.abort"
EVENT_RUN_END = "orchestrator.run.end"

# DEPLOY-03 / post-deployment fix: when the catch-up run fires before the
# scheduled daily-task time (e.g., wake-from-sleep at 9:30am surfacing a
# missed 5:30pm Friday task), exclude today from the partition. Today's
# entry is owned by the 5:30pm scheduled fire; a pre-cutoff catch-up that
# wrote an empty 5/18 would then idempotent-skip the real 5:30pm run and
# lose the day's work. Matches install.ps1's `-Daily -At 5:30PM` trigger.
DAILY_WRITE_CUTOFF = time(17, 30)

# OneDrive Files-On-Demand hydration error number; same value as
# journal.writer.ONEDRIVE_HYDRATING_ERRNO. Kept inline so the orchestrator
# stays decoupled from writer internals.
_ONEDRIVE_HYDRATING_ERRNO = 22
_HEADER_READ_RETRIES = 2


DayOutcome = Literal["written", "idempotent_skip", "empty_written"]


@dataclass(frozen=True)
class DayResult:
    """Outcome of one `run_one_day` call."""

    day: date
    outcome: DayOutcome
    bullets_kept: int = 0
    body_len: int = 0


@dataclass(frozen=True)
class RunResult:
    """Outcome of a `run_catchup` invocation."""

    run_id: str
    days_processed: list[DayResult] = field(default_factory=list)
    aborted: bool = False
    last_completed_day: date | None = None


def _header_already_present(month_md: Path, day: date) -> bool:
    """Return True iff `## YYYY-MM-DD` is a line-anchored header in the file.

    Uses the same line-anchored substring check as `journal.writer.append_day`
    so the two see the same idempotency truth. Tolerates OneDrive Files-On-
    Demand transient errno-22 with bounded retries; on persistent failure
    returns False so the writer's own retry path takes over (the writer is
    the canonical OneDrive-aware reader).
    """
    if not month_md.exists():
        return False
    header_line = f"## {day.isoformat()}"
    last_err: OSError | None = None
    for attempt in range(_HEADER_READ_RETRIES + 1):
        try:
            text = month_md.read_text(encoding="utf-8")
        except OSError as e:
            if e.errno == _ONEDRIVE_HYDRATING_ERRNO and attempt < _HEADER_READ_RETRIES:
                last_err = e
                continue
            # Non-hydration OSError or retries exhausted: fall through to
            # the harvest path; writer.append_day owns the canonical retry.
            return False
        return f"\n{header_line}\n" in f"\n{text}"
    # Defensive — loop only exits via return or fall-through.
    if last_err is not None:  # pragma: no cover
        return False
    return False  # pragma: no cover


def run_one_day(
    *,
    run_id: str,
    day: date,
    chunk_start_utc: datetime,
    chunk_end_utc: datetime,
    sources: dict[str, Source],
    month_md_path: Path,
    run_copilot_fn: Callable[[str], str] = run_copilot,
    append_day_fn: Callable[[Path, date, str], bool] = append_day,
    skip_if_header_present: bool = True,
    progress_fn: Callable[[str], None] | None = None,
) -> DayResult:
    """Execute the per-day pipeline for `day` over `(chunk_start_utc, chunk_end_utc]`.

    Sequence mirrors `cli/dry_run.cmd_dry_run` with `append_day` appended:
      idempotent-skip? -> harvest -> filter -> (empty | summarize) -> render -> append.

    Exceptions:
      Re-raises `SummarizerUnavailable`, `PromptOutputInvalid`, `OSError`,
      and `AuthExpired` to the caller (`run_catchup`) which classifies them
      as abort per D-03.
    """
    log.info(
        EVENT_DAY_START,
        run_id=run_id,
        day=day.isoformat(),
        chunk_start_utc=chunk_start_utc.isoformat(),
        chunk_end_utc=chunk_end_utc.isoformat(),
    )

    # Idempotent skip path (CONTEXT Discretion (a)) — preserves any manual
    # user edits to today's entry and avoids the ~30s Copilot subprocess on
    # spurious re-runs within the same local day.
    if skip_if_header_present and _header_already_present(month_md_path, day):
        log.info(EVENT_DAY_IDEMPOTENT_SKIP, run_id=run_id, day=day.isoformat())
        if progress_fn:
            progress_fn(f"  {day} -- already written, skipping")
        return DayResult(day=day, outcome="idempotent_skip")

    window = (chunk_start_utc, chunk_end_utc)
    if progress_fn:
        progress_fn(f"  {day} -- gathering activity...")
    harvest_results = harvest_all(window, sources)
    filter_report = filter_harvest(harvest_results)

    # Empty-day branch (FILT-05): skip Copilot subprocess; still write a
    # marker so the day is recorded as deliberately empty and idempotent
    # re-runs no-op rather than re-trying.
    if filter_report.is_empty_day:
        body = render_body(filter_report, None)
        log.info(EVENT_DAY_EMPTY, run_id=run_id, day=day.isoformat())
        if progress_fn:
            progress_fn(f"  {day} -- no activity, writing empty marker")
        written = append_day_fn(month_md_path, day, body)
        log.info(
            EVENT_DAY_END,
            run_id=run_id,
            day=day.isoformat(),
            written=written,
            bullets_kept=0,
        )
        return DayResult(
            day=day, outcome="empty_written", bullets_kept=0, body_len=len(body)
        )

    # Normal path: build prompt -> Copilot -> validate -> render -> append.
    # Exceptions propagate to run_catchup's abort handler (D-03).
    prompt_text, _digest_text, citation_set = build_prompt(filter_report)
    if progress_fn:
        progress_fn(f"  {day} -- summarizing with Copilot...")
    stdout = run_copilot_fn(prompt_text)
    validation_result = validate_output(stdout, citation_set)
    body = render_body(filter_report, validation_result)
    written = append_day_fn(month_md_path, day, body)
    log.info(
        EVENT_DAY_END,
        run_id=run_id,
        day=day.isoformat(),
        written=written,
        bullets_kept=len(validation_result.bullets),
    )
    return DayResult(
        day=day,
        outcome="written",
        bullets_kept=len(validation_result.bullets),
        body_len=len(body),
    )


def _compute_window(
    state: RunState,
    cfg: Config,
    now_utc: datetime,
    max_catchup_days: int,
    cutoff_time: time = DAILY_WRITE_CUTOFF,
) -> tuple[datetime, datetime, bool]:
    """Compute (start_utc, end_utc, first_ever_run) per D-09 + STATE-05.

    Today-gate (post-deployment fix): if `now_local.time() < cutoff_time`,
    truncate the window to end at start-of-today-local (in UTC) so today is
    excluded from partition. Prevents wake-from-sleep catch-up from writing
    an empty entry for today that would then idempotent-skip the real
    5:30pm scheduled run. Pass `cutoff_time=time(0, 0)` to disable (used
    by unit tests that exercise time-of-day-specific behaviors).
    """
    if state.last_successful_run_utc is None:
        # D-09: today-only in local-tz containing now_utc. First-ever-run
        # ignores the cutoff so the user gets a preview entry on bootstrap.
        today_local = now_utc.astimezone(cfg.local_tz).date()
        start_local = datetime.combine(
            today_local, datetime.min.time(), tzinfo=cfg.local_tz
        )
        start_utc = start_local.astimezone(timezone.utc)
        # Guard: if clock is somehow before midnight local of "today" (clock
        # skew or an odd test injection), fall back to a single second window.
        if start_utc > now_utc:
            start_utc = now_utc - timedelta(seconds=1)
        return start_utc, now_utc, True
    start_utc, end_utc = clamp_to_max_days(
        state.last_successful_run_utc, now_utc, max_days=max_catchup_days
    )
    end_utc = _truncate_end_to_today_cutoff(end_utc, cfg, cutoff_time)
    # Guard: degenerate window after truncation (e.g., last_run was earlier
    # the same local day, before cutoff). Caller treats start>=end as a no-op.
    if end_utc < start_utc:
        end_utc = start_utc
    return start_utc, end_utc, False


def _truncate_end_to_today_cutoff(
    end_utc: datetime, cfg: Config, cutoff_time: time
) -> datetime:
    """If now_local is before `cutoff_time`, drop today's portion of the
    window so partition_by_local_day does not emit a chunk for today.

    Returns end_utc unchanged when now_local is at/after the cutoff (the
    scheduled 5:30pm fire path: today belongs in the partition), or when
    `cutoff_time == time(0, 0)` (disabled).
    """
    if cutoff_time == time(0, 0):
        return end_utc
    end_local = end_utc.astimezone(cfg.local_tz)
    if end_local.time() >= cutoff_time:
        return end_utc
    today_local = end_local.date()
    start_of_today_local = datetime.combine(
        today_local, datetime.min.time(), tzinfo=cfg.local_tz
    )
    return start_of_today_local.astimezone(timezone.utc)


def run_catchup(
    *,
    run_id: str,
    state: RunState,
    cfg: Config,
    now_utc: datetime,
    sources: dict[str, Source],
    onedrive_root: Path | None = None,
    run_copilot_fn: Callable[[str], str] = run_copilot,
    append_day_fn: Callable[[Path, date, str], bool] = append_day,
    notify_failure_fn: Callable[..., Any] = notify_failure,
    state_save_fn: Callable[[RunState], None] = state_save,
    max_catchup_days: int = DEFAULT_MAX_CATCHUP_DAYS,
    cutoff_time: time = DAILY_WRITE_CUTOFF,
    progress_fn: Callable[[str], None] | None = None,
) -> RunResult:
    """Drive the per-day pipeline over the catch-up window.

    Window is `(state.last_successful_run_utc, now_utc]` clamped to
    `max_catchup_days` (STATE-05) and partitioned per local-tz calendar day
    (STATE-04). First-ever run is today-only (D-09).

    On abort (D-03 classes), `notify_failure_fn` is called exactly once and
    the original (or wrapped `RunAborted`) exception is re-raised so the CLI
    layer can map to a non-zero exit code (D-04).
    """
    now_utc = ensure_aware_utc(now_utc)
    journal_dir = onedrive_root / JOURNAL_SUBDIR if onedrive_root is not None else cfg.journal_output_dir_resolved

    start_utc, end_utc, first_ever_run = _compute_window(
        state, cfg, now_utc, max_catchup_days, cutoff_time
    )

    chunks = partition_by_local_day(start_utc, end_utc, cfg.local_tz)

    log.info(
        EVENT_RUN_START,
        run_id=run_id,
        window_start=start_utc.isoformat(),
        window_end=end_utc.isoformat(),
        day_count=len(chunks),
        first_ever_run=first_ever_run,
    )

    if not chunks:
        # Degenerate window (e.g., now_utc == last_successful_run_utc). Nothing
        # to do; do not advance state, do not notify.
        log.info(
            EVENT_RUN_END,
            run_id=run_id,
            days_written=0,
            days_skipped=0,
            days_empty=0,
            aborted=False,
        )
        return RunResult(
            run_id=run_id,
            days_processed=[],
            aborted=False,
            last_completed_day=None,
        )

    days_processed: list[DayResult] = []
    last_completed_day: date | None = None

    for day, chunk_start_utc, chunk_end_utc in chunks:
        m_path = journal_dir / f"{day.year:04d}" / f"{day.month:02d}.md"
        try:
            day_result = run_one_day(
                run_id=run_id,
                day=day,
                chunk_start_utc=chunk_start_utc,
                chunk_end_utc=chunk_end_utc,
                sources=sources,
                month_md_path=m_path,
                run_copilot_fn=run_copilot_fn,
                append_day_fn=append_day_fn,
                progress_fn=progress_fn,
            )
        except AuthExpired as exc:
            # D-03: AuthExpired propagates to cli/__init__.py for exit code 2.
            log.error(
                EVENT_ABORT,
                run_id=run_id,
                day=day.isoformat(),
                error_type="AuthExpired",
                error=str(exc),
            )
            try:
                notify_failure_fn(exc, run_id, state)
            except Exception as notify_exc:  # noqa: BLE001
                # Notify is best-effort; never let it mask the original error.
                log.warning(
                    "orchestrator.notify_failed",
                    run_id=run_id,
                    error=str(notify_exc),
                )
            log.info(
                EVENT_RUN_END,
                run_id=run_id,
                days_written=sum(
                    1 for d in days_processed if d.outcome == "written"
                ),
                days_skipped=sum(
                    1 for d in days_processed if d.outcome == "idempotent_skip"
                ),
                days_empty=sum(
                    1 for d in days_processed if d.outcome == "empty_written"
                ),
                aborted=True,
            )
            raise
        except (SummarizerUnavailable, PromptOutputInvalid, OSError) as exc:
            aborted_exc = RunAborted(
                cause=exc,
                last_completed_day=last_completed_day,
                next_day_to_retry=day,
            )
            log.error(
                EVENT_ABORT,
                run_id=run_id,
                day=day.isoformat(),
                error_type=type(exc).__name__,
                error=str(exc),
            )
            try:
                notify_failure_fn(aborted_exc, run_id, state)
            except Exception as notify_exc:  # noqa: BLE001
                log.warning(
                    "orchestrator.notify_failed",
                    run_id=run_id,
                    error=str(notify_exc),
                )
            log.info(
                EVENT_RUN_END,
                run_id=run_id,
                days_written=sum(
                    1 for d in days_processed if d.outcome == "written"
                ),
                days_skipped=sum(
                    1 for d in days_processed if d.outcome == "idempotent_skip"
                ),
                days_empty=sum(
                    1 for d in days_processed if d.outcome == "empty_written"
                ),
                aborted=True,
            )
            raise aborted_exc from exc

        # Day succeeded — record then save state per D-11. State save errors
        # themselves are abort classes (treated as OSError above by re-raise).
        days_processed.append(day_result)
        state.last_successful_run_utc = chunk_end_utc
        try:
            state_save_fn(state)
        except OSError as exc:
            aborted_exc = RunAborted(
                cause=exc,
                last_completed_day=last_completed_day,
                next_day_to_retry=day,
            )
            log.error(
                EVENT_ABORT,
                run_id=run_id,
                day=day.isoformat(),
                error_type=type(exc).__name__,
                error=str(exc),
                phase="state_save",
            )
            try:
                notify_failure_fn(aborted_exc, run_id, state)
            except Exception as notify_exc:  # noqa: BLE001
                log.warning(
                    "orchestrator.notify_failed",
                    run_id=run_id,
                    error=str(notify_exc),
                )
            log.info(
                EVENT_RUN_END,
                run_id=run_id,
                days_written=sum(
                    1 for d in days_processed if d.outcome == "written"
                ),
                days_skipped=sum(
                    1 for d in days_processed if d.outcome == "idempotent_skip"
                ),
                days_empty=sum(
                    1 for d in days_processed if d.outcome == "empty_written"
                ),
                aborted=True,
            )
            raise aborted_exc from exc
        last_completed_day = day

    log.info(
        EVENT_RUN_END,
        run_id=run_id,
        days_written=sum(1 for d in days_processed if d.outcome == "written"),
        days_skipped=sum(
            1 for d in days_processed if d.outcome == "idempotent_skip"
        ),
        days_empty=sum(
            1 for d in days_processed if d.outcome == "empty_written"
        ),
        aborted=False,
    )
    return RunResult(
        run_id=run_id,
        days_processed=days_processed,
        aborted=False,
        last_completed_day=last_completed_day,
    )
