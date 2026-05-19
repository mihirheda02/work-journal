---
phase: 08-scheduler-registration-subcommand
verified: 2026-05-19T00:00:00Z
status: human_needed
score: 5/5 must-haves verified (automatable); 5 success criteria gated on manual on-laptop smoke
overrides_applied: 0
human_verification:
  - test: "Run `work-journal install-schedule` on Mihir's laptop, then open taskschd.msc → Task Scheduler Library → WorkJournal"
    expected: "Two tasks present: Daily (daily trigger at config.schedule.daily_time) and Heartbeat (weekly Thursday). Both tasks' Actions tab shows `powershell.exe -NoProfile -ExecutionPolicy Bypass -File <abs path to %LOCALAPPDATA%\\work-journal\\scripts\\run-daily.ps1>` (or run-heartbeat.ps1). No `cd` into a repo root."
    why_human: "UI-only verification of Task Scheduler MMC outcome — no programmatic equivalent gives the same confidence (per 08-VALIDATION.md Manual-Only Verifications)."
  - test: "Suspend laptop past scheduled time, wake, observe Event Log Microsoft-Windows-TaskScheduler/Operational for events 200/201"
    expected: "Daily task fires within Task Scheduler's catch-up window after wake; StartWhenAvailable + WakeToRun behavior confirmed end-to-end."
    why_human: "Cannot reasonably automate sleep/wake cycles in pytest."
  - test: "Edit `config.toml` schedule.daily_time, re-run `work-journal install-schedule`, then `Get-ScheduledTask -TaskPath '\\WorkJournal\\'`"
    expected: "Exactly 2 tasks returned (never 3 or 4); Daily task's trigger time matches the new config value (in-place update via Register-ScheduledTask -Force)."
    why_human: "Requires real Task Scheduler service + an actual edit cycle; pytest mocks subprocess so cannot probe the live scheduler state."
  - test: "Run `work-journal uninstall-schedule` twice in succession"
    expected: "First run: prints `  removed \\WorkJournal\\Daily` and `  removed \\WorkJournal\\Heartbeat`, exits 0. Second run: prints `nothing to remove`, exits 0 (no stack trace)."
    why_human: "Behavior of the PS branch-on-Get-ScheduledTask-result is exercised only against the real ScheduledTasks COM service."
  - test: "Install on Mon/Tue, observe heartbeat firing the following Thursday at the configured daily_time"
    expected: "Heartbeat task fires on Thursday at `config.schedule.daily_time`; if last_successful_run is stale > 7d, NOTIF-03 toast/event-log ladder fires (rc==3 path in run-heartbeat.ps1)."
    why_human: "Requires real wall-clock + week-long observation."
  - test: "On a Windows shell with Pester installed, run `Invoke-Pester scripts/tests/install-tasks.Tests.ps1`, `Invoke-Pester scripts/tests/Wrappers.Tests.ps1`, `Invoke-Pester scripts/tests/Uninstall.Tests.ps1`"
    expected: "All Pester contract assertions pass. install-tasks.Tests.ps1 has 5 Its (named params, -Force, -WakeToRun + -StartWhenAvailable, -LogonType Interactive, \\WorkJournal\\ task path)."
    why_human: "Pester smokes are documented manual-only (08-VALIDATION.md) — no Windows CI runner in scope."
---

# Phase 8: Scheduler Registration Subcommand — Verification Report

