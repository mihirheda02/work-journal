---
status: resolved
phase: 09-v1-v2-migration-teammate-onboarding-docs
source: [09-VERIFICATION.md]
started: 2026-05-19T22:35:00Z
updated: 2026-05-20T18:45:00Z
---

## Current Test

[all tests complete]

## Tests

### 1. Mihir's actual v1→v2 cutover on his laptop
expected: Running `pipx install ./wheel` over the existing v1 install, then any `work-journal` subcommand: config.toml appears at %APPDATA%/work-journal/ populated from v1 env+state; state.json unchanged; exactly one `migrate.completed` log line in %LOCALAPPDATA%/work-journal/logs/; next daily run resumes without re-processing days.
result: pass
note: Confirmed during Group 1 UAT 2026-05-20.

### 2. Fresh teammate onboarding end-to-end in <15 min
expected: Teammate with no prior install downloads wheel + onboard.ps1, runs `.\onboard.ps1`, the 7 steps complete (pipx install → az login → Copilot CLI check → init → doctor → BurntToast → install-schedule), next day a journal entry appears in their OneDrive.
result: pass
note: Simulated fresh install (uninstall-schedule + pipx uninstall + delete %LOCALAPPDATA%\work-journal) then ran onboard.ps1 — all 7 steps passed including full init wizard walkthrough. CR-01 (pipx ensurepath) was already fixed in shipped onboard.ps1. Tested 2026-05-20.

### 3. Re-running migration when v2 config exists
expected: On a machine with a v2 config.toml in place, running any subcommand triggers `migrate.already_v2` log line; config.toml bytes unchanged; no overwrite.
result: pass
note: Observed `migrate.already_v2` log line during onboard.ps1 step 5 (doctor) on the idempotent run. SC #5 wording says "config already migrated, skipping"; implementation emits structured event `migrate.already_v2`. Acceptable per RESEARCH event-taxonomy contract. Tested 2026-05-20.

## Summary

total: 3
passed: 3
issues: 0
pending: 0
skipped: 0
blocked: 0

## Gaps

None — all 3 human UAT items confirmed pass on Mihir's laptop 2026-05-20.
