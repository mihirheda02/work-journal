---
status: partial
phase: 08-scheduler-registration-subcommand
source: [08-VERIFICATION.md]
started: 2026-05-19T20:30:00Z
updated: 2026-05-19T20:30:00Z
---

## Current Test

[awaiting human testing]

## Tests

### 1. Inspect Task Scheduler MMC after install-schedule
expected: Two tasks present under `\WorkJournal\`: Daily (daily trigger at `config.schedule.daily_time`) and Heartbeat (weekly Thursday). Both Actions tabs show `powershell.exe -NoProfile -ExecutionPolicy Bypass -File <abs path to %LOCALAPPDATA%\work-journal\scripts\run-daily.ps1>` (or `run-heartbeat.ps1`). No `cd` into a repo root.
result: [pending]

### 2. Sleep/wake cycle — verify StartWhenAvailable + WakeToRun
expected: Suspend laptop past scheduled time, wake, observe Event Log `Microsoft-Windows-TaskScheduler/Operational` for events 200/201. Daily task fires within Task Scheduler's catch-up window after wake.
result: [pending]

### 3. Idempotent re-install
expected: Edit `config.toml` `schedule.daily_time`, re-run `work-journal install-schedule`, then `Get-ScheduledTask -TaskPath '\WorkJournal\'` returns exactly 2 tasks (never 3 or 4); Daily task's trigger time matches the new config value.
result: [pending]

### 4. Round-trip uninstall — safe-when-absent
expected: First `work-journal uninstall-schedule` run: prints `  removed \WorkJournal\Daily` and `  removed \WorkJournal\Heartbeat`, exits 0. Second run: prints `nothing to remove`, exits 0 (no stack trace).
result: [pending]

### 5. Heartbeat weekly fire
expected: Install on Mon/Tue, observe Heartbeat firing the following Thursday at `config.schedule.daily_time`; if `last_successful_run` is stale > 7d, NOTIF-03 toast/event-log ladder fires (rc==3 path in run-heartbeat.ps1).
result: [pending]

### 6. Pester smokes on Windows shell
expected: On a Windows shell with Pester installed: `Invoke-Pester scripts/tests/install-tasks.Tests.ps1`, `Invoke-Pester scripts/tests/Wrappers.Tests.ps1`, `Invoke-Pester scripts/tests/Uninstall.Tests.ps1` — all Pester contract assertions pass. `install-tasks.Tests.ps1` has 5 Its (named params, `-Force`, `-WakeToRun + -StartWhenAvailable`, `-LogonType Interactive`, `\WorkJournal\` task path).
result: [pending]

## Summary

total: 6
passed: 0
issues: 0
pending: 6
skipped: 0
blocked: 0

## Gaps
