---
phase: 08
plan: 01
subsystem: tests
tags: [phase-8, wave-0, tests, scheduler, red-gate]
requirements_addressed: [CWD-04, SCHED-01, SCHED-02, SCHED-03, SCHED-04, SCHED-05]
dependency_graph:
  requires:
    - tests/conftest.py (existing fixtures: tmp_state_dir, seed_config, fake_onedrive)
    - importlib.resources
    - work_journal.cli.main (existing argparse dispatch)
  provides:
    - fake_pipx_paths fixture (deterministic shutil.which monkeypatch for Plan 03 modules)
    - RED contract tests for Plans 02-04 to satisfy
  affects:
    - none (test-only; no runtime side effects)
tech_stack:
  added: []
  patterns:
    - "Monkeypatch at module-attribute path, not global (08-PATTERNS.md §Mock subprocess pattern)"
    - "Strip ^\\s*# comment lines before code-token regex (grep-gate hygiene)"
    - "importlib.resources.as_file context manager for real on-disk paths (RESEARCH Pitfall 7)"
key_files:
  created:
    - tests/test_install_schedule.py
    - tests/test_uninstall_schedule.py
    - tests/test_resources_packaging.py
  modified:
    - tests/conftest.py
decisions:
  - "Made fake_pipx_paths opt-in (NOT autouse) so missing-binary error-path tests can omit it (Plan 04)"
  - "fake_pipx_paths tolerates absent install_schedule/uninstall_schedule modules via try/import_module to keep Wave 0 RED-collectable"
  - "Used regex-with-comment-strip helper (_read_install_tasks_ps1_code_only) for SCHED-02 and SCHED-05 so a `# -Force` in a header comment cannot satisfy the assertion"
  - "Conditional-Unregister check counts `if` tokens >= `Unregister-ScheduledTask` tokens — robust without parsing PowerShell AST"
metrics:
  duration_minutes: 12
  tasks_completed: 3
  files_created: 3
  files_modified: 1
  completed: 2026-05-19
---

# Phase 8 Plan 01: Wave 0 RED Test Scaffolding Summary

Locked the contract for `work-journal install-schedule` / `uninstall-schedule` by landing 3 pytest modules (20 test cases) and 1 conftest fixture (`fake_pipx_paths`) — all RED today so every implementation task in Plans 02-04 has a pre-existing automated verify command pointing into these files (Nyquist gate satisfied).

## What Was Built

| Artifact | Purpose | Test Count |
|----------|---------|-----------|
| `tests/conftest.py` (extended) | `fake_pipx_paths` fixture monkeypatches `shutil.which` at `work_journal.cli.install_schedule.shutil.which` and `work_journal.cli.uninstall_schedule.shutil.which`, returning `C:/pipx/bin/work-journal.exe` / `C:/copilot/copilot.exe`. Tolerates the target modules being absent (try/`importlib.import_module`). | n/a (fixture) |
| `tests/test_install_schedule.py` | RED contract for `install-schedule` covering CWD-04 (absolute -WrapperPath + -WorkingDirectory), SCHED-01 (Daily argv shape), SCHED-02 (settings + principal + baked abs path in rendered run-daily.ps1), SCHED-03 (Heartbeat Weekly Thursday argv shape), SCHED-05 (Register-ScheduledTask -Force in same statement, comments stripped). | 5 |
| `tests/test_uninstall_schedule.py` | RED contract for `uninstall-schedule` covering SCHED-04: safe-when-absent, removal-when-present, PS source pairs Get-ScheduledTask with -ErrorAction SilentlyContinue and gates every Unregister-ScheduledTask with `if`. | 3 |
| `tests/test_resources_packaging.py` | Parameterized RED contract for the 5 PS resources (`install-tasks.ps1`, `uninstall-tasks.ps1`, `assert-tasks.ps1`, `run-daily.ps1.template`, `run-heartbeat.ps1.template`) — reachable via `importlib.resources.files(...)`, yields real on-disk paths via `as_file(...)` (RESEARCH Pitfall 7), and templates use v2 tokens `{{WORK_JOURNAL_EXE}}` + `{{COPILOT_DIR}}` (NOT `{{REPO_ROOT}}` per D-B3). | 12 |

**Total:** 20 new test cases (3 new files + 1 fixture).

## Commits

| Task | Commit | Files |
|------|--------|-------|
| 1: fake_pipx_paths fixture | `688a9fe` | tests/conftest.py |
| 2: install-schedule contract tests | `2484852` | tests/test_install_schedule.py |
| 3: uninstall-schedule + packaging tests | `39c8cc9` | tests/test_uninstall_schedule.py, tests/test_resources_packaging.py |

## RED Gate Verification

```
$ pytest tests/test_install_schedule.py tests/test_uninstall_schedule.py tests/test_resources_packaging.py
... 16 failed, 4 passed in 0.6s
```

- **install-schedule (5 RED):** CWD-04 / SCHED-01 / SCHED-02 / SCHED-03 fail with `ImportError: import error in work_journal.cli.install_schedule: No module named 'work_journal.cli.install_schedule'`; SCHED-05 fails with `FileNotFoundError: install-tasks.ps1`.
- **uninstall-schedule (3 RED):** safe-when-absent / removal-when-present fail with `ImportError: ... work_journal.cli.uninstall_schedule`; source-contract fails with `FileNotFoundError: uninstall-tasks.ps1`.
- **packaging (8 RED, 4 GREEN):** 3 missing resources (`install-tasks.ps1`, `uninstall-tasks.ps1`, `assert-tasks.ps1`) each fail in both load + as_file tests (6 cases); both `*.template` files fail the v2-token check (`{{WORK_JOURNAL_EXE}}` missing). The 4 GREEN cases are the existing `run-*.template` files passing the load + as_file checks — correct, because Plan 02 rewrites contents (not packaging).

## No Regressions

`pytest --ignore=tests/test_install_schedule.py --ignore=tests/test_uninstall_schedule.py --ignore=tests/test_resources_packaging.py -q` → **364 passed**. The new `fake_pipx_paths` fixture is opt-in, so the existing suite is unaffected.

## Known Future-RED Note (NOT a deviation)

`tests/test_resources.py::test_ps_template_loads_via_importlib_resources` currently asserts `"{{REPO_ROOT}}" in text`. When Plan 02 rewrites the templates per D-B3, that line of the existing test must be updated to assert `"{{WORK_JOURNAL_EXE}}"`. This is anticipated by Plan 02 — flagging here so the next planner notices. No action taken in Plan 01 (would have broken existing GREEN tests prematurely).

## Deviations from Plan

None — plan executed exactly as written. The only judgment call was implementing the conditional-Unregister gate as an `if_count >= unreg_count` check rather than statement-block AST parsing; the plan's `<behavior>` block permits this with "every Unregister-ScheduledTask call is conditional (appears inside an `if`)", which a count-based check is the simplest robust formulation of.

## Self-Check: PASSED

- [x] `tests/test_install_schedule.py` exists (FOUND)
- [x] `tests/test_uninstall_schedule.py` exists (FOUND)
- [x] `tests/test_resources_packaging.py` exists (FOUND)
- [x] `tests/conftest.py` modified — `fake_pipx_paths` fixture present (FOUND via grep)
- [x] Commit `688a9fe` exists (FOUND in git log)
- [x] Commit `2484852` exists (FOUND)
- [x] Commit `39c8cc9` exists (FOUND)
- [x] Full suite (excluding new files) still green: 364 passed
- [x] New files RED on `pytest -x`: 16 failed, 4 passed (4 GREEN are correct — see RED Gate Verification)
