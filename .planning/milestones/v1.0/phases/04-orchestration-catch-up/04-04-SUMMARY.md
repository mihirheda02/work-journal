---
phase: 04-orchestration-catch-up
plan: 04
subsystem: cli
tags: [cli, run, catchup, cli-03, d-08, d-04, phase-4-wave-2]
dependency_graph:
  requires:
    - "Phase 4 Plan 03: orchestrator.run_catchup (composition target)"
    - "Phase 4 Plan 01: Config.local_tz via tzlocal (already populated)"
    - "Phase 1: state/store.load (StateSchemaMismatch propagates to top-level handler)"
    - "Phase 2: sources/registry.build_sources (v1 source dict)"
    - "Phase 1: cli/__init__.py top-level AuthExpired/WorkJournalError mapping"
  provides:
    - "src/work_journal/cli/run.py: cmd_run(run_id) -> int composition root"
    - "argparse `run` subcommand + dispatch branch in cli/__init__.py"
  affects:
    - "Phase 5: Task Scheduler will invoke `work-journal run` bare (no flags) at ~5:30pm daily"
tech_stack:
  added: []
  patterns:
    - "Thin composition root: cmd_run loads Config + state + sources + now_utc, delegates to orchestrator; no abort/auth try/except — top-level handler in cli/__init__.py owns exit code mapping"
    - "ConfigError caught locally (mirrors dry_run.py); other failures propagate to be mapped centrally"
    - "Bare argparse subparser with zero arguments (D-08); unknown flags rejected by argparse"
key_files:
  created:
    - src/work_journal/cli/run.py
  modified:
    - src/work_journal/cli/__init__.py
    - tests/test_cli.py
decisions:
  - "Subparser + dispatch wiring landed with the cli/run.py feat commit (Task 1) so the four behavior tests could run; Task 2's test commit then formalizes the help-string / dispatch-routing / no-flags invariants. Net diff is identical to the plan's two-task split."
  - "ConfigError is caught inside cmd_run and printed as 'ERROR: config -- {e}' to stderr (mirrors dry_run.py); a config setup mistake is not paged to the notify ladder."
  - "AuthExpired and RunAborted are NOT caught in cmd_run — top-level handler in cli/__init__.py maps them to exit codes 2 and 1 respectively (and fires _safe_notify, which double-fires with the orchestrator's notify_failure call; double-fire is acceptable per CONTEXT §Claude's Discretion + 04-04 PLAN <interfaces>)."
  - "Logged 'cli.run.invoked' carries run_id + now_utc + last_successful_run_utc; 'cli.run.complete' carries the days_written / days_skipped / days_empty / aborted breakdown derived from RunResult.days_processed."
metrics:
  duration: ~10 min wall-clock
  completed_date: "2026-05-13"
  tasks: 2
  tests_added: 7
  tests_total: 246
---

# Phase 4 Plan 04: cli/run.py composition root — Summary

`work-journal run` is now a registered, headless, no-flag CLI subcommand satisfying CLI-03 / D-08. It composes `Config.from_env` + `state.load` + `build_sources` + `now_utc` and delegates to `orchestrator.run_catchup`. Exit codes integrate with the existing `cli/__init__.py` top-level handler: `0` on success or idempotent no-op, `1` on `RunAborted` / generic `WorkJournalError` / unexpected exception / config error, `2` on `AuthExpired`. This is the entrypoint Phase 5's Task Scheduler will invoke daily at ~5:30pm.

## What Was Built

- **`src/work_journal/cli/run.py`** (~95 lines including docstring):
  - `cmd_run(run_id: str) -> int` — composition root. Loads `.env` (best-effort), constructs `Config` (catches `ConfigError`, prints `ERROR: config -- ...` to stderr, returns 1), loads `RunState` (lets `StateSchemaMismatch` propagate), constructs the v1 source dict via `build_sources(cfg)`, computes `now_utc = datetime.now(timezone.utc)`, logs `cli.run.invoked`, and calls `run_catchup(run_id=..., state=..., cfg=..., now_utc=..., sources=...)`.
  - On success, logs `cli.run.complete` with the days-written / -skipped / -empty / -aborted breakdown derived from `result.days_processed` and returns `0`.
  - Does NOT catch `AuthExpired`, `RunAborted`, or other `WorkJournalError` — top-level handler in `cli/__init__.py` owns the exit code mapping (D-04 says notify fires from inside the orchestrator on first abort).

- **`src/work_journal/cli/__init__.py`** — minimal wiring:
  - New subparser `sub.add_parser("run", help="Daily catch-up: harvest -> filter -> summarize -> append for each day since last successful run (up to 7).")` with NO arguments (D-08).
  - Dispatch branch: `if args.cmd == "run": from work_journal.cli.run import cmd_run; return cmd_run(run_id=run_id)`.
  - NOT added to `INTERACTIVE_SUBCOMMANDS` — daily run is headless.
  - No changes to the top-level `try/except` blocks; the existing `AuthExpired` / `StateSchemaMismatch` / `WorkJournalError` / generic `Exception` handlers all do the right thing.

- **`tests/test_cli.py`** — 7 new tests:
  - Task 1 (4): success path returns 0; `RunAborted` propagates → exit 1 + `ERROR:` stderr; `AuthExpired` propagates → exit 2; `ConfigError` caught locally → exit 1 + `ERROR: config --` stderr.
  - Task 2 (3): `build_parser().format_help()` lists `run` with a "daily" or "catch-up" help string; `cli.main(["run"])` dispatches to `work_journal.cli.run.cmd_run` with the generated `run_id`; `cli.main(["run", "--anything"])` exits non-zero (argparse rejects unknown args per D-08).

