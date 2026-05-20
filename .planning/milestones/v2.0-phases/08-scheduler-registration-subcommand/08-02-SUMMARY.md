---
phase: 08
plan: 02
subsystem: resources
tags: [phase-8, wave-1, powershell, resources, scheduler]
requirements_addressed: [CWD-04, SCHED-01, SCHED-02, SCHED-03, SCHED-04, SCHED-05]
dependency_graph:
  requires:
    - importlib.resources (Python stdlib)
    - work_journal.resources.scripts package (existing __init__.py)
    - v1 scripts/install.ps1 lines 158-246 (verbatim cmdlet + assertion sources)
    - v1 scripts/uninstall.ps1 lines 16-26 (per-task SilentlyContinue pattern)
  provides:
    - install-tasks.ps1 (parameterized Register-ScheduledTask -Force; Daily/Weekly)
    - assert-tasks.ps1 (post-install count==2 + UserId + LogonType assertion)
    - uninstall-tasks.ps1 (idempotent per-task removal; safe-when-absent)
    - run-daily.ps1.template (v2 — {{WORK_JOURNAL_EXE}} + {{COPILOT_DIR}})
    - run-heartbeat.ps1.template (v2 — same tokens + rc==3 BurntToast block)
  affects:
    - tests/test_resources.py (3 cases now RED on {{REPO_ROOT}}; Plan 04 will update)
tech_stack:
  added: []
  patterns:
    - "Named-param PS scripts matching New-ScheduledTask* cmdlet style (D-A2 Discretion)"
    - "[ValidateSet] on TriggerType for ASVS L1 input validation"
    - "ErrorActionPreference = 'Continue' on uninstall (SilentlyContinue branches must not escalate)"
    - "Schedule.Service COM fallback for folder cleanup (ScheduledTasks module has no Remove-ScheduledTaskFolder)"
key_files:
  created:
    - src/work_journal/resources/scripts/install-tasks.ps1
    - src/work_journal/resources/scripts/assert-tasks.ps1
    - src/work_journal/resources/scripts/uninstall-tasks.ps1
  modified:
    - src/work_journal/resources/scripts/run-daily.ps1.template
    - src/work_journal/resources/scripts/run-heartbeat.ps1.template
decisions:
  - "Split assert-tasks.ps1 from install-tasks.ps1 per RESEARCH Open Q 2 — assertion cannot succeed mid-pipeline when only one of the two tasks is registered"
  - "Used ErrorActionPreference = 'Continue' (not 'Stop') in uninstall-tasks.ps1 — required so SilentlyContinue branches don't escalate to terminating errors per 08-PATTERNS guidance"
  - "Header comment in templates references 'the v1 repo-root token' rather than the literal {{REPO_ROOT}} string — the resources_packaging test asserts the literal token is absent anywhere in the file (including comments)"
metrics:
  duration_minutes: 4
  tasks_completed: 3
  files_created: 3
  files_modified: 2
  completed: 2026-05-19
---

# Phase 8 Plan 02: PowerShell Resource Layer Summary

Landed the 5 leaf PowerShell resources that Plan 03's Python `install_schedule.py` will invoke via subprocess: 3 new packaged scripts (`install-tasks.ps1`, `uninstall-tasks.ps1`, `assert-tasks.ps1`) and the in-place v2 rewrite of both wrapper templates (`run-daily.ps1.template`, `run-heartbeat.ps1.template`). All 5 resources are pure PowerShell with zero Python dependency — Plan 03 owns the Python-side orchestration.

## What Was Built

