---
phase: 04-orchestration-catch-up
plan: 01
subsystem: config
tags: [config, doctor, tzlocal, timezone, phase-4-foundation]
dependency_graph:
  requires:
    - "Phase 1: Config dataclass + ConfigError + load_dotenv_if_present"
    - "Phase 1: doctor health-report scaffolding (_check pattern)"
  provides:
    - "Config.local_tz: ZoneInfo (resolved at from_env via tzlocal)"
    - "doctor `local_tz` health-check entry (text + JSON)"
  affects:
    - "src/work_journal/cli/fetch.py (defensive ZoneInfo handling)"
    - "Wave 1 Plan 02 + Wave 2 Plans 03/04 (can now read cfg.local_tz unconditionally)"
tech_stack:
  added:
    - "tzlocal>=5.2"
  patterns:
    - "Lazy import inside from_env so tests can monkeypatch tzlocal.get_localzone"
    - "Wrap ZoneInfoNotFoundError as ConfigError with actionable remediation pointing at `pip install --upgrade tzdata` (D-06)"
    - "ZoneInfo.__str__ == IANA key (used directly in doctor detail)"
key_files:
  created:
    - tests/test_config.py
  modified:
    - pyproject.toml
    - src/work_journal/config.py
    - src/work_journal/cli/doctor.py
    - src/work_journal/cli/fetch.py
    - tests/test_cli.py
decisions:
  - "Catch only zoneinfo.ZoneInfoNotFoundError (tzlocal raises the stdlib variant — verified via tzlocal.utils source); keep the except narrow to avoid swallowing unrelated errors"
  - "fetch.py defensive branch keeps backward compat for both ZoneInfo and legacy str shapes — Plan 02 will simplify"
  - "Insert local_tz check between onedrive and copilot_cli (groups environment-resolution checks before tool checks)"
metrics:
  duration: ~12 min wall-clock
  completed_date: "2026-05-13"
  tasks: 2
  tests_added: 5
  tests_total: 236
---

# Phase 4 Plan 01: tzlocal foundation + doctor local_tz surfacing — Summary

`Config.from_env` now resolves `cfg.local_tz` to a real `ZoneInfo` via `tzlocal.get_localzone()`, with `ZoneInfoNotFoundError` wrapped as `ConfigError` carrying a `pip install --upgrade tzdata` remediation; `work-journal doctor` surfaces the resolved IANA name in both text and JSON output, satisfying D-05 and D-06 so downstream Phase 4 catch-up can rely on `cfg.local_tz` unconditionally.

## What Was Built

- **`tzlocal>=5.2` dependency pinned** in `pyproject.toml` `[project].dependencies` (not optional — Phase 4 Wave 1+2 depend on it).
- **`Config.local_tz: ZoneInfo` field** added after `ado_org` in the frozen dataclass.
- **`Config.from_env`** lazily imports `tzlocal`, calls `get_localzone()`, and wraps `ZoneInfoNotFoundError` as `ConfigError` with explicit `tzlocal` + `tzdata` remediation language (D-06).
- **`doctor` `_check_local_tz(cfg)`** emits `str(cfg.local_tz)` (IANA key) as a new health-check entry positioned between `onedrive` and `copilot_cli`. JSON mode returns `{check: "local_tz", status: "ok", detail: "America/Los_Angeles"}`.
- **`fetch.py` defensive shim** updated to accept `cfg.local_tz` as either a `ZoneInfo` (new) or a legacy `str` — keeps the fetch CLI green until Plan 02 cleans up callers (Rule 3 auto-fix).

## Verification

- `python -m pytest -x -q` → **236/236 pass** (was 232 pre-plan; +4 new test cases — 3 in `test_config.py`, 2 in `test_cli.py` — and the existing fetch test now exercises the new ZoneInfo contract).
- `PYTHONPATH=src python -c "...; print(Config.from_env().local_tz)"` → `America/Los_Angeles` (ZoneInfo) on dev machine.
- Plan-spec verify command `pytest tests/test_cli.py -k "doctor and local_tz" -x -q` → 2/2 pass.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] `tests/sources/test_fetch_cli.py::test_fetch_ok_status_exits_zero` failed after Task 1**
- **Found during:** Task 1 GREEN (full-suite run)
- **Issue:** `src/work_journal/cli/fetch.py` had a defensive line `local_tz = ZoneInfo(local_tz_name) if local_tz_name else ZoneInfo("UTC")` that assumed `cfg.local_tz` was a string (or None). With Plan 01 making it a `ZoneInfo`, calling `ZoneInfo(ZoneInfo(...))` raised `TypeError: expected str, bytes or os.PathLike object, not ZoneInfo`.
- **Fix:** Branched on `isinstance(cfg_tz, ZoneInfo)` first, falling back to the str path for legacy compat, then UTC fallback. Plan-noted that Plan 02 will simplify this further; the shim keeps Wave 1 green now.
- **Files modified:** `src/work_journal/cli/fetch.py`
- **Commit:** `ee737c1` (rolled into the Task 1 GREEN commit since the broken integration was discovered during the same verify cycle)

No other deviations. No checkpoints, no auth gates.

## Done Criteria Check

- [x] `pyproject.toml` lists `tzlocal>=5.2` in `[project].dependencies`
- [x] `Config.local_tz` is a `ZoneInfo` post-`from_env` (verified live + via test 1)
- [x] `Config.from_env` raises `ConfigError` (not bare `ZoneInfoNotFoundError`) when tzlocal fails (test 2)
- [x] `WORK_JOURNAL_ADO_ORG` missing still raises `ConfigError` (regression test 3)
- [x] Doctor text output shows `local_tz: <IANA>` line
- [x] Doctor JSON output includes a `local_tz` check entry with status + detail
- [x] tzlocal-failure path produces actionable error via existing `ConfigError` handler

## TDD Gate Compliance

Task 1: RED commit `eb8409f` (test) → GREEN commit `ee737c1` (feat). Compliant.
Task 2: RED commit `7c5ff31` (test) → GREEN commit `125f622` (feat). Compliant.
No REFACTOR commits — implementation was minimal enough to skip cleanup.

## Commits

| Step | Hash      | Subject |
| ---- | --------- | ------- |
| T1 RED   | `eb8409f` | test(04-01): add failing tests for Config.local_tz via tzlocal |
| T1 GREEN | `ee737c1` | feat(04-01): resolve Config.local_tz via tzlocal at from_env (D-05/D-06) |
| T2 RED   | `7c5ff31` | test(04-01): add failing tests for doctor local_tz health check |
| T2 GREEN | `125f622` | feat(04-01): surface local_tz IANA name in doctor health report (D-06) |

## Threat Flags

None. The plan's threat register (T-04-01-01..03) covered the surface introduced; no new endpoints, auth paths, or trust boundaries were added.

## Known Stubs

None. `Config.local_tz` is wired end-to-end: tzlocal → Config → doctor surface (and fetch.py defensive consumer).

## Self-Check: PASSED

- `tests/test_config.py` — FOUND
- `pyproject.toml` (tzlocal pinned) — FOUND
- `src/work_journal/config.py` (local_tz field + from_env wiring) — FOUND
- `src/work_journal/cli/doctor.py` (_check_local_tz + results entry) — FOUND
- `src/work_journal/cli/fetch.py` (ZoneInfo-tolerant branch) — FOUND
- `tests/test_cli.py` (2 new local_tz tests) — FOUND
- Commits `eb8409f`, `ee737c1`, `7c5ff31`, `125f622` — all FOUND in `git log`