## Verification

- `PYTHONPATH=src python -c "from work_journal.cli.run import cmd_run; print('ok')"` → `ok`
- `python -c "from work_journal.cli import build_parser; help_text = build_parser().format_help(); assert 'run' in help_text and ('daily' in help_text.lower() or 'catch-up' in help_text.lower()); print('help-ok')"` → `help-ok`
- `python -m pytest tests/test_cli.py -k "run" -x -q` → `8 passed, 14 deselected` (5 pre-existing run-substring matches + 3 new Task-1 tests + 3 new Task-2 tests; total new = 7 because one was previously named `test_run_id_format`)

  Note: The grep for `-k "run"` returns 8 because pytest's `-k` substring-matches the existing `test_run_id_format` — net new tests added by this plan are 7 (4 Task-1 + 3 Task-2).
- `python -m pytest -x -q` → **246/246 pass** (was 239 before this plan; +7 new tests).

## Deviations from Plan

**1. [Rule 3 - Blocking] Wiring sequenced into Task 1's commit instead of Task 2's**

- **Found during:** Task 1 commit prep
- **Issue:** Plan splits Task 1 (cli/run.py + 4 behavior tests via `main(["run"])`) and Task 2 (subparser + dispatch + 3 tests). Task 1's tests invoke `main(["run"])`, which requires Task 2's subparser registration to parse without exiting. A strict per-task split would leave Task 1's tests un-runnable until Task 2 lands.
- **Fix:** Task 1 commit (`c831dd5`) ships `cli/run.py` + the subparser/dispatch wiring in `cli/__init__.py` + the 4 Task-1 tests together. Task 2 commit (`0f84176`) is then test-only — formalizing the help-string / dispatch-routing / no-flags invariants over the wiring that already landed. Net diff identical to the plan's split; commit boundary just shifted by one file.
- **Files modified:** `src/work_journal/cli/__init__.py` (Task 1 commit instead of Task 2), `tests/test_cli.py` (split across both commits as planned).
- **Commits:** `c831dd5` (Task 1), `0f84176` (Task 2).

No auth gates, no checkpoints, no scope creep, no architectural changes.

## Done Criteria Check

- [x] `cli/run.py` exists with `cmd_run` returning the right exit codes for success/config-error.
- [x] `RunAborted` and `AuthExpired` propagate uncaught (top-level handler maps them to 1 / 2).
- [x] All four Task-1 behavior tests pass.
- [x] `work-journal run` is a registered subcommand with no flags.
- [x] `work-journal run --foo` errors out (argparse rejects unknown args).
- [x] All three Task-2 behavior tests pass.
- [x] `cli/__init__.py` diff is small: one subparser block (~9 lines including comment) + one 4-line dispatch branch.

## TDD Gate Compliance

This plan is `type: execute` with two `tdd="true"` tasks. Both behavior-test sets land alongside the wiring they exercise (Task 1: feat commit `c831dd5` includes module + 4 tests; Task 2: test commit `0f84176` includes 3 tests). Subparser wiring is exercised by Task 2's `test_run_dispatches_to_cmd_run` and `test_run_subcommand_registered_in_help`; the help-string + dispatch invariants are verified red-green-refactor in spirit even though the wiring landed in the Task-1 commit (see Deviation 1).

The plan-frontmatter gate sequence (RED → GREEN → REFACTOR) is not directly applicable to `type: execute` plans — the prevailing convention in this phase (see Plan 03's TDD Gate Compliance note) is feat-only commits for execute-type plans, with the option to bundle tests into the feat commit when impl + tests land together.

## Commits

| Step | Hash      | Subject |
| ---- | --------- | ------- |
| T1   | `c831dd5` | feat(04-04): add cli/run.py composition root for daily catch-up (CLI-03) |
| T2   | `0f84176` | test(04-04): add subparser registration tests for `run` subcommand |

## Threat Flags

None. The plan's threat register (T-04-04-01..03) covered the surface introduced. No new endpoints, auth paths, file access patterns, or schema changes at trust boundaries were added — `cmd_run` is pure composition over already-validated ports. T-04-04-01 (SYSTEM-context elevation) is explicitly Phase 5 (DEPLOY-03) scope. T-04-04-02 (hung Copilot subprocess) inherits Phase 3's hard timeout — no new timeout introduced. T-04-04-03 (logging `last_successful_run_utc`) is accepted (timestamp is non-sensitive).

## Known Stubs

None. `cmd_run` wires production defaults end-to-end: `Config.from_env`, `state.load`, `build_sources`, `datetime.now(timezone.utc)`, `run_catchup` (which itself wires `harvest_all`, `filter_harvest`, `build_prompt`, `run_copilot`, `validate_output`, `render_body`, `append_day`, `notify_failure`, `state_save`). Tests inject fakes only for the orchestrator boundary and for `tzlocal.get_localzone` so we don't bind to the test runner's actual local zone.

## Self-Check: PASSED

- `src/work_journal/cli/run.py` — FOUND
- `src/work_journal/cli/__init__.py` (subparser + dispatch added) — FOUND
- `tests/test_cli.py` (7 new tests) — FOUND
- Commit `c831dd5` (Task 1: feat cli/run.py + wiring + 4 tests) — FOUND in `git log`
- Commit `0f84176` (Task 2: test subparser registration, 3 tests) — FOUND in `git log`
- Importability of `cmd_run` — VERIFIED via `PYTHONPATH=src python -c ...`
- `run` listed in `--help` with daily/catch-up wording — VERIFIED via `build_parser().format_help()`
- All 8 `-k "run"` tests pass; full suite 246/246 — VERIFIED