**Phase Goal:** Replace `scripts\install.ps1` with first-class `work-journal install-schedule` / `uninstall-schedule` subcommands that register/remove the Daily + Heartbeat tasks under `\WorkJournal\` via `schtasks.exe`/`Register-ScheduledTask`, using absolute pipx-binary paths, `StartWhenAvailable + WakeToRun + user-session` context, idempotent re-install, safe uninstall.

**Verified:** 2026-05-19
**Status:** human_needed — implementation complete and unit-tested; ROADMAP Success Criteria require on-laptop manual smoke (taskschd.msc inspection, wake-from-sleep, multi-day heartbeat observation) that cannot be automated.
**Re-verification:** No — initial verification.

## Goal Achievement

### Observable Truths (ROADMAP Success Criteria)

| # | Truth | Status | Evidence |
|---|-------|--------|----------|
| 1 | After `pipx install ./wheel` + `work-journal install-schedule`, two tasks appear under `\WorkJournal\` invoking the absolute pipx binary | ✓ VERIFIED (code) / ? UNCERTAIN (live) | Code: `install_schedule.py:170-205` renders wrappers with `{{WORK_JOURNAL_EXE}}` = absolute `shutil.which("work-journal")` result and invokes `install-tasks.ps1` with `-WrapperPath` + `-WorkingDirectory` set to abs paths under `platformdirs.user_data_dir("work-journal", appauthor=False) / "scripts"`. install-tasks.ps1:51-59 calls `Register-ScheduledTask -TaskPath '\WorkJournal\' -TaskName $TaskName … -Force`. Live MMC inspection deferred to human. |
| 2 | Daily task fires after wake / missed trigger, runs in user session (not SYSTEM), succeeds regardless of working directory | ✓ VERIFIED (code) / ? UNCERTAIN (wake-test) | install-tasks.ps1:26-38 sets `-StartWhenAvailable`, `-WakeToRun`, `-LogonType Interactive`, `-RunLevel Limited`. Wrapper templates (run-daily.ps1.template:14-17) use `& '{{WORK_JOURNAL_EXE}}' run` with abs path baked in — no `cd` to repo root. Test `test_cwd_04_absolute_paths_passed_to_ps` PASSED. Real sleep/wake cycle requires human. |
| 3 | Re-running `install-schedule` after editing config never produces duplicates | ✓ VERIFIED (code) / ? UNCERTAIN (live) | install-tasks.ps1:59 uses `Register-ScheduledTask … -Force` — atomic in-place replace per Microsoft docs. Test `test_sched_05_idempotent_register_force` PASSED (asserts `-Force` present in non-comment lines). `Get-ScheduledTask -TaskPath '\WorkJournal\'` count check is the human verification. |
| 4 | `uninstall-schedule` removes both tasks; safe-when-absent exits 0 with "nothing to remove" | ✓ VERIFIED | uninstall-tasks.ps1:19-32 implements safe-when-absent path: `Get-ScheduledTask -ErrorAction SilentlyContinue` per task, conditional `Unregister-ScheduledTask`, prints `nothing to remove` + `exit 0` when both absent. Tests `test_sched_04_safe_when_absent` + `test_sched_04_removal_when_present` + `test_sched_04_uninstall_script_uses_silently_continue` all PASSED. |
| 5 | Heartbeat fires at fixed offset from daily time so missed run surfaces via NOTIF-03 within a week | ✓ VERIFIED (code) / ? UNCERTAIN (week-long) | install_schedule.py:194-204 registers Heartbeat with `-TriggerType Weekly -DayOfWeek Thursday -At <same as daily_time>`. run-heartbeat.ps1.template:23-37 preserves rc==3 BurntToast block (NOTIF-03 / D-08 carry-forward). Test `test_sched_03_heartbeat_weekly_thursday` PASSED. Real week-long observation requires human. |

**Score (automatable):** 5/5 truths supported by code + passing tests. 5 truths additionally gated on manual verification per 08-VALIDATION.md.

### Required Artifacts

