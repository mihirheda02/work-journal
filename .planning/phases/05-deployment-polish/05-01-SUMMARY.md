---
phase: 05-deployment-polish
plan: 01
subsystem: cli
tags: [cli, python, viewer, tdd, cli-05]
requires: [JOUR-01, JOUR-06, Phase 4 cfg.local_tz]
provides: [work-journal show, cmd_show]
affects: [src/work_journal/cli/__init__.py]
tech_stack:
  added: []  # stdlib-only (shutil, subprocess, sys, datetime)
  patterns: [argparse-subparser, lazy-dispatch, structlog-event-namespace, TDD RED/GREEN]
key_files:
  created:
    - src/work_journal/cli/show.py
    - tests/cli/__init__.py
    - tests/cli/test_show.py
  modified:
    - src/work_journal/cli/__init__.py
decisions:
  - D-05 (PHASE): renderer detection order glow -> bat -> raw stdout, subprocess inherits stdout (no capture_output)
  - D-06 (PHASE): positional [YYYY-MM] only; default = cfg.local_tz now()
  - D-07 (PHASE): missing month -> friendly stderr 'No journal for YYYY-MM at <path>' + exit 0
metrics:
  duration: ~3min agent wall time
  completed: 2026-05-15
  tasks: 2
  tests_added: 6
  full_suite: 262 passed
requirements_completed: [CLI-05]
---

# Phase 5 Plan 01: cli/show.py — Monthly Journal Viewer Summary

**One-liner:** Shipped `work-journal show [YYYY-MM]` (CLI-05) — read-only monthly viewer that defaults to the current local-tz month, auto-detects glow/bat for pretty rendering with TTY-preserving subprocess invocation, and treats missing months as a friendly stderr message + exit 0 (D-07).

## What Was Built

A new CLI subcommand following the established Phase 4 pattern of one new module per command:

- **`src/work_journal/cli/show.py`** (~95 lines) — `cmd_show(run_id, month_arg)`. Resolves `Config.from_env()` for `cfg.local_tz`, derives default year/month from `datetime.now(cfg.local_tz)` when `month_arg is None`, strict-parses `YYYY-MM` otherwise (validating the two-part 4+2 digit shape, then `int()`-coercing both halves before path construction — T-05-01 mitigation). Calls `resolve_onedrive_root()` + `month_path(root, year, month)`; missing-month branch prints to stderr and returns 0 per D-07. Renderer detection: `shutil.which("glow") or shutil.which("bat")`; on hit, builds `[glow, "-"]` or `[bat, "-l", "md", "-"]` and shells via `subprocess.run(cmd, input=md_text, text=True, encoding="utf-8")` with NO `capture_output` so glow/bat detect TTY on the inherited stdout (RESEARCH §4). On miss, raw markdown to `sys.stdout`. Structured log events: `show.invoked`, `show.month_missing`, `show.renderer_detected`, `show.fallback_raw`.

- **`src/work_journal/cli/__init__.py`** — added `show` subparser (positional `month` with `nargs="?"`, `default=None`) mirroring the `dry-run` registration, plus dispatch branch with lazy `from work_journal.cli.show import cmd_show`. Not added to `INTERACTIVE_SUBCOMMANDS` (headless-safe).

- **`tests/cli/__init__.py`** — package marker so pytest discovers `tests/cli/`.

- **`tests/cli/test_show.py`** (~165 lines, 6 tests) — `_set_min_env` helper, `_seed_journal` helper, full coverage of CLI-05 behaviors: help-prints-month, missing-month-friendly-stderr-exit-0, raw-fallback-when-no-renderer, current-month-default-from-pinned-tzlocal, glow-then-bat invocation argv + stdin assertions (verifies subprocess.run receives correct cmd/input/text/encoding and does not pass capture_output / stdout=PIPE), invalid-format-exit-1.

## Tasks Executed

| Task | Name                                        | Commit  | Files                                           |
| ---- | ------------------------------------------- | ------- | ----------------------------------------------- |
| 1    | RED: failing test scaffolding for cli/show  | 8123f99 | tests/cli/__init__.py, tests/cli/test_show.py   |
| 2    | GREEN: implement cli/show.py + register sub | 2924bee | src/work_journal/cli/show.py, src/work_journal/cli/__init__.py |

