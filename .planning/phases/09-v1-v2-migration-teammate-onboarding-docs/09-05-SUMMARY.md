---
phase: 09-v1-v2-migration-teammate-onboarding-docs
plan: 05
subsystem: onboarding
tags: [powershell, orchestrator, onboarding, pkg-06]
requires: [PKG-06]
provides: [scripts/onboard.ps1]
affects: []
tech-stack:
  added: []
  patterns:
    - "PowerShell try/catch per step with exit-code = step-number on first failure"
    - "Get-Command <bin> -ErrorAction SilentlyContinue presence checks (idempotent re-run)"
    - "& <native>; if (\\$LASTEXITCODE -ne 0) { ... } exit-code propagation (mirrors scripts/run-daily.ps1)"
key-files:
  created:
    - scripts/onboard.ps1
  modified: []
decisions:
  - "D-05 step order locked in code: pipx -> az -> copilot -> init -> doctor -> BurntToast -> install-schedule"
  - "D-04 single-wheel glob: zero or multiple wheels both fail fast in step 1"
  - "PSAvoidUsingWriteHost suppressed at script scope via SuppressMessageAttribute (Justification: user-facing console output for interactive onboarding); rejected Write-Information/Write-Verbose because the steps' colored status lines are the script's whole UX"
  - "Empty catch on best-effort next-daily-time print replaced with Write-Verbose to satisfy PSAvoidUsingEmptyCatchBlock"
  - "File saved with UTF-8 BOM to satisfy PSUseBOMForUnicodeEncodedFile (file contains ✓/✗/em-dash glyphs)"
metrics:
  duration: "~10 min"
  completed: 2026-05-19
  tasks: 1
  files: 1
---

# Phase 9 Plan 05: scripts/onboard.ps1 7-step orchestrator Summary

7-step PowerShell onboarding orchestrator for teammates, implementing the D-05 locked sequence verbatim with per-step named remediation and bail-on-first-failure semantics.

## What Was Built

`scripts/onboard.ps1` (~119 LOC, PSScriptAnalyzer-clean) — the binary that README §Onboarding will instruct teammates to run. Satisfies PKG-06 (the orchestrator IS the onboarding flow).

### Step Order (D-05 locked)

| # | Step | Failure remediation (one-liner) |
|---|------|--------------------------------|
| 1 | pipx install (wheel from `$PSScriptRoot`) | "pipx not on PATH. Install: python -m pip install --user pipx; then python -m pipx ensurepath" / "No work_journal-*.whl found beside onboard.ps1. Download with: gh release download --repo mihirheda/work-journal --pattern '*.whl' --pattern 'onboard.ps1'" / "Multiple wheels found in $PSScriptRoot. Keep only one and retry." |
| 2 | Azure CLI sign-in (`az account show` then `az login` if needed) | "Azure CLI not installed. winget install Microsoft.AzureCLI" / "az login failed. Run manually: az login" |
| 3 | GitHub Copilot CLI presence | "copilot.exe not on PATH. Install: winget install GitHub.cli; then gh extension install github/gh-copilot" |
| 4 | work-journal init | "init wizard reported failure (see output above)" |
| 5 | work-journal doctor | "doctor found issues (per-check remediation already printed above)" |
| 6 | Install-Module BurntToast | "PSGallery blocked by corp policy. Install BurntToast manually from a personal machine and copy %USERPROFILE%\\Documents\\PowerShell\\Modules\\BurntToast\\ to this machine, or skip — toast is optional, the rest of the notify ladder still works." |
| 7 | work-journal install-schedule | "install-schedule failed (see output above; doctor + reconfigure may help)" |

### D-04 Wheel Discovery

```powershell
$wheels = @(Get-ChildItem -Path $PSScriptRoot -Filter 'work_journal-*.whl')
```

Zero matches → step 1 fails with download remediation. Multiple matches → step 1 fails ("Keep only one and retry"). Single match → `pipx install --force $wheels[0].FullName`.

### Final Summary on Success

```
==> Onboarding complete.
    Tasks registered under \WorkJournal\ in Task Scheduler.
    Verify with: Get-ScheduledTask -TaskPath '\WorkJournal\'
    Next daily run at <HH:mm>.   (best-effort, swallowed via Write-Verbose if Get-ScheduledTask not available)
```

## PSScriptAnalyzer Suppression Choices

| Rule | Decision | Rationale |
|------|---------|-----------|
| PSAvoidUsingWriteHost | Script-scope `[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSAvoidUsingWriteHost', '')]` on a `param()` block at module top | Per RESEARCH skeleton, colored `==> Step N/7: ...` headers and ✓/✗ status lines ARE the script's UX. `Write-Information` requires `-InformationAction Continue` and doesn't carry color; `Write-Verbose` is hidden by default. Single attribute keeps the body clean. |
| PSAvoidUsingEmptyCatchBlock | Replaced placeholder comment with `Write-Verbose "Could not derive next daily run time: $($_.Exception.Message)"` in the optional next-run-time block | Same observable behavior (best-effort, never fatal) but satisfies the rule. |
| PSUseBOMForUnicodeEncodedFile | File saved with UTF-8 BOM via `[System.IO.File]::WriteAllText(..., $content, (New-Object System.Text.UTF8Encoding($true)))` | File contains ✓ (U+2713), ✗ (U+2717), and em-dashes (U+2014) in remediation strings; BOM is the rule's accepted resolution. |

Final state: `Invoke-ScriptAnalyzer -Path scripts/onboard.ps1 -Severity @('Error','Warning')` returns zero records.

## Deviations from Plan

None — script matches the RESEARCH §"scripts/onboard.ps1 Shape" skeleton with the structural elements the plan required. The two PSScriptAnalyzer fixes above (BOM, Write-Verbose in empty catch) are not deviations from the plan — the plan explicitly required PSScriptAnalyzer-clean output and called out that suppression choices be made to achieve that.

## Verification

- `Invoke-ScriptAnalyzer -Path scripts/onboard.ps1 -Severity @('Error','Warning')` → **PSScriptAnalyzer clean** (zero records).
- All 7 D-05 step names present in order (greppable via `==> Step 1/7` through `==> Step 7/7`).
- D-04 wheel glob present: `Get-ChildItem -Path $PSScriptRoot -Filter 'work_journal-*.whl'`.
- `exit $n` propagates step number on failure (in `Write-StepFail`).
- `==> Onboarding complete.` final summary present.
- No `Invoke-Expression` / string-based command execution; all native binary invocations use the `&` call operator.
- 119 LOC (within ~80-100 target range, slightly over due to `param()`/SuppressMessage block and per-step try/catch wrappers around all 7 steps for uniform exception surfacing).

## Integration Testing

Deferred per CONTEXT.md §specifics — Mihir's own real-machine cutover is the first real smoke test. No integration-test gate runs in CI for this script.

## Self-Check: PASSED

- FOUND: scripts/onboard.ps1
- FOUND: commit f45b113 (`feat(09-05): add scripts/onboard.ps1 7-step teammate orchestrator`)