| Artifact | Expected | Status | Details |
|----------|----------|--------|---------|
| `src/work_journal/cli/install_schedule.py` | cmd_install_schedule entry + _ps_invoke + _render_template + _scripts_dir | ✓ VERIFIED | 217 lines; all 4 exports present; wired via cli/__init__.py:227-230 (WIRED). |
| `src/work_journal/cli/uninstall_schedule.py` | cmd_uninstall_schedule entry | ✓ VERIFIED | 85 lines; local _ps_invoke (intentional test seam); wired via cli/__init__.py:231-234 (WIRED). |
| `src/work_journal/resources/scripts/install-tasks.ps1` | Parameterized Register-ScheduledTask -Force; Daily/Weekly triggers | ✓ VERIFIED | 59 lines; named params with [Parameter(Mandatory)] + [ValidateSet]; -Force on line 59. |
| `src/work_journal/resources/scripts/uninstall-tasks.ps1` | Idempotent; safe-when-absent | ✓ VERIFIED | 48 lines; ErrorActionPreference=Continue; per-task SilentlyContinue + conditional Unregister; COM folder cleanup wrapped in try/catch. |
| `src/work_journal/resources/scripts/assert-tasks.ps1` | Post-install count==2 + UserId + LogonType assertion | ✓ VERIFIED | 32 lines; accepts both DOMAIN\user and SAM short name per D-D3; emits `Tasks registered:` summary. |
| `src/work_journal/resources/scripts/run-daily.ps1.template` | Uses {{WORK_JOURNAL_EXE}} + {{COPILOT_DIR}}, no {{REPO_ROOT}}, no .venv | ✓ VERIFIED | 17 lines; both v2 tokens present; v1 token absent; no `python -m work_journal`; no `.venv`. |
| `src/work_journal/resources/scripts/run-heartbeat.ps1.template` | Same v2 contract + rc==3 BurntToast block preserved | ✓ VERIFIED | 40 lines; v2 tokens present; rc==3 BurntToast block intact (lines 23-37) with state.json path + Import-Module BurntToast + New-BurntToastNotification. |
| `scripts/tests/install-tasks.Tests.ps1` | Pester smoke for packaged installer contract | ✓ VERIFIED | Created (file present in scripts/tests/). |
| Deletion: `scripts/install.ps1`, `scripts/uninstall.ps1` | Removed per D-D4 | ✓ VERIFIED | Confirmed deleted: `git log --diff-filter=D` shows commit `91fb05a` removed both. Not present on disk. |
| Deletion: `scripts/run-daily.ps1`, `scripts/run-heartbeat.ps1` | Removed per Plan 04 success criterion | ⚠️ WARNING | **Files STILL PRESENT on disk** containing v1 content (`$repoRoot = 'C:\Users\mihirheda\source\repos\work-journal'`, `.venv\Scripts\python.exe`, `python -m work_journal`). However, `.gitignore` lines 15-17 ignore these paths and `git ls-files scripts/` confirms they are NOT tracked. Plan 04 SUMMARY claim "already absent before Plan 04 began" was true in the git-tracked sense, false in the on-disk sense. Files are filesystem residue from old v1 install — do not affect the shipped wheel, are confusing but not goal-breaking. |

### Key Link Verification

| From | To | Via | Status | Details |
|------|----|----|--------|---------|
| `cli/__init__.py:build_parser` | `cmd_install_schedule` / `cmd_uninstall_schedule` | argparse subparser + lazy import dispatch | ✓ WIRED | `build_parser()` output includes `install-schedule` and `uninstall-schedule`; dispatch at lines 227-234. |
| `cli/install_schedule.py` | `install-tasks.ps1` | `importlib.resources.as_file` → `subprocess.run powershell.exe -File` | ✓ WIRED | Lines 179-205 wrap two _ps_invoke calls (Daily + Heartbeat) in one `as_file` context. |
| `cli/install_schedule.py` | `assert-tasks.ps1` | `importlib.resources.as_file` → `_ps_invoke` | ✓ WIRED | Lines 212-215. |
| `cli/install_schedule.py` | `Config.load` | direct import + call | ✓ WIRED | Line 146 (pre-flight); ConfigMissing/ConfigInvalid propagate to central handler. |
| `cli/install_schedule.py` | `shutil.which` | module-level shutil.which on "work-journal" + "copilot" | ✓ WIRED | Lines 148, 153; both branches raise WorkJournalError with named remediation on None. |
| `cli/uninstall_schedule.py` | `uninstall-tasks.ps1` | `importlib.resources.as_file` → `_ps_invoke` | ✓ WIRED | Lines 74-76. |

### Data-Flow Trace (Level 4)

