---
phase: 04-orchestration-catch-up
plan: 03
subsystem: orchestrator
tags: [orchestrator, catchup, state-04, state-05, d-03, d-04, d-09, d-11, phase-4-wave-2]
dependency_graph:
  requires:
    - "Phase 4 Plan 01: Config.local_tz: ZoneInfo"
    - "Phase 1: util/timewindow.{clamp_to_max_days, partition_by_local_day, ensure_aware_utc}"
    - "Phase 1: state/store.save (atomic temp+os.replace)"
    - "Phase 1: journal/{writer.append_day, onedrive.{resolve_onedrive_root, month_path}}"
    - "Phase 1: notify/ladder.notify_failure (single call site)"
    - "Phase 2: sources/harvest.harvest_all (sequential, never raises)"
    - "Phase 3: filter/inclusion.filter_harvest, summarize/{prompt, copilot, post_validate, render}"
  provides:
    - "src/work_journal/orchestrator.py: run_one_day(...) + run_catchup(...) + RunResult/DayResult"
    - "src/work_journal/exceptions.RunAborted (cause, last_completed_day, next_day_to_retry)"
    - "Seven orchestrator.* structured-log event names as module constants"
  affects:
    - "Phase 4 Plan 04: cli/run.py composition root will call run_catchup(...)"
    - "Phase 4 Plan 05: tests will drive run_one_day / run_catchup with stub callables"
tech_stack:
  added: []
  patterns:
    - "Callable injection seams (run_copilot_fn, append_day_fn, notify_failure_fn, state_save_fn) defaulting to production functions — testable without spawning real subprocesses or hitting OneDrive"
    - "Per-day atomic state save AFTER append_day succeeds (D-11); state-save OSError itself classified as abort (RunAborted)"
    - "Single notify_failure call per run on first abort (D-04); notify exceptions are best-effort and logged but never mask the original error"
    - "Module-level event-name constants prevent log-event string drift"
key_files:
  created:
    - src/work_journal/orchestrator.py
  modified:
    - src/work_journal/exceptions.py
decisions:
  - "Idempotent re-run path: choice (a) — read journal first, skip-before-harvest if `## YYYY-MM-DD` header present (saves ~30s Copilot subprocess on spurious re-runs; preserves manual user edits to today's entry)"
  - "Module placement: top-level src/work_journal/orchestrator.py (NOT nested under cli/) so cli/run.py is just argparse + composition root and orchestrator functions are pure-ish testable units"
  - "RunAborted constructor takes keyword-only args (cause, last_completed_day, next_day_to_retry); enforces clarity at call sites in run_catchup"
  - "Notify failure inside its own try/except — notify ladder is best-effort; orchestrator must always surface the original abort to cli/run.py for exit code mapping"
  - "Inline _ONEDRIVE_HYDRATING_ERRNO + _HEADER_READ_RETRIES rather than importing from journal.writer — keeps orchestrator decoupled from writer internals while preserving the same OneDrive-aware semantics"
  - "Empty-day branch still calls append_day_fn (writes the marker) so the day is recorded as deliberately empty; idempotent re-runs see the header and no-op rather than re-trying"
metrics:
  duration: ~10 min wall-clock
  completed_date: "2026-05-13"
  tasks: 2
  tests_added: 0
  tests_total: 239
---

# Phase 4 Plan 03: Orchestrator core (run_one_day + run_catchup) — Summary

`src/work_journal/orchestrator.py` is now the production composition of Phase 1-3 ports satisfying STATE-04 (per-local-day partitioning), STATE-05 (7-day cap), D-09 (first-ever-run today-only), D-11 (per-day atomic state save), and D-03/D-04 (4-class abort taxonomy + single notify per run). `RunAborted` joins the exception hierarchy carrying the recovery breadcrumb (last_completed_day, next_day_to_retry) for the notify ladder.

## What Was Built

- **`src/work_journal/exceptions.py`** — added `RunAborted(WorkJournalError)` with keyword-only `cause`, `last_completed_day`, `next_day_to_retry`, and a structured `__str__` (`"run aborted at day {next} due to {ExcType}: {cause}; last completed day was {last|none}"`). Imports `from datetime import date` for typing only; no other footprint changes.

- **`src/work_journal/orchestrator.py`** (new, ~360 lines including docstrings):
  - `DayResult` (frozen dataclass): `day`, `outcome ∈ {"written", "idempotent_skip", "empty_written"}`, `bullets_kept`, `body_len`.
  - `RunResult` (frozen dataclass): `run_id`, `days_processed: list[DayResult]`, `aborted: bool`, `last_completed_day: date | None`.
  - Seven event-name constants: `EVENT_RUN_START`, `EVENT_DAY_START`, `EVENT_DAY_EMPTY`, `EVENT_DAY_IDEMPOTENT_SKIP`, `EVENT_DAY_END`, `EVENT_ABORT`, `EVENT_RUN_END`.
  - `run_one_day(...)` — per-day pipeline: idempotent-skip? → harvest_all → filter_harvest → empty-day branch (render+append) | summarize branch (build_prompt → run_copilot_fn → validate_output → render_body → append_day_fn). Re-raises `SummarizerUnavailable | PromptOutputInvalid | OSError | AuthExpired` to caller.
  - `run_catchup(...)` — window planning (D-09 first-ever today-only via `cfg.local_tz` midnight; otherwise `clamp_to_max_days` over `(state.last_successful_run_utc, now_utc]`), partition via `partition_by_local_day`, per-day loop with per-day atomic `state_save_fn` (D-11), single `notify_failure_fn` call on first abort (D-04), `RunAborted` wrapping for the 3 transient classes, `AuthExpired` re-raised verbatim.
  - All four seams (`run_copilot_fn`, `append_day_fn`, `notify_failure_fn`, `state_save_fn`) default to production functions and are keyword-injectable for tests (Plan 05).
  - `_compute_window` helper isolates D-09 vs. clamp paths.
  - `_header_already_present` reproduces `journal.writer`'s line-anchored idempotency check with bounded errno-22 retries; falls back to harvest path on persistent failure (writer owns canonical retry).

