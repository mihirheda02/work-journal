# 05-03 SUMMARY — scripts/install.ps1 (one-command installer)

**Plan:** 05-03 (DEPLOY-02 / DEPLOY-03)
**Status:** Task 1 complete; Task 2 (human-verify checkpoint) **awaiting UAT**.

## What was built

`scripts/install.ps1` — 216-line PowerShell installer implementing the 11-step idempotent sequence from `05-RESEARCH.md` Section 8:

1. venv presence check (`Test-Path .venv\Scripts\python.exe`)
2. work-journal CLI entrypoint check (`python -m work_journal --version`)
3. PSGallery trust + NuGet provider bootstrap (RESEARCH Pitfall 2/3 — silences interactive prompts in scheduled-task contexts)
4. `Install-Module BurntToast -Scope CurrentUser -Force -AcceptLicense` (D-10 hard dep)
5. `doctor --json` pre-check with **corrected D-02 routing** (RESEARCH §6):
   - healthy → proceed
   - any non-token, non-`last_run_age` failure → abort with detail
   - token_cache fail with `az login required|AADSTS|not logged in` → abort with `az login` remediation
   - token_cache fail otherwise (chatId missing) → run `bootstrap`, re-run doctor, abort if still unhealthy
6. `dry-run --date <today>` smoke test (D-01)
7. `Get-Command copilot` → resolves directory, used for wrapper PATH munge (D-03)
8. Render `run-daily.ps1` and `run-heartbeat.ps1` from `.template` files via literal `.Replace('{{REPO_ROOT}}', $repoRoot).Replace('{{COPILOT_DIR}}', $copilotDir)` — avoids regex-escape pitfalls
9. Register `\WorkJournal\Daily` task (Daily 5:30pm trigger)
10. Register `\WorkJournal\Heartbeat` task (Weekly Thursday 5:30pm trigger — D-09)
11. Post-install assertion: exactly 2 tasks with `UserId='$env:USERDOMAIN\$env:USERNAME'` and `LogonType=Interactive`

Both task registrations use the verbatim DEPLOY-03 settings block: `LogonType=Interactive`, `RunLevel=Limited`, `StartWhenAvailable`, `WakeToRun`, `AllowStartIfOnBatteries`, `DontStopIfGoingOnBatteries`, `ExecutionTimeLimit=PT30M`, `MultipleInstances=IgnoreNew`, `Compatibility=Win8`. Re-runs are silently idempotent via `-Force`. Each registration logs `"Replacing existing task"` or `"Registering new task"` (RESEARCH Pitfall 8).

## Structural verify

Plan's 22-pattern regex contract: **PASS** (verify run via `scripts/.verify-install.ps1` then deleted).

## Tasks

| # | Type | Status | Notes |
|---|------|--------|-------|
| 1 | auto | complete | install.ps1 written + structural verify pass + committed (`e19dbc3`) |
| 2 | checkpoint:human-verify | **awaiting UAT** | 9-step manual UAT on Mihir's laptop required — see PLAN `<how-to-verify>` |

## Commits