| Artifact | Data Variable | Source | Produces Real Data | Status |
|----------|---------------|--------|--------------------|--------|
| `install_schedule.cmd_install_schedule` | `cfg.schedule.daily_time` | `Config.load()` (Phase 6/7 pydantic) | Yes (validated HH:MM string from config.toml) | ✓ FLOWING |
| `install_schedule.cmd_install_schedule` | `wj_exe` / `copilot_dir` | `shutil.which()` real PATH resolution | Yes (None → WorkJournalError with remediation; non-None → real absolute path) | ✓ FLOWING |
| `install_schedule._render_template` | rendered wrapper body | `importlib.resources.files(...).read_text` + str.replace | Yes (real template body, real substitution) | ✓ FLOWING |
| `assert-tasks.ps1` summary stdout | per-task NextRunTime | `Get-ScheduledTaskInfo -TaskPath '\WorkJournal\'` real cmdlet call | Yes (live Task Scheduler service) | ✓ FLOWING (in production; mocked in tests) |

### Behavioral Spot-Checks

| Behavior | Command | Result | Status |
|----------|---------|--------|--------|
| CLI exposes install-schedule + uninstall-schedule subparsers | `python -c "...build_parser..."` | `['bootstrap', 'doctor', 'init', 'install-schedule', 'uninstall-schedule', 'heartbeat', 'fetch', 'dry-run', 'run', 'show']` | ✓ PASS |
| Full pytest suite green | `pytest -x -q` | `384 passed, 1 warning in 53.59s` | ✓ PASS |
| Phase-8 specific tests green | `pytest tests/test_install_schedule.py tests/test_uninstall_schedule.py tests/test_resources_packaging.py tests/test_resources.py -v` | `26 passed in 0.84s` | ✓ PASS |
| install_schedule importable | `python -c "from work_journal.cli.install_schedule import cmd_install_schedule"` (implicit via pytest) | succeeds | ✓ PASS |
| Live install-schedule invocation against real Task Scheduler | `work-journal install-schedule` | not executed (would mutate Mihir's task list) | ? SKIP — routed to human verification |

### Probe Execution

No `scripts/*/tests/probe-*.sh` probes declared by phase 8 PLANs (Python project, Pester is the only shell layer and is documented manual-only). Skipped.

### Requirements Coverage

All 6 requirements declared in PLAN frontmatter are accounted for in REQUIREMENTS.md:

| Requirement | Source Plan | Description | Status | Evidence |
|-------------|------------|-------------|--------|----------|
| CWD-04 | 08-01..04 | Tasks invoke absolute path of pipx-installed `work-journal`; success regardless of cwd | ✓ SATISFIED | install_schedule.py:188,201 pass abs `-WrapperPath` + `-WorkingDirectory`; run-daily.ps1.template uses `& '{{WORK_JOURNAL_EXE}}'` (absolute path baked at install time). Test `test_cwd_04_absolute_paths_passed_to_ps` PASSED. |
| SCHED-01 | 08-01..04 | Daily Scheduled Task registered via subcommand (no manual XML edit) | ✓ SATISFIED | install-tasks.ps1 line 46 `New-ScheduledTaskTrigger -Daily -At $At`; line 51-59 `Register-ScheduledTask -TaskPath '\WorkJournal\'`; argparse subcommand wired (cli/__init__.py:83-86). Test `test_sched_01_daily_task_registered` PASSED. |
| SCHED-02 | 08-01..04 | StartWhenAvailable + WakeToRun + user-session (Interactive, not SYSTEM) + abs path | ✓ SATISFIED | install-tasks.ps1:26-38 sets all four. Test `test_sched_02_settings_and_principal` PASSED. |
| SCHED-03 | 08-01..04 | Weekly heartbeat task at fixed offset from daily time | ✓ SATISFIED | install_schedule.py:194-204 registers Heartbeat as Weekly Thursday at same `daily_time`. Test `test_sched_03_heartbeat_weekly_thursday` PASSED. |
| SCHED-04 | 08-01..04 | uninstall-schedule removes both tasks; safe when absent | ✓ SATISFIED | uninstall-tasks.ps1:19-32 implements safe-when-absent + per-task SilentlyContinue. 3 SCHED-04 tests PASSED. |
| SCHED-05 | 08-01..04 | Re-running install is idempotent (Register-ScheduledTask -Force) | ✓ SATISFIED | install-tasks.ps1:59 `-Force`. Test `test_sched_05_idempotent_register_force` PASSED. |

No orphaned requirements: REQUIREMENTS.md maps exactly these 6 IDs to Phase 8 (lines 265, 272-276).

### Anti-Patterns Found

| File | Line | Pattern | Severity | Impact |
|------|------|---------|----------|--------|
| `scripts/run-daily.ps1` (untracked) | entire file | v1 hardcoded `$repoRoot`, `.venv\Scripts\python.exe`, `python -m work_journal` | ⚠️ Warning | Plan 04 explicitly required deletion ("scripts/install.ps1, scripts/uninstall.ps1, scripts/run-daily.ps1, scripts/run-heartbeat.ps1 deleted from repo"). SUMMARY claimed "already absent before Plan 04 began" — true in `git ls-files`, false on disk. Files are in `.gitignore` so they don't ship in the wheel, but their presence on Mihir's working tree contradicts the phase's "v2 replaces v1" narrative. Recommend Mihir delete them manually. |
| `scripts/run-heartbeat.ps1` (untracked) | entire file | Same as above | ⚠️ Warning | Same as above. |
| `install_schedule.py`, `uninstall_schedule.py` | _ps_invoke | encoding="utf-8" without errors="replace" — flagged in 08-REVIEW.md WR-02 | ⚠️ Warning (carried from review) | PS often writes cp1252 stdout/stderr; on non-ASCII byte raises UnicodeDecodeError bypassing WorkJournalError envelope. Review noted; not a phase-blocker (the install-schedule happy path produces ASCII-only PS output in practice). |
| `install-tasks.ps1`, `assert-tasks.ps1`, `uninstall-tasks.ps1`, templates | (none) | No TBD/FIXME/XXX/TODO markers found in any phase-8 source | ℹ️ Info | Clean — no debt markers. |

No 🛑 BLOCKER anti-patterns: no unresolved debt markers; all stub-like patterns (e.g. empty try/catch in uninstall-tasks.ps1:38-48) are intentional (best-effort folder cleanup, documented). The two ⚠️ WARNINGs do not falsify any ROADMAP Success Criterion — the v2 system is fully functional; the v1 wrapper residue is cosmetic.

### Human Verification Required

Per 08-VALIDATION.md "Manual-Only Verifications" + the ROADMAP Success Criteria that reference real Task Scheduler behavior:

1. **taskschd.msc inspection** — see frontmatter.
2. **Wake-from-sleep replay** — see frontmatter.
3. **Idempotent re-install (Get-ScheduledTask count)** — see frontmatter.
4. **Round-trip uninstall (twice)** — see frontmatter.
5. **Heartbeat fires Thursday** — see frontmatter.
6. **Invoke-Pester for all 3 .Tests.ps1 files** — see frontmatter.

### Gaps Summary

**No goal-breaking gaps.** Implementation is code-complete, fully unit-tested (384/384 pytest GREEN, 26/26 phase-8 specific GREEN), and correctly wired through the CLI dispatch. The Python composition layer (install_schedule.py / uninstall_schedule.py) exercises the right PowerShell argv shape; the PowerShell layer (install-tasks.ps1 / assert-tasks.ps1 / uninstall-tasks.ps1) carries the v1 verified cmdlet block verbatim with the required parameterization; templates render to %LOCALAPPDATA% with absolute pipx paths baked in (no cwd dependency); WorkJournalError surfaces through the existing failure-notify ladder.

**Two notable concerns, both non-blocking:**

1. **Filesystem residue** (`scripts/run-daily.ps1`, `scripts/run-heartbeat.ps1`): present on disk, git-ignored, contain v1 content. Plan 04's success criterion required their deletion; the SUMMARY documentation drift here is technically true (no git history) but practically misleading (files visible to anyone running `ls scripts/`). Recommend manual cleanup.

2. **Manual-only verifications outstanding:** the ROADMAP's 5 Success Criteria all hinge on real Task Scheduler service behavior that pytest mocks cannot exercise. 08-VALIDATION.md explicitly documents this as Manual-Only — no Windows CI runner is in scope. This is the dominant reason the status is `human_needed` rather than `passed`.

---

_Verified: 2026-05-19_
_Verifier: Claude Opus 4.7 (1M context) (gsd-verifier)_