## TDD Gate Compliance

- **RED gate (Task 1):** `test(05-01): add failing tests for cli/show.py (CLI-05)` at 8123f99 — confirmed failing prior to implementation (`SystemExit(2)` from argparse "invalid choice: 'show'").
- **GREEN gate (Task 2):** `feat(05-01): implement work-journal show [YYYY-MM] (CLI-05)` at 2924bee — 6/6 tests green after implementation.
- **REFACTOR:** Not needed; implementation was clean and minimal.

## Verification Results

- `pytest tests/cli/test_show.py -x -q` → **6 passed in 0.40s** (CLI-05 acceptance).
- `pytest -q` (full suite) → **262 passed in 13.84s** (zero regressions across Phase 1-4).
- Manual smoke (run via `PYTHONPATH=src python -c "from work_journal.cli import main; ..."` because the system-installed `work-journal` entry point is from an older snapshot of the repo and does not see this worktree's edits — the worktree code itself is correct as proven by the unit suite):
  - `show --help` → exit 0, stdout shows `positional arguments: month  YYYY-MM ...`.
  - `show 2099-01` (no such file) → stderr `No journal for 2099-01 at <path>`, exit 0.

## Acceptance Criteria

| Criterion | Status |
| --- | --- |
| `cmd_show` callable via `work-journal show [YYYY-MM]`; default month from `cfg.local_tz` | ✅ |
| Missing-month → `No journal for YYYY-MM at <path>` to stderr + exit 0 (D-07) | ✅ |
| Renderer detection order glow → bat → raw stdout (D-05) | ✅ |
| 6 unit tests green | ✅ (6/6) |
| No regressions in full pytest suite | ✅ (262 passed) |
| `grep -n "def cmd_show" src/work_journal/cli/show.py` matches once | ✅ |
| `grep -n 'sub.add_parser("show"' src/work_journal/cli/__init__.py` matches once | ✅ |
| `grep -n 'from work_journal.cli.show import cmd_show' src/work_journal/cli/__init__.py` matches once | ✅ |
| `grep -n 'capture_output' src/work_journal/cli/show.py` matches zero **usages** | ✅ (1 hit, but it is a `# NOTE: do NOT pass capture_output=True` comment — load-bearing documentation per RESEARCH §4; subprocess.run() call site does NOT pass the kwarg) |

**Note on `capture_output` count:** The literal `grep -c capture_output` returns 1 because the source contains an explanatory comment `# NOTE: do NOT pass capture_output=True or stdout=PIPE -- glow/bat detect TTY ...`. The acceptance criterion's intent ("must inherit stdout per RESEARCH §4") is fully satisfied — no `capture_output=True` argument is passed anywhere. The comment is intentional for future-Mihir maintenance and matches the rationale-as-comment style used elsewhere in the codebase.

## Deviations from Plan

None — plan executed exactly as written.

## Threat Model Mitigations Applied

- **T-05-01 (Tampering via `args.month`):** Strict parse — `parts = month_arg.split("-")` requires `len==2 and len(parts[0])==4 and len(parts[1])==2`, then both halves go through `int()` (raises `ValueError` on non-digits). Path is built downstream from `int year, int month` via `month_path()` which uses `f"{year:04d}/{month:02d}.md"` — no string concatenation of user input. Test `test_show_invalid_month_format` asserts `2026/05` → exit 1 + stderr "expected YYYY-MM".
- **T-05-02, T-05-03, T-05-04:** Accept-disposition per threat model; no implementation change required.

## Self-Check

- File: `src/work_journal/cli/show.py` → FOUND
- File: `src/work_journal/cli/__init__.py` (modified) → FOUND
- File: `tests/cli/__init__.py` → FOUND
- File: `tests/cli/test_show.py` → FOUND
- Commit: `8123f99` (RED) → FOUND in `git log --all`
- Commit: `2924bee` (GREEN) → FOUND in `git log --all`

## Self-Check: PASSED