- `e19dbc3` — feat(05-03): add scripts/install.ps1 11-step idempotent installer (DEPLOY-02/03)
- `b38a62c` — docs(05-03): SUMMARY for install.ps1 plan
- `c507af9` — fix(05-03): add work_journal/__main__.py (UAT iteration #1)

## UAT iterations

### Iteration #1 (2026-05-15) — FAILED at step 1, install.ps1 step 2

`python -m work_journal --version` returned: `No module named work_journal.__main__; 'work_journal' is a package and cannot be directly executed`. install.ps1 line 43 then threw "work-journal CLI not installed".

**Root cause:** `src/work_journal/__main__.py` was never created, even though research/ARCHITECTURE.md:90 documented it as the canonical entry and the wrapper templates from 05-02 use `python -m work_journal run` / `... heartbeat`. Without `__main__.py`, scheduled-task runs would also have failed on first fire.

**Secondary cause discovered while iterating:** Mihir's `.venv` was missing `pip` and `pyyaml` (stale from a prior partial setup). Resolved via `python -m ensurepip --upgrade` then `pip install -e .`.

**Fix:** `c507af9` — minimal `src/work_journal/__main__.py` that mirrors `[project.scripts]` (`sys.exit(main())`).

**Re-test on orchestrator side:**
- `.venv/Scripts/python.exe -m work_journal --version` → `0.1.0` (exit 0)
- Full pytest suite: 262/262 passing

## Files modified

- `scripts/install.ps1` (new, 216 lines)
- `.planning/phases/05-deployment-polish/05-03-SUMMARY.md` (this)

## Deviations

- **Task 1 implementation refactor (mid-task).** Initial draft used a `foreach ($def in $taskDefs)` loop with `-TaskName $taskName` variable substitution. The plan's structural-verify regex requires literal `TaskName 'Daily'` and `TaskName 'Heartbeat'` substrings (the spec is testing the source contains explicit task-name literals so future readers can grep them). Refactored to two explicit `Register-ScheduledTask` blocks. Behavior is identical; verify now passes 22/22.
- **Plan dispatched twice as a subagent** (worktree mode, then sequential mode); both attempts hit harness sandbox-permission denials on the spawned executor. Orchestrator completed Task 1 inline. No SUMMARY was lost — a brand-new SUMMARY (this file) was written from scratch after the inline completion.

## Resume signal (from PLAN)

> Type "approved" if all 9 verification steps pass. If any step fails, describe the failure with the exact error/output and we'll iterate on install.ps1 before moving to Plan 05 (README).

## What Mihir needs to do

Pre-flight: `az account show` works, `copilot --version` works, OneDrive for Business signed in.

1. From repo root: `C:\Users\mihirheda\source\repos\work-journal\.venv\Scripts\python.exe: No module named work_journal.__main__; 'work_journal' is a package and cannot be directly executed
Exception: C:\Users\mihirheda\source\repos\work-journal\scripts\install.ps1:43
Line |
  43 |      throw "work-journal CLI not installed (run: pip install -e .)"
     |      ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
     | work-journal CLI not installed (run: pip install -e .)`
   Expect: doctor healthy (or routes through bootstrap once); dry-run prints today's summary; BurntToast install reports success/already; both wrappers render; final output lists "Replacing/Registering" for each task and "Install complete." with two NextRunTime values.
2. `Get-ScheduledTask -TaskPath '\WorkJournal\' | Select-Object TaskName, State` → 2 rows (Daily, Heartbeat), both Ready.
3. `(Get-ScheduledTask -TaskPath '\WorkJournal\' -TaskName Daily).Principal | Format-List UserId, LogonType, RunLevel` → matches `$env:USERDOMAIN\$env:USERNAME`, Interactive, Limited.
4. `(Get-ScheduledTask -TaskPath '\WorkJournal\' -TaskName Daily).Settings | Format-List StartWhenAvailable, WakeToRun, ExecutionTimeLimit, MultipleInstances` → True/True/PT30M/IgnoreNew.
5. Re-run `.\scripts\install.ps1` → idempotent (logs "Replacing existing task" both times); exit 0.
6. `taskschd.msc` → Library → WorkJournal → both present, triggers correct (Daily 5:30pm; Heartbeat Thu 5:30pm).
7. Right-click Daily → Run → brief PS window opens/closes; `work-journal show` shows today's entry.
8. Edit `%LOCALAPPDATA%\work-journal\state.json` → set `last_successful_run_utc` 8 days ago. Run `& .\scripts\run-heartbeat.ps1` → `$LASTEXITCODE = 3`, BurntToast appears in Action Center.
9. Restore `state.json`.

If any step fails: capture the exact error/output. Wave 3 (README rewrite) is gated behind UAT approval since the README documents the install flow.
