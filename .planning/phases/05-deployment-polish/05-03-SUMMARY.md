# 05-03 SUMMARY — scripts/install.ps1 (one-command installer)

**Plan:** 05-03 (DEPLOY-02 / DEPLOY-03)
**Status:** **COMPLETE** — all 9 UAT steps PASS; bonus doubled-dir migration shipped.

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

## UAT iterations

### Iteration #1 (2026-05-15) — FAILED at step 1, install.ps1 step 2

`python -m work_journal --version` returned: `No module named work_journal.__main__; 'work_journal' is a package and cannot be directly executed`. install.ps1 line 43 then threw "work-journal CLI not installed".

**Root cause:** `src/work_journal/__main__.py` was never created, even though research/ARCHITECTURE.md:90 documented it as the canonical entry and the wrapper templates from 05-02 use `python -m work_journal run` / `... heartbeat`. Without `__main__.py`, scheduled-task runs would also have failed on first fire.

**Secondary cause discovered while iterating:** Mihir's `.venv` was missing `pip` and `pyyaml` (stale from a prior partial setup). Resolved via `python -m ensurepip --upgrade` then `pip install -e .`.

**Fix:** `c507af9` — minimal `src/work_journal/__main__.py` that mirrors `[project.scripts]` (`sys.exit(main())`).

**Re-test on orchestrator side:**
- `.venv/Scripts/python.exe -m work_journal --version` → `0.1.0` (exit 0)
- Full pytest suite: 262/262 passing

### Iteration #2 (2026-05-15) — FAILED at install.ps1 step 3

`Install-PackageProvider -Name NuGet -MinimumVersion 2.8.5.201 -Force` errored with "No match was found for the specified search criteria for the provider 'NuGet'". PowerShell 7+ ships with NuGet pre-bundled in PackageManagement; corp networks also commonly block oneget.azureedge.net (the bootstrap source).

**Fix:** `e8977b5` — wrap install in `Get-PackageProvider -ListAvailable` presence check; only install when missing.

### Iteration #3 (2026-05-15) — FAILED at install.ps1 step 5

`ConvertFrom-Json` choked on doctor's first stdout line ("Unexpected character T at position 10"). Phase 1's structured logger writes the `cli.invoked` INFO line to stdout BEFORE the JSON body when `--json` is requested.

**Fix:** `23ab7da` — `Invoke-DoctorJson` helper isolates JSON by finding the first line beginning with `{` and parsing from there. Applied to both initial doctor call and the post-bootstrap re-check.

**Long-term TODO (deferred):** suppress non-JSON stdout in `cli/doctor.py` when `--json` set — Phase 1 codebase fix, not in scope here.

### Iteration #4 (2026-05-15) — FAILED at install.ps1 step 11 (post-install assertion)

Tasks were correctly registered (steps 9 + 10 succeeded; both `Daily` and `Heartbeat` showed "Registering new task"). Assertion threw "UserId mismatch: expected 'REDMOND\mihirheda', got 'mihirheda'". `Get-ScheduledTask Principal.UserId` returns the SAM name (no domain prefix) after the SID round-trip when the principal matches the local logon context.

**Fix:** `43f4da4` — assertion now accepts either `DOMAIN\user` or just SAM name. The actual stored UserId is unchanged (still set via `-UserId "$env:USERDOMAIN\$env:USERNAME"` at registration).

### Iteration #5 (2026-05-15) — UAT steps 1 + 5 PASS

Re-run after iteration #4 fix succeeded end-to-end:

