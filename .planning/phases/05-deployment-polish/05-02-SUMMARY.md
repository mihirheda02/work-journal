---
phase: 05-deployment-polish
plan: 02
subsystem: scheduler-wrappers
tags:
  - powershell
  - scheduled-task
  - wrapper
  - pester
dependency_graph:
  requires:
    - "src/work_journal/cli/__init__.py (EXIT_HEARTBEAT_STALE = 3 contract)"
    - "src/work_journal/cli/heartbeat.py (returns rc=3 when stale)"
    - "%LOCALAPPDATA%/work-journal/state.json (last_successful_run_utc field)"
  provides:
    - "scripts/run-daily.ps1.template (rendered to .ps1 by future install.ps1)"
    - "scripts/run-heartbeat.ps1.template (rendered to .ps1 by future install.ps1)"
    - "Pester 5.x smoke contract for wrapper structure"
  affects:
    - "scripts/install.ps1 (future plan 05-03 will Get-Content/-replace the {{...}} placeholders)"
    - "Task Scheduler $action argument shape (wrappers absorb env tweaks; tasks stay stable)"
tech_stack:
  added:
    - "PowerShell .template files (rendered at install time)"
    - "Pester 5.x test discipline"
  patterns:
    - "Template substitution via {{REPO_ROOT}} / {{COPILOT_DIR}} placeholders"
    - "PATH prepend for stripped-PATH Task Scheduler context (D-03)"
    - "$LASTEXITCODE -> $rc -> exit $rc passthrough (Task Scheduler 'Last Run Result' visibility)"
key_files:
  created:
    - "scripts/run-daily.ps1.template"
    - "scripts/run-heartbeat.ps1.template"
    - "scripts/tests/Wrappers.Tests.ps1"
  modified: []
decisions:
  - "Used inline PATH-munge in both wrappers (no scripts/_activate.ps1 helper) -- shared logic is only ~3 lines, dot-sourcing adds more complexity than it saves (PATTERNS.md 'Claude's Discretion' resolved toward inline)"
  - "Start-Transcript blocks present as commented hints in both wrappers; disabled in v1 per CONTEXT Open Q 2 + RESEARCH.md guidance"
  - "Pester 5.x syntax (BeforeAll, Should -Match) -- matches VALIDATION.md guidance; smoke-only, no real subprocess"
metrics:
  duration_minutes: 4
  tasks_completed: 2
  files_created: 3
  files_modified: 0
  completed_date: "2026-05-15"
---

# Phase 5 Plan 2: Scheduled-task PowerShell wrappers Summary

Two checked-in wrapper templates plus a Pester 5.x smoke test that lock the structural contract (placeholders, `python -m work_journal` invocation shape, `rc==3` BurntToast branch) so future install-script edits and toast-text changes never have to touch Task Scheduler registrations.

## What Was Built

