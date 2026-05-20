# Phase 8: Scheduler Registration Subcommand - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in CONTEXT.md — this log preserves the alternatives considered.

**Date:** 2026-05-19
**Phase:** 8-Scheduler Registration Subcommand
**Areas discussed:** Task registration mechanism, PS wrapper templates (keep or eliminate), Heartbeat schedule (configurability), Scope (single responsibility vs install.ps1 successor)

---

## Task registration mechanism

### Q1: Which mechanism for register/unregister?

| Option | Description | Selected |
|--------|-------------|----------|
| PowerShell shell-out (carry v1 pattern) | Carries v1 Phase 5's proven `Register-ScheduledTask -Force` + `New-ScheduledTask*` pattern. Cleanest knobs for StartWhenAvailable/WakeToRun/Interactive. Keeps PS as install-path dep. | ✓ |
| schtasks.exe (Windows-native CLI) | Native, no PS needed. Cost: XML quoting hell for WakeToRun + Interactive; weaker idempotency (delete+create vs in-place -Force). | |
| pywin32 / COM (Python-only) | Pure Python via Task Scheduler 2.0 COM. Most testable. Cost: heavy COM bindings dep for two tasks. | |

**User's choice:** "what do you think?" → Claude recommended PowerShell shell-out → user confirmed.
**Notes:** v1 pattern already validated against real Win11 Enterprise; -Force gives SCHED-05 idempotency for free; pywin32 overkill for two static tasks.

### Q2: How to shape the PS shell-out surface?

| Option | Description | Selected |
|--------|-------------|----------|
| Single parameterized install-tasks.ps1 + uninstall-tasks.ps1 | One generic script handles both tasks by parameter. Less duplication, one mental model, mirrors v1 install.ps1's loop. | ✓ |
| Separate scripts per task | Two install scripts + one uninstall. Smaller per file, more files. | |
| No .ps1 file — inline -Command string | Python builds the PS command line inline. Quoting nightmare, untestable. | |

### Q3: How to satisfy SCHED-05 idempotency on re-run?

| Option | Description | Selected |
|--------|-------------|----------|
| Always Register-ScheduledTask -Force (v1 pattern) | Mirrors v1; tiny extra Task Scheduler churn on no-ops, invisible. | ✓ |
| Diff-and-update only when changed | More PS logic, more failure modes, flaky cmdlet object equality. | |
| Unregister + re-register (clean slate every time) | Brief window where task doesn't exist; conceptually less clean. | |

### Q4: How should uninstall-schedule handle 'safe when tasks don't exist'?

| Option | Description | Selected |
|--------|-------------|----------|
| Per-task existence check, remove if present, exit 0 | Get-ScheduledTask -ErrorAction SilentlyContinue per task; print 'nothing to remove' when absent. Matches SCHED-04. | ✓ |
| try/catch wrap, swallow not-found | Less precise log output. | |
| Per-task remove + optional --delete-rendered-scripts flag | Also removes %LOCALAPPDATA% wrappers; v1 D-11 was minimalist about this. | |

---

## PS wrapper templates — keep or eliminate?

### Q1: Wrapper architecture for v2?

| Option | Description | Selected |
|--------|-------------|----------|
| Keep wrappers (rewrite for v2, render to %LOCALAPPDATA%) | Drop venv activation; change substitution to WORK_JOURNAL_EXE; keep COPILOT_DIR prepend; keep heartbeat BurntToast block. Preserves wrapper-as-evolution-surface from v1 D-03. | ✓ |
| Eliminate wrappers — inline command in task Action | One fewer file; future tweaks would force re-register. | |
| Keep heartbeat wrapper only, inline daily | Asymmetric — two patterns to maintain. | |

### Q2: How to resolve work-journal.exe absolute path?

| Option | Description | Selected |
|--------|-------------|----------|
| shutil.which("work-journal") — trust PATH | Captures pipx shim or venv copy; re-run after pipx upgrade re-resolves. | ✓ |
| sys.executable -m work_journal (interpreter-anchored) | Bakes Python path; breaks across pipx interpreter swaps; bypasses .exe shim. | |
| Hardcode pipx default shim path with shutil.which fallback | Brittle — PIPX_BIN_DIR is configurable; breaks Mihir's dev flow. | |

### Q3: Wrapper template substitution variables?

| Option | Description | Selected |
|--------|-------------|----------|
| Two substitutions: WORK_JOURNAL_EXE + COPILOT_DIR | Daily wrapper is 3 lines; heartbeat keeps BurntToast block with inline state path. | ✓ |
| Add STATE_PATH substitution for heartbeat | Tighter Python-side rendering at the cost of more template variables. | |
| JSON blob substitution | More complex wrapper, harder to read in taskschd.msc. | |

### Q4: Where to render wrappers?

| Option | Description | Selected |
|--------|-------------|----------|
| %LOCALAPPDATA%/work-journal/scripts/ (Phase 6 D-07) | Sibling of state.json + logs/; sync-conflict-safe; honors Phase 6 plan. | ✓ |
| %APPDATA%/work-journal/scripts/ (next to config.toml) | Rendered scripts are machine-specific (baked absolute paths); should NOT roam. | |
| Inside the wheel install dir | Bypasses platformdirs convention; breaks Phase 6 D-07. | |

---

## Heartbeat schedule — how configurable?

### Q1: Heartbeat trigger — hardcode or expose to config?

| Option | Description | Selected |
|--------|-------------|----------|
| Hardcode Thursday at config.schedule.daily_time | Carries v1 D-09 exactly; no new wizard surface; daily_time reused. | ✓ |
| Add config.schedule.heartbeat_day_of_week + heartbeat_time fields | More schema surface, more wizard prompts most teammates won't touch. | |
| Compute as offset N days from daily_time | Harder to predict; weirder UX in taskschd.msc. | |