| Artifact | Purpose | Source Mirror |
|----------|---------|---------------|
| `install-tasks.ps1` | Parameterized `Register-ScheduledTask -Force`; named params `-TaskName`/`-TriggerType` (ValidateSet Daily/Weekly)/`-DayOfWeek`/`-At`/`-WrapperPath`/`-WorkingDirectory`/`-Description`; verbatim cmdlet block from v1 install.ps1:158-216 | v1 scripts/install.ps1 lines 158-216 |
| `assert-tasks.ps1` | Post-install assertion: `Get-ScheduledTask -TaskPath '\WorkJournal\'` count==2; per-task UserId accepts `DOMAIN\user` OR SAM short name (D-D3 / Pitfall 3); LogonType==Interactive; emits `Tasks registered:` summary with width-padded format matching v1:246 | v1 scripts/install.ps1 lines 220-246 |
| `uninstall-tasks.ps1` | Per-task `Get-ScheduledTask -ErrorAction SilentlyContinue` → conditional `Unregister-ScheduledTask -Confirm:$false`; `nothing to remove`+exit 0 when both absent; best-effort `\WorkJournal\` folder cleanup via `Schedule.Service` COM (no `Remove-ScheduledTaskFolder` cmdlet exists) wrapped in try/catch | v1 scripts/uninstall.ps1 lines 16-26 + RESEARCH §uninstall code example |
| `run-daily.ps1.template` (rewrite) | 4-line body: `$ErrorActionPreference='Stop'` + PATH prepend `{{COPILOT_DIR}}` + `& '{{WORK_JOURNAL_EXE}}' run` + `exit $LASTEXITCODE`. Drops `$repoRoot` / `$copilotDir` variables, drops `.venv\Scripts\python.exe -m work_journal` invocation | v1 same file + RESEARCH §Code Examples |
| `run-heartbeat.ps1.template` (rewrite) | Same v2 invocation shape but `& '{{WORK_JOURNAL_EXE}}' heartbeat`; preserves rc==3 BurntToast block verbatim (state path `Join-Path $env:LOCALAPPDATA 'work-journal\state.json'`, `Import-Module BurntToast -ErrorAction Stop`, `New-BurntToastNotification`, BurntToast-missing swallowed via Write-Warning) | v1 same file + RESEARCH §Code Examples |

## Commits

| Task | Commit | Files |
|------|--------|-------|
| 1: install-tasks.ps1 + assert-tasks.ps1 | `cd02fd4` | src/work_journal/resources/scripts/install-tasks.ps1, src/work_journal/resources/scripts/assert-tasks.ps1 |
| 2: uninstall-tasks.ps1 | `1c91d56` | src/work_journal/resources/scripts/uninstall-tasks.ps1 |
| 3: rewrite templates per D-B3 | `6b99775` | src/work_journal/resources/scripts/run-daily.ps1.template, src/work_journal/resources/scripts/run-heartbeat.ps1.template |

## Verification

**Wave 0 RED → GREEN transitions delivered by this plan:**

```text
$ pytest tests/test_install_schedule.py::test_sched_05_idempotent_register_force \
         tests/test_uninstall_schedule.py::test_sched_04_uninstall_script_uses_silently_continue \
         tests/test_resources_packaging.py
... 14 passed in 0.21s
```

- `test_sched_05_idempotent_register_force` (PS source-content regex on install-tasks.ps1) → GREEN
- `test_sched_04_uninstall_script_uses_silently_continue` (PS source-content regex on uninstall-tasks.ps1) → GREEN
- `tests/test_resources_packaging.py` all 12 parameterized cases → GREEN (5 resources × {load via importlib.resources, as_file yields real Path}, plus 2 templates × token-presence)

**Still RED (expected — owned by Plan 03):**

- `test_sched_02_settings_and_principal` — fails at `monkeypatch.setattr("work_journal.cli.install_schedule.subprocess.run", ...)` with `ImportError: No module named 'work_journal.cli.install_schedule'`. The PS-source half of SCHED-02 (`-StartWhenAvailable`, `-WakeToRun`, `-LogonType Interactive`, `-RunLevel Limited` regex) is satisfied by `install-tasks.ps1` — the Python-render half requires Plan 03.
- `test_cwd_04_absolute_paths_passed_to_ps`, `test_sched_01_daily_task_registered`, `test_sched_03_heartbeat_weekly_thursday` — same ImportError; all unblock when Plan 03 ships `cli/install_schedule.py`.
- `test_sched_04_safe_when_absent`, `test_sched_04_removal_when_present` — same ImportError on `work_journal.cli.uninstall_schedule`; unblock with Plan 03.

**Known future-RED (anticipated by Plan 02 — to be fixed in Plan 04):**

`tests/test_resources.py` cases that still assert `{{REPO_ROOT}}` are now failing (3 cases). The 08-01-SUMMARY flagged this transition; Plan 04 updates those assertions to the v2 tokens.

```text
$ pytest tests/test_resources.py -q
3 failed, 3 passed
```

This is the intended phase-internal handoff, not a regression — those assertions were always going to flip with this rewrite.

## Deviations from Plan

None — plan executed exactly as written. One micro-judgement during Task 3: the resource-packaging test asserts the literal string `"{{REPO_ROOT}}"` does not appear anywhere in the file (including header comments). The first draft of the rewrite mentioned the dropped token by its literal name inside the rationale comment block, which tripped the assertion. Reworded the comment to say "the v1 repo-root token" (avoiding the literal `{{REPO_ROOT}}` form) — the assertion's intent is to ensure no rendered output ever contains an unsubstituted v1 token, and rewording satisfies both the letter and the spirit of the rule.

## Self-Check: PASSED

- [x] `src/work_journal/resources/scripts/install-tasks.ps1` exists (FOUND)
- [x] `src/work_journal/resources/scripts/assert-tasks.ps1` exists (FOUND)
- [x] `src/work_journal/resources/scripts/uninstall-tasks.ps1` exists (FOUND)
- [x] `src/work_journal/resources/scripts/run-daily.ps1.template` modified — neither `{{REPO_ROOT}}` present nor missing `{{WORK_JOURNAL_EXE}}`/`{{COPILOT_DIR}}` (verified via passing token-presence test)
- [x] `src/work_journal/resources/scripts/run-heartbeat.ps1.template` modified — same gate; rc==3 BurntToast block preserved verbatim
- [x] Commit `cd02fd4` exists (FOUND in git log)
- [x] Commit `1c91d56` exists (FOUND)
- [x] Commit `6b99775` exists (FOUND)
- [x] All 14 named target tests GREEN
