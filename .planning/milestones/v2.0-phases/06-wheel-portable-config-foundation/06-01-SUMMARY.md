---
phase: 06-wheel-portable-config-foundation
plan: 01
subsystem: exceptions
tags: [exceptions, config, foundation, wave-1]
requires:
  - WorkJournalError base class (src/work_journal/exceptions.py)
provides:
  - ConfigMissing exception class
  - ConfigInvalid exception class
  - MissingEnvVar exception class (with var_name attribute)
affects:
  - Future Plan 02 (config loader) imports these three classes
  - Future Plan 04 (CLI integration) catches these three classes
  - Failure-notify ladder (routes any WorkJournalError subclass — no change needed)
tech_stack_added: []
tech_stack_patterns:
  - One-class-per-failure-mode exception hierarchy (mirrors existing StateSchemaMismatch / OneDriveOffline)
  - Docstring names remediation action (read by failure-notify ladder messaging)
key_files_created:
  - tests/test_exceptions.py
key_files_modified:
  - src/work_journal/exceptions.py
decisions:
  - D-02: ConfigMissing and ConfigInvalid are distinct classes (different remediations)
  - D-04: MissingEnvVar carries var_name so the notify ladder surfaces the specific variable
  - D-12: env-var resolution happens at config-load time; MissingEnvVar raised once with a name
requirements: [CFG-04]
metrics:
  duration_minutes: 4
  tasks_completed: 1
  files_created: 1
  files_modified: 1
  tests_added: 6
  tests_total: 281
  completed: 2026-05-18
---

# Phase 6 Plan 1: Exception Classes for Config Loader Summary

Added `ConfigMissing`, `ConfigInvalid`, `MissingEnvVar` to `src/work_journal/exceptions.py` as `WorkJournalError` subclasses so the existing failure-notify ladder routes them without plumbing changes — unblocking the rest of Wave 1.

## What Shipped

Three new exception classes following the existing one-class-per-failure-mode pattern (mirroring `StateSchemaMismatch` at lines 25-30 and `OneDriveOffline` at lines 33-37). Inserted between `OneDriveOffline` and `SummarizerUnavailable` so config-related exceptions cluster together.

- **`ConfigMissing(WorkJournalError)`** — raised when `config.toml` is not found at the resolved path. Docstring names `work-journal init` as remediation (per D-02).
- **`ConfigInvalid(WorkJournalError)`** — raised when `config.toml` exists but fails TOML parse or pydantic validation. Docstring names `work-journal init --force` / fix-in-place as remediation.
- **`MissingEnvVar(WorkJournalError)`** — raised when a `${VAR}` reference in `config.toml` cannot be resolved from `os.environ`. Carries `var_name: str` attribute set from the constructor argument; message body is `env var ${{VAR}} referenced in config.toml is not set` (per D-04, D-12). The named attribute lets the notify ladder surface the specific variable.

All three inherit from `WorkJournalError`, so the failure-notify ladder (Teams DM → toast → OneDrive FAILURE-*.md → Event Log → log) routes them automatically — no plumbing changes anywhere else.

## Tests

Created `tests/test_exceptions.py` with 6 cases:

1. `ConfigMissing` inherits `WorkJournalError`
2. `ConfigInvalid` inherits `WorkJournalError`
3. `MissingEnvVar` inherits `WorkJournalError`
4. `MissingEnvVar("OneDriveCommercial").var_name == "OneDriveCommercial"`
5. `str(MissingEnvVar("OneDriveCommercial"))` contains `"OneDriveCommercial"`
6. `MissingEnvVar` is raisable and catchable as `WorkJournalError`, preserving `var_name`

RED gate verified (import error before implementation). GREEN gate verified after edit. Full suite: **281/281 pass** (was 275; +6 new).

## Verification

- `pytest tests/test_exceptions.py -x` → 6 passed
- `pytest -x` → 281 passed
- `python -c "from work_journal.exceptions import MissingEnvVar, WorkJournalError; e=MissingEnvVar('X'); assert isinstance(e, WorkJournalError); assert e.var_name=='X'"` → exit 0

## Deviations from Plan

None — plan executed exactly as written.

## Commits

| Commit  | Type | Message                                                                     |
| ------- | ---- | --------------------------------------------------------------------------- |
| 75f5259 | test | test(06-01): add failing tests for ConfigMissing/ConfigInvalid/MissingEnvVar |
| 75c2a15 | feat | feat(06-01): add ConfigMissing, ConfigInvalid, MissingEnvVar exceptions     |

## TDD Gate Compliance

- RED: 75f5259 (`test(06-01)`) — collection failed with ImportError on `ConfigInvalid`, confirming the test exercised behavior not yet present.
- GREEN: 75c2a15 (`feat(06-01)`) — implementation made the 6 new tests pass; full 281-test suite stays green.
- REFACTOR: not needed (single insertion mirrored the existing exception shape).

## Self-Check: PASSED

- FOUND: src/work_journal/exceptions.py (modified — 3 new classes appended)
- FOUND: tests/test_exceptions.py (created)
- FOUND commit: 75f5259 (RED — failing test)
- FOUND commit: 75c2a15 (GREEN — implementation)
- Behavior probe: `MissingEnvVar('X').var_name == 'X'` confirmed via subprocess
- Full suite: 281/281 passing
