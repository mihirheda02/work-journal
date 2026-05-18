---
phase: 04-orchestration-catch-up
plan: 02
subsystem: cli
tags: [cli, dry-run, fetch, timezone, d-07, phase-4-foundation]
dependency_graph:
  requires:
    - "Phase 4 Plan 01: Config.local_tz: ZoneInfo always populated by Config.from_env"
  provides:
    - "cli/dry_run.py: --tz arg > cfg.local_tz precedence (no UTC fallback)"
    - "cli/fetch.py: same precedence; getattr defensiveness removed"
  affects:
    - "Wave 2 Plan 03 orchestrator (inherits cfg.local_tz behavior naturally)"
tech_stack:
  added: []
  patterns:
    - "Direct cfg.local_tz access — no isinstance/getattr defensiveness now that Config contract guarantees ZoneInfo"
key_files:
  created: []
  modified:
    - src/work_journal/cli/dry_run.py
    - src/work_journal/cli/fetch.py
    - tests/phase3/test_dry_run_cli.py
    - tests/sources/test_fetch_cli.py
decisions:
  - "Tests added to tests/phase3/test_dry_run_cli.py and tests/sources/test_fetch_cli.py (where existing dry-run/fetch tests live), not tests/test_cli.py (bootstrap/doctor/heartbeat). Plan referenced test_cli.py but the actual test owner files are these — kept tests next to existing siblings."
  - "Spy on dry_run._parse_date_window to capture local_tz directly rather than parsing the JSON log line — simpler + verifies the actual value passed downstream"
metrics:
  duration: ~6 min wall-clock
  completed_date: "2026-05-13"
  tasks: 1
  tests_added: 3
  tests_total: 239
---

# Phase 4 Plan 02: Wire cfg.local_tz into dry-run + fetch — Summary

`cli/dry_run.py` and `cli/fetch.py` now read `cfg.local_tz` directly when `--tz` is omitted, retiring the Phase 3 `ZoneInfo("UTC")` fallback in `dry_run.py` and the Phase 2 `getattr(cfg, "local_tz", None)` defensive shim in `fetch.py` (D-07). Precedence is now `--tz arg > cfg.local_tz` with no UTC default, and the Wave 2 daily orchestrator inherits this behavior because it never accepts `--tz`.

## What Was Built

- **`src/work_journal/cli/dry_run.py`**: `else: local_tz = ZoneInfo("UTC")` (line 66) replaced by `else: local_tz = cfg.local_tz`. Inline comment updated from "(cfg.local_tz wired in Phase 4)" to "(Phase 4 / D-07): --tz arg wins; otherwise cfg.local_tz".
- **`src/work_journal/cli/fetch.py`**: 11-line defensive shim (`isinstance(cfg_tz, ZoneInfo)` + str-fallback + UTC fallback) collapsed to `else: local_tz = cfg.local_tz`. Module docstring updated to drop the "Phase 2 Config doesn't yet carry it; Phase 4 orchestrator will" caveat — the wiring is now complete.
- **3 new behavior tests** added (1 in fetch, 2 in dry-run) covering: dry-run no-`--tz` honors cfg.local_tz; dry-run `--tz UTC` overrides cfg.local_tz (precedence preserved); fetch no-`--tz` honors cfg.local_tz. The 4th plan-listed test (invalid `--tz` regression) was already covered by `test_dry_run_invalid_tz_exits_one` and `test_fetch_tz_flag_invalid_iana_returns_nonzero` — no duplicate added.

## Verification

- `python -m pytest -x -q` → **239/239 pass** (236 → 239; +3 new tests).
- `python -m pytest tests/phase3/test_dry_run_cli.py tests/sources/test_fetch_cli.py -x -q` → 18/18 pass.
- Greppable success criterion: `grep -n "ZoneInfo(\"UTC\")" src/work_journal/cli/dry_run.py src/work_journal/cli/fetch.py` → **zero matches**.

## Deviations from Plan

### Test file location

The plan asked tests to be added to `tests/test_cli.py`, but that file owns bootstrap/doctor/heartbeat tests only. Existing dry-run tests live in `tests/phase3/test_dry_run_cli.py` and existing fetch tests in `tests/sources/test_fetch_cli.py`. New behavior tests were added next to their siblings so the dry-run/fetch test universe stays in one place. This is purely a test-organization choice; coverage of all four plan-listed behaviors is preserved (test 4 — invalid `--tz` — was already present).

### Test count

Plan listed 4 behavior tests; only 3 were added because the invalid-`--tz` regression (test 4) was already covered by pre-existing tests in both files (`test_dry_run_invalid_tz_exits_one`, `test_fetch_tz_flag_invalid_iana_returns_nonzero`). Re-adding would have been a duplicate.

No auto-fixed bugs, no auth gates, no checkpoints.

## Done Criteria Check

- [x] Neither `dry_run.py` nor `fetch.py` contains a hard-coded `ZoneInfo("UTC")` fallback for the `--tz` absent branch (grep verified)
- [x] `cfg.local_tz` is the source of truth when `--tz` is not supplied (test 1 + test 3)
- [x] Explicit `--tz` still wins (test 2 + pre-existing `test_fetch_tz_flag_builds_local_day_window`)
- [x] Invalid `--tz` still exits 1 (pre-existing tests still pass)
- [x] All pre-existing dry-run / fetch tests pass without modification

## TDD Gate Compliance

Task 1: RED commit `5317700` (test) → GREEN commit `754ee64` (feat). Compliant. No REFACTOR — implementation diff was a 7-insertion / 16-deletion simplification with no further cleanup needed.

## Commits

| Step     | Hash      | Subject |
| -------- | --------- | ------- |
| T1 RED   | `5317700` | test(04-02): add failing tests for cfg.local_tz when --tz omitted (D-07) |
| T1 GREEN | `754ee64` | feat(04-02): wire cfg.local_tz into dry-run and fetch (D-07) |

## Threat Flags

None. The threat register (T-04-02-01 tampering / T-04-02-02 info disclosure) covered the surface; no new endpoints, auth paths, file access, or trust boundaries were introduced. Existing `ZoneInfo(tz_arg)` validation still rejects shell-special / arbitrary strings.

## Known Stubs

None. `cfg.local_tz` is now the canonical source for both subcommands' default-tz path; the Wave 2 orchestrator (Plan 03) can rely on this contract directly.

## Self-Check: PASSED

- `src/work_journal/cli/dry_run.py` (cfg.local_tz wired) — FOUND
- `src/work_journal/cli/fetch.py` (defensive shim removed) — FOUND
- `tests/phase3/test_dry_run_cli.py` (2 new tests) — FOUND
- `tests/sources/test_fetch_cli.py` (1 new test) — FOUND
- Commit `5317700` — FOUND in `git log`
- Commit `754ee64` — FOUND in `git log`
- Greppable invariant: `ZoneInfo("UTC")` absent from `cli/dry_run.py` + `cli/fetch.py` — VERIFIED