- **`scripts/run-daily.ps1.template`** -- 30 lines. Sets `$ErrorActionPreference = 'Stop'`, defines `$repoRoot = '{{REPO_ROOT}}'` and `$copilotDir = '{{COPILOT_DIR}}'` (rendered by install.ps1), prepends `$copilotDir` to `$env:PATH` (D-03 mitigation for Task Scheduler's stripped PATH), invokes `& "$repoRoot\.venv\Scripts\python.exe" -m work_journal run`, captures `$LASTEXITCODE` into `$rc`, and exits `$rc` so Task Scheduler "Last Run Result" reflects the real status. Includes commented-out `Start-Transcript` block as a future hint per CONTEXT discretion.

- **`scripts/run-heartbeat.ps1.template`** -- 56 lines. Same prelude as the daily wrapper, then `& "$repoRoot\.venv\Scripts\python.exe" -m work_journal heartbeat`. On `$rc -eq 3` (EXIT_HEARTBEAT_STALE per `cli/__init__.py:21`), reads `$env:LOCALAPPDATA\work-journal\state.json` (try/catch -> `<unknown>` on any failure) to extract `last_successful_run_utc`, then `Import-Module BurntToast` inside try/catch and fires `New-BurntToastNotification` with the staleness toast (D-08). BurntToast is additive -- missing module logs a warning and the wrapper still re-exits `$rc` so Task Scheduler surfaces 0x3.

- **`scripts/tests/Wrappers.Tests.ps1`** -- Pester 5.x test file with two `Describe` blocks (`run-daily.ps1.template`, `run-heartbeat.ps1.template`) and 18 `It` assertions total: placeholder presence, invocation shape, ErrorActionPreference, PATH prepend, `$rc -eq 3` branch (heartbeat), BurntToast wiring, `last_successful_run_utc` read, exit-code passthrough, and a Start-Transcript-disabled invariant. String-shape only -- no real subprocess execution per 05-VALIDATION.md ("smoke-only by design for single-user tool").

## Verification Results

- **Task 1 verify (regex check on both templates):** PASS via `powershell.exe -NoProfile -Command "..."` -- all required tokens present (`{{REPO_ROOT}}`, `{{COPILOT_DIR}}`, `-m work_journal run`, `-m work_journal heartbeat`, `$rc -eq 3`, `New-BurntToastNotification`).

- **Task 2 verify (Pester invocation):** Reports `PESTER_MISSING_INSTALL` -- only Pester 3.4.0 (Windows-builtin) is on this machine, the test targets Pester 5.x syntax. The plan's acceptance criteria explicitly accept this outcome ("0 failures *or* skipped if Pester not installed -- test reports PESTER_MISSING_INSTALL"). The verify command was strengthened to detect Pester 5+ specifically (rather than any Pester) to avoid the 3.x-vs-5.x ambiguity that bit the initial run.

- **It-block count:** `grep -c "It '" scripts/tests/Wrappers.Tests.ps1` -> 18 (>= 11 required: 7 daily + 11 heartbeat).

## Deviations from Plan

None of substance. One minor strengthening:

- The Task 2 automated verify command in the plan checks `Get-Module -ListAvailable Pester` without filtering for >= 5.x. On this machine Pester 3.4 (built into Windows PowerShell 5.1) is present, so the unfiltered check would attempt to invoke 5.x-syntax tests against the 3.x runtime and fail with an "ambiguous parameter -Output" error. The fix is to filter on `$_.Version.Major -ge 5` -- documented here so the Phase 5 install plan picks it up. The test file itself is correct (5.x-targeted per VALIDATION.md).

## Authentication Gates

None.

## Commits

- `6c77345` -- feat(05-02): add daily + heartbeat wrapper templates
- `493f64a` -- test(05-02): add Pester 5.x smoke test for wrapper templates

## Threat Model Alignment

All four threats from the plan's `<threat_model>` (T-05-05..T-05-08) are addressed correctly by these wrappers:

- **T-05-06 (EoP via -ExecutionPolicy Bypass):** mitigated by `$ErrorActionPreference = 'Stop'` in both wrappers + only invoking `python.exe -m work_journal ...` and (heartbeat) `Import-Module BurntToast` -- no dynamic module loading.
- **T-05-08 (DoS from hung Copilot):** wrappers don't enforce timeout (out of scope -- belongs to install plan 03 via `-ExecutionTimeLimit (New-TimeSpan -Minutes 30)` on `Register-ScheduledTask`); deferred per plan's threat-disposition split.
- **T-05-05 (path injection in `{{COPILOT_DIR}}`)** and **T-05-07 (info disclosure in toast)**: dispositions are `accept` -- no implementation work required.

## Self-Check: PASSED

Files exist:
- FOUND: scripts/run-daily.ps1.template
- FOUND: scripts/run-heartbeat.ps1.template
- FOUND: scripts/tests/Wrappers.Tests.ps1

Commits exist:
- FOUND: 6c77345 (feat wrapper templates)
- FOUND: 493f64a (test Pester smoke)