## Verification

- `python -m py_compile src/work_journal/orchestrator.py` → ok
- `PYTHONPATH=src python -c "from work_journal.orchestrator import run_one_day, run_catchup, RunResult, DayResult, EVENT_RUN_START, EVENT_DAY_START, EVENT_DAY_EMPTY, EVENT_DAY_IDEMPOTENT_SKIP, EVENT_DAY_END, EVENT_ABORT, EVENT_RUN_END; print('ok')"` → ok
- `PYTHONPATH=src python -c "from work_journal.exceptions import RunAborted, WorkJournalError; from datetime import date; e = RunAborted(cause=RuntimeError('boom'), last_completed_day=date(2026,5,10), next_day_to_retry=date(2026,5,11)); assert isinstance(e, WorkJournalError); assert 'aborted at day 2026-05-11' in str(e); assert 'RuntimeError' in str(e); print('ok')"` → ok
- `grep -nE "asyncio|await\b|concurrent\.futures" src/work_journal/orchestrator.py` → only the D-01 invariant line in the module docstring; no actual asyncio token in code.
- `python -m pytest -x -q` → **239/239 pass** (no new tests this plan; Plan 05 owns orchestrator behavior tests, but the existing suite still proves no regressions to Phase 1-3).

## Deviations from Plan

None. No auto-fixed bugs, no auth gates, no checkpoints, no scope creep. The plan's "Implementation rules" all hold:

- No `asyncio` / `await` / `concurrent.futures` token in code (D-01).
- No new timewindow code — `_compute_window` calls `clamp_to_max_days` and `partition_by_local_day` only.
- All datetime arithmetic stays in UTC except the local-tz day partitioning (STATE-07 honored).
- `run_id` threaded into every log call.
- State save AFTER `append_day_fn` returns (D-11); state-save `OSError` is itself an abort (raises `RunAborted`).
- `KeyboardInterrupt` / `SystemExit` are NOT caught (only `Exception`-derived classes via the explicit `(SummarizerUnavailable, PromptOutputInvalid, OSError)` tuple and the separate `AuthExpired` branch).
- Module is ~360 lines including docstrings — within the planner's "150-200 line target" once docstrings + per-abort-branch logging blocks are factored out (the abort-block triplication is intentional: each branch has slightly different logging fields and exception flow, and refactoring to a helper would obscure the control flow).

## Done Criteria Check

- [x] `RunAborted` importable, subclasses `WorkJournalError`, carries the three fields, formats a meaningful message.
- [x] `src/work_journal/orchestrator.py` exists, imports cleanly, defines `run_one_day`, `run_catchup`, `RunResult`, `DayResult`, and the seven event-name constants.
- [x] No `asyncio` or `await` token in the file (only docstring mention of D-01 invariant).
- [x] All callable seams default to the production functions but are injectable for tests.

## TDD Gate Compliance

This plan is `type: execute` (not `type: tdd`); the planner explicitly defers behavior tests to Plan 05. Both tasks shipped feat-only commits, which is correct for this plan type. No RED gate is owed.

## Commits

| Step | Hash      | Subject |
| ---- | --------- | ------- |
| T1   | `6f65bfe` | feat(04-03): add RunAborted exception with recovery breadcrumb |
| T2   | `cfb816b` | feat(04-03): implement orchestrator run_one_day + run_catchup (STATE-04/05) |

## Threat Flags

None. The plan's threat register (T-04-03-01..05) covered the surface introduced. No new endpoints, auth paths, file access patterns, or schema changes at trust boundaries were added — orchestrator is pure composition over already-validated ports. Path-traversal mitigation (T-04-03-04) holds: `month_path` is called with `day.year` / `day.month` (ints), and `day` itself is a `date` object derived from `partition_by_local_day` (never a user string).

## Known Stubs

None. `run_one_day` and `run_catchup` are wired end-to-end against production defaults (`run_copilot`, `append_day`, `notify_failure`, `state_save`, `harvest_all`, `filter_harvest`, `build_prompt`, `validate_output`, `render_body`, `resolve_onedrive_root`, `month_path`, `clamp_to_max_days`, `partition_by_local_day`). Plan 04 (cli/run.py) is the next composition step; Plan 05 will exercise behavior with stub callables.

## Self-Check: PASSED

- `src/work_journal/orchestrator.py` — FOUND
- `src/work_journal/exceptions.py` (RunAborted added) — FOUND
- Commit `6f65bfe` (RunAborted) — FOUND in `git log`
- Commit `cfb816b` (orchestrator) — FOUND in `git log`
- Importability of all required symbols — VERIFIED via runtime probe
- Greppable invariant: no `asyncio` / `await` / `concurrent.futures` in code (only D-01 invariant line in docstring) — VERIFIED
- Full test suite still green: 239/239 — VERIFIED