```
Installing work-journal scheduled tasks under \WorkJournal\...
NuGet provider already present (skipping Install-PackageProvider).
Installing BurntToast (CurrentUser scope)...
Running doctor pre-check...
Doctor: healthy
Running dry-run smoke test for 2026-05-15...
[real journal bullets emitted]
Resolved copilot.exe directory: C:\Users\mihirheda\AppData\Local\Microsoft\WinGet\Links
Rendered: ...\scripts\run-daily.ps1
Rendered: ...\scripts\run-heartbeat.ps1
Replacing existing task: \WorkJournal\Daily
Replacing existing task: \WorkJournal\Heartbeat

Install complete. Tasks registered:
  \WorkJournal\Daily      NextRunTime: 5/15/2026 5:30:00 PM
  \WorkJournal\Heartbeat  NextRunTime: 5/21/2026 5:30:00 PM
```

UAT step 1 ✓ (full sequence) AND step 5 ✓ (idempotent — both tasks logged "Replacing existing task" on this re-run). NextRunTime values are correct (5:30pm for Daily, Thursday 5/21 for Heartbeat).

### Iteration #6 (2026-05-15) — UAT steps 2/3/4/6/7 PASS, step 8 surfaces doubled-dir

Steps 2/3/4/6 (Get-ScheduledTask queries + taskschd.msc visual) all confirmed:
- 2 tasks Ready under `\WorkJournal\`
- Principal: `mihirheda` (SAM), LogonType `Interactive`, RunLevel `Limited`
- Settings: StartWhenAvailable=True, WakeToRun=True, ExecutionTimeLimit=PT30M, MultipleInstances=IgnoreNew
- Heartbeat trigger: Thursday 5/21 5:30pm
- taskschd.msc shows both tasks correctly under WorkJournal folder

Step 7: right-click Daily → Run → PowerShell window opened, ran the full pipeline (catch-up logic backfilled 5/14 + 5/15 in `2026/05.md`), then closed. The interactive PS window is by-design for `LogonType=Interactive` (DEPLOY-03 trade-off — no stored password vs. brief flash on screen).

Step 8 surfaced a documentation/path bug: state.json was NOT at the documented `%LOCALAPPDATA%\work-journal\state.json` — `platformdirs.user_data_dir("work-journal")` defaults `appauthor=appname` on Windows, doubling the directory to `%LOCALAPPDATA%\work-journal\work-journal\state.json`.

Once the corrected path was used:
- `Copy-Item` backup ✓
- Forced `last_successful_run_utc` to 8 days ago ✓
- `& .\scripts\run-heartbeat.ps1` → `$LASTEXITCODE = 3` ✓
- BurntToast notification appeared in Action Center ✓ (D-08, D-10 hard dep both proven)

### Iteration #7 (2026-05-15) — doubled-dir cleanup

Followup fix added per Mihir's request: drop the appauthor doubling at both call sites (`state/store`, `obs/logging`) + idempotent on-load migration that moves any pre-Phase-5 `<dir>/work-journal/state.json` up to `<dir>/state.json`. Three new tests cover migrate, skip-when-new-exists, and no-op-when-empty cases. Mihir verified post-fix: state.json migrated to flat path, old doubled directory gone, doctor healthy.

### Step 9 — restore

`Move-Item -Force` restored Mihir's real state.json from the .bak file; doctor reports healthy again.

### UAT outcome

**ALL 9 STEPS PASS.** Plus doubled-dir cleanup as bonus. 05-03 complete.

## Commits

- `e19dbc3` — feat(05-03): add scripts/install.ps1 11-step idempotent installer (DEPLOY-02/03)
- `b38a62c` — docs(05-03): SUMMARY for install.ps1 plan
- `c507af9` — fix(05-03): add work_journal/__main__.py (UAT iteration #1)
- `55559cb` — docs(05-03): SUMMARY iteration #1 (record __main__.py fix + venv repair)
- `e8977b5` — fix(05-03): skip Install-PackageProvider when NuGet present (UAT iteration #2)
- `23ab7da` — fix(05-03): tolerate Phase 1 logger noise in doctor --json output (UAT iteration #3)
- `43f4da4` — fix(05-03): accept SAM-name UserId in post-install assertion (UAT iteration #4)
- (this commit) — docs(05-03): SUMMARY UAT iterations #2–#5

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