**Notes:** Mihir's v1 D-09 reasoning ("Thursday catches midweek before the weekend gap") still applies.

---

## Scope: single responsibility or install.ps1 successor?

### Q1 (first pass): What does install-schedule own?

| Option | Description | Selected |
|--------|-------------|----------|
| Narrow scope — just render + register + assert | One responsibility; doctor / dry-run / BurntToast install live elsewhere. | (initial pick) |
| Broad scope — absorb all 11 v1 install.ps1 steps | One command; harder to debug when middle steps fail. | |
| Narrow default + --with-preflight flag | Hybrid; another flag, two code paths. | |

**Notes:** User initially picked narrow, then reopened the question with: "what are possible things that could fail if we add everything? I'd prefer my teammates onboarding to be as easy as possible... if it's not likely to fail then maybe we shouldn't split? but if it is likely then we can keep it narrow scope. Ideally I don't want them to have to debug either."

### Failure-likelihood table presented:

| Step | Failure mode | Likelihood |
|---|---|---|
| PSGallery trust + NuGet provider | Corp network blocks `oneget.azureedge.net` (v1 RESEARCH Pitfalls 2/3) | High on corp |
| Install-Module BurntToast | Depends on PSGallery + NuGet | High on corp |
| doctor token-cache check | Teammate forgot `az login` | High first run |
| doctor OneDrive resolution | OneDriveCommercial env var missing | Medium |
| doctor Copilot CLI on PATH | Teammate didn't install Copilot CLI | High first time |
| dry-run --date today | Network / token / Copilot subprocess flake | Medium |
| Render wrappers | Local file write | Very low |
| Register-ScheduledTask -Force | Known-good v1 pattern | Very low |

### Q1 (revised): Reconcile narrow scope with the 'easy out-of-the-box' goal?

| Option | Description | Selected |
|--------|-------------|----------|
| Narrow install-schedule + Phase 9 onboard.ps1 orchestrator | Narrow subcommand; Phase 9 ships top-level orchestrator that sequences and names failures. Best of both. | ✓ |
| Broad install-schedule (do everything) | One Python command; corp-environment failures bleed into generic 'install-schedule failed' surface. | |
| Narrow + plain README sequence (no orchestrator) | Less out-of-box-friendly. | |

### Q2: What pre-flight checks does install-schedule perform?

| Option | Description | Selected |
|--------|-------------|----------|
| Just config + binary resolution checks | Config.load(); shutil.which("work-journal"); shutil.which("copilot"). Fail-fast on the inputs install-schedule literally needs. | ✓ |
| Add ADO probe (verify az is logged in) | Network round-trip; az dep; catches 'forgot az login'. | |
| Run full doctor --json gate | Pulls in OneDrive resolution, state.json, last-run age — not needed for task registration. | |

### Q3: Post-install assertion contract?

| Option | Description | Selected |
|--------|-------------|----------|
| Mirror v1 install.ps1 assertion (count==2, UserId, LogonType) | Carries v1 exactly; print 'Tasks registered:' summary with NextRunTime. Matches SC #1. | ✓ |
| Add: assert work-journal.exe path appears in registered task Action | More XML/cmdlet plumbing; v1 didn't do it. | |
| No post-install assertion (trust the cmdlet) | Regressions in cmdlet behavior wouldn't be caught at install time. | |

### Q4: What happens to scripts/install.ps1 and scripts/uninstall.ps1?

| Option | Description | Selected |
|--------|-------------|----------|
| Delete scripts/install.ps1 + scripts/uninstall.ps1 in this phase | Clean cutover via Register-ScheduledTask -Force in-place replacement of v1 tasks. | ✓ |
| Keep v1 scripts, mark deprecated | Dead code drifts; teammate confusion about canonical path. | |
| Defer to Phase 9 | No reason to defer — install-schedule is a clean replacement. | |

---

## Claude's Discretion

Implementation details left to the planner / executor (see CONTEXT.md `<decisions>` Claude's Discretion subsection for the full list):

- install-tasks.ps1 parameter shape (positional vs named — recommend named)
- Exit code taxonomy for install-schedule failures (recommend EXIT_GENERIC_ERROR=1 for now)
- Logging event= namespaces (recommend install_schedule.invoked / preflight_passed / wrappers_rendered / tasks_registered / assertion_passed mirror)
- --force flag on install-schedule (probably unneeded — D-A3 already does -Force unconditionally)
- --dry-run flag on install-schedule (recommended for debugging; not blocking)
- PowerShell version assumption (don't pin; let cmdlets surface their own errors)
- Error-routing of PS subprocess non-zero exits (capture stderr, raise WorkJournalError)
- Wrapper render idempotency (always-rewrite — templates are tiny)
- Module placement: cli/install_schedule.py + cli/uninstall_schedule.py (matches Phase 4/5 one-module-per-CLI convention)

## Deferred Ideas

(See CONTEXT.md `<deferred>` section for full list — abbreviated here.)

- Phase 9 onboard.ps1 orchestrator (the convenience surface; Phase 9 owns it)
- --dry-run flag on install-schedule
- --update-wrappers-only flag
- --delete-rendered-scripts flag on uninstall-schedule (v1 D-11 minimalism is the model)
- Exit code differentiation for install-schedule failures
- Native WinRT toast fallback (inherited from v1)
- Per-task RandomDelay
- Cleanup of v1's rendered .ps1 outputs in repo (low priority — mildly confusing but harmless)
- install-schedule under non-admin standard user accounts (verify on first smoke; v3 if it fails)
