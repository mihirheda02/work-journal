---
status: partial
phase: 09-v1-v2-migration-teammate-onboarding-docs
source: [09-VERIFICATION.md]
started: 2026-05-19T22:35:00Z
updated: 2026-05-19T22:35:00Z
---

## Current Test

[awaiting human testing]

## Tests

### 1. Mihir's actual v1→v2 cutover on his laptop
expected: Running `pipx install ./wheel` over the existing v1 install, then any `work-journal` subcommand: config.toml appears at %APPDATA%/work-journal/ populated from v1 env+state; state.json unchanged; exactly one `migrate.completed` log line in %LOCALAPPDATA%/work-journal/logs/; next daily run resumes without re-processing days.
result: [pending]

### 2. Fresh teammate onboarding end-to-end in <15 min
expected: Teammate with no prior install downloads wheel + onboard.ps1, runs `.\onboard.ps1`, the 7 steps complete (pipx install → az login → Copilot CLI check → init → doctor → BurntToast → install-schedule), next day a journal entry appears in their OneDrive.
result: [pending]
note: Code review CR-01 flags that `pipx ensurepath` is not invoked — on a fresh machine the `work-journal` shim may not be on PATH for steps 4-7. Fix likely needed before this test will pass.

### 3. Re-running migration when v2 config exists
expected: On a machine with a v2 config.toml in place, running any subcommand triggers `migrate.already_v2` log line; config.toml bytes unchanged; no overwrite.
result: [pending]
note: SC #5 wording says "config already migrated, skipping"; implementation emits structured event `migrate.already_v2`. Acceptable per RESEARCH event-taxonomy contract.

## Summary

total: 3
passed: 0
issues: 0
pending: 3
skipped: 0
blocked: 0

## Gaps
