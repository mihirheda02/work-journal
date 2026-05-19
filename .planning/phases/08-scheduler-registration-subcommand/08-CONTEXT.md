# Phase 8: Scheduler Registration Subcommand - Context

**Gathered:** 2026-05-19
**Status:** Ready for planning

<domain>
## Phase Boundary

Replace the v1 `scripts\install.ps1` "register two Scheduled Tasks" responsibility with first-class Python CLI subcommands: `work-journal install-schedule` and `work-journal uninstall-schedule`. The subcommand:

1. Reads `config.toml` via `Config.load()` (Phase 6 pydantic schema; `schedule.daily_time` is the only consumed field — `catchup.window_days` is a runtime concern, not a scheduler concern).
2. Resolves the absolute path of the pipx-installed `work-journal.exe` via `shutil.which("work-journal")`.
3. Resolves the absolute path of `copilot.exe`'s directory via `shutil.which("copilot")` + `Path(...).parent` (Task Scheduler's stripped PATH wouldn't find Copilot CLI without explicit augmentation — v1 Phase 5 D-03).
4. Renders `run-daily.ps1.template` + `run-heartbeat.ps1.template` (Phase 6 D-07; shipped under `src/work_journal/resources/scripts/` via `importlib.resources`) into `%LOCALAPPDATA%/work-journal/scripts/` via atomic temp+replace.
5. Shells out to a packaged `install-tasks.ps1` (also under `src/work_journal/resources/scripts/`) which uses `Register-ScheduledTask -Force` with the validated v1 cmdlet incantation (`StartWhenAvailable`, `WakeToRun`, `Interactive` principal, `ExecutionTimeLimit 30min`).
6. Post-install assertion: exactly 2 tasks under `\WorkJournal\`, both with correct `UserId` (accept DOMAIN\user or SAM name) and `LogonType == Interactive`.

`uninstall-schedule` shells to a packaged `uninstall-tasks.ps1` that per-task `Get-ScheduledTask -ErrorAction SilentlyContinue` → `Unregister-ScheduledTask -Confirm:$false` only when present, removes the `\WorkJournal\` folder if empty, prints `nothing to remove` and exits 0 when both tasks are absent. Rendered wrappers in `%LOCALAPPDATA%` are **not** deleted (mirrors v1 D-11 minimalism — uninstall never threatens the journal).

**Phase 8 stops at:** the two subcommands + the four packaged PowerShell scripts + the rewritten wrapper templates + post-install assertion.

**Phase 8 does NOT include:**
- The Phase 9 onboard.ps1 orchestrator (sequences `pipx install` → `az login` → `winget` Copilot CLI install → `work-journal init` → `work-journal doctor` → `Install-Module BurntToast` → `work-journal install-schedule`, bailing clearly at the first failure with a named remediation). Phase 8 stays narrowly scoped to task registration; Phase 9 owns the one-command teammate experience.
- v1→v2 migration of an existing `\WorkJournal\Daily` + `\WorkJournal\Heartbeat` pair on Mihir's laptop. The cutover IS clean (same task path, same task names, `-Force` replaces in-place), but Phase 9 owns the documentation and the migration log line.
- Doctor pre-check, dry-run smoke test, BurntToast install. These were inside v1 install.ps1; they are NOT inside install-schedule (single responsibility).
- `--dry-run` flag for install-schedule (deferred).
- BurntToast installation as a prerequisite (deferred to Phase 9 onboard.ps1; missing BurntToast at runtime is non-fatal — toast just doesn't fire, Event Log + Teams DM still do).
- The v1 PowerShell installer/uninstaller (`scripts/install.ps1` and `scripts/uninstall.ps1`) — both are **deleted in this phase** (decision D-D4 below).

**Requirements in scope (6):** CWD-04, SCHED-01, SCHED-02, SCHED-03, SCHED-04, SCHED-05.

</domain>

<decisions>
## Implementation Decisions

### Task registration mechanism (Area 1)

- **D-A1:** **PowerShell shell-out via `Register-ScheduledTask` cmdlets** (carry forward v1 Phase 5 pattern). `install-schedule` does `subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", install_tasks_ps1, "-ParamA", ...])`. The cmdlet incantation (`New-ScheduledTaskAction` / `New-ScheduledTaskTrigger` / `New-ScheduledTaskSettingsSet` / `New-ScheduledTaskPrincipal` / `Register-ScheduledTask -Force`) is already validated against real Windows 11 Enterprise by v1's `scripts/install.ps1` lines 158-216. Rejected: `schtasks.exe` (XML quoting nightmare for `WakeToRun` + Interactive principal; weaker idempotency story — must delete+create instead of in-place `-Force`); pywin32/COM (overkill — adds a heavy COM dep for two static tasks).

- **D-A2:** **Single parameterized `install-tasks.ps1` + `uninstall-tasks.ps1`** packaged as `importlib.resources` under `src/work_journal/resources/scripts/`. Both scripts handle Daily and Heartbeat by parameter (e.g., `-TaskName Daily` vs `-TaskName Heartbeat`, `-Trigger Daily` vs `-Trigger Weekly`, `-DayOfWeek Thursday`). Rejected: separate scripts per task (more files; ~70% code overlap); inline `-Command` string (quoting hell, harder to read in `taskschd.msc` Action tab, untestable).

- **D-A3:** **Always `Register-ScheduledTask -Force` on install** (v1 pattern). SCHED-05's "never produces duplicates or leaves orphans" is satisfied by `-Force`'s in-place update semantics. No diff-and-update logic. Rejected: diff-then-update (more code, flaky equality checks); unregister+re-register (brief window where task doesn't exist).

- **D-A4:** **Per-task existence check on uninstall.** PowerShell: `Get-ScheduledTask -TaskPath '\WorkJournal\' -TaskName <name> -ErrorAction SilentlyContinue`; `Unregister-ScheduledTask -Confirm:$false` only when present; remove `\WorkJournal\` folder if `Get-ScheduledTask -TaskPath '\WorkJournal\'` returns empty afterward; print `nothing to remove` and exit 0 when both absent. Satisfies SCHED-04 "safe to run when tasks don't exist."

### PS wrapper templates (Area 2)

- **D-B1:** **Keep `run-daily.ps1.template` + `run-heartbeat.ps1.template`** (already relocated to `src/work_journal/resources/scripts/` per Phase 6 D-07). Rewrite for v2: drop the venv activation (no venv in pipx install), change substitutions per D-B3 below, keep PATH augmentation, keep the heartbeat rc==3 BurntToast block. Rationale: the wrapper-as-evolution-surface argument from v1 Phase 5 D-03 still holds — future tweaks (Start-Transcript, env vars, alternative notify rungs) shouldn't require re-registering the Task Scheduler entries. Rejected: inline command in the task Action (loses evolution surface; any future change forces a re-run of `install-schedule`); asymmetric keep-heartbeat-drop-daily (two patterns to maintain).

- **D-B2:** **`shutil.which("work-journal")` at install-schedule time** resolves the absolute path of the pipx-installed `work-journal.exe`. Bake that absolute path into the rendered wrapper. Raise `WorkJournalError("work-journal binary not on PATH — re-run after `pipx install ./wheel`")` if `shutil.which` returns None. Re-running `install-schedule` after a `pipx upgrade` re-renders the wrapper with the (possibly new) path. Rejected: `sys.executable -m work_journal` (bakes Python path; breaks across pipx interpreter swaps; bypasses the work-journal.exe shim we want teammates to exercise); hardcoded pipx default shim path (brittle — `PIPX_BIN_DIR` is configurable; breaks Mihir's `pip install -e .` dev flow).

- **D-B3:** **Two template substitutions per wrapper:** `{{WORK_JOURNAL_EXE}}` (from D-B2) and `{{COPILOT_DIR}}` (from `Path(shutil.which("copilot")).parent`, mirroring v1 install.ps1 lines 137-139). Daily wrapper becomes: prepend `{{COPILOT_DIR}}` to `$env:PATH`, invoke `{{WORK_JOURNAL_EXE}} run`, exit `$LASTEXITCODE`. Heartbeat wrapper adds the rc==3 BurntToast block (state path stays inline: `Join-Path $env:LOCALAPPDATA 'work-journal\state.json'`). Rejected: `STATE_PATH` substitution (unnecessary indirection — inline `$env:LOCALAPPDATA` works); single `CONFIG_DICT_JSON` blob (overcomplicated, brings JSON parsing into PowerShell).

- **D-B4:** **Render destination: `%LOCALAPPDATA%/work-journal/scripts/`** via `platformdirs.user_data_dir("work-journal", appauthor=False)` + `/scripts/` (Phase 6 D-07 honored; sync-conflict-safe by being in Local AppData; sibling of `state.json` + `logs/`). `install-schedule` does `mkdir -p` of the `scripts/` subdir before writing. Atomic temp+replace render pattern reused from `state/store.py` and `journal/writer.py`. Rejected: `%APPDATA%/work-journal/scripts/` (Roaming; rendered scripts have machine-specific absolute paths baked in and must NOT roam); inside the wheel install dir (bypasses platformdirs convention; breaks Phase 6 D-07).

### Heartbeat schedule (Area 3)

- **D-C1:** **Hardcode Thursday at `config.schedule.daily_time`** (carry forward v1 Phase 5 D-09 exactly). PowerShell: `New-ScheduledTaskTrigger -Weekly -DaysOfWeek Thursday -At <parsed-from-config>`. The `<parsed-from-config>` is the same `HH:MM` string Phase 7 `_SCHEDULE_TIME_RE` already validates as zero-padded 24h. SCHED-05's "fixed offset from the daily time (per config)" means: same clock time as the daily task, fired on Thursday. Rationale: Mihir's v1 D-09 reasoning ("might not be at the laptop Friday evening — Thursday catches a midweek window where the toast actually gets seen") still applies for v2 teammates; adding heartbeat day/time config fields adds wizard surface for a knob most teammates won't touch. Rejected: new `config.schedule.heartbeat_day_of_week` + `heartbeat_time` fields (widens schema; widens Phase 7 wizard; widens reconfigure surface); compute as N-day offset from daily_time (harder to predict; weirder UX in `taskschd.msc`).

### Scope (Area 4)

- **D-D1:** **Narrow `install-schedule` + Phase 9 `onboard.ps1` orchestrator.** `install-schedule` does exactly: pre-flight checks (D-D2) → render wrappers (D-B3/B4) → register two tasks via `install-tasks.ps1` (D-A1/A2/A3) → post-install assertion (D-D3). It does NOT run `doctor`, NOT run `dry-run --date today`, NOT `Install-Module BurntToast`, NOT shell to pipx, NOT call `az login`. Phase 9 owns the one-command teammate experience via a top-level `onboard.ps1` that sequences: `pipx install ./wheel` → `az login` → `winget install GitHub.cli` + Copilot CLI extension → `work-journal init` → `work-journal doctor` → `Install-Module BurntToast -Scope CurrentUser` → `work-journal install-schedule`, bailing at the first failure with a named remediation. Rationale: corp-environment failures (PSGallery blocked by `oneget.azureedge.net` policy, az login expired, Copilot CLI not yet installed, OneDrive not signed in) are HIGH-likelihood and need to be named at the step they fail at. Bundling them into one subcommand reduces "install-schedule failed" to a guessing game; sequencing them into an orchestrator gives every failure its own clear remediation. Rejected: broad install-schedule absorbing all 11 v1 steps (LIKELY-to-fail corp steps would all bleed into a generic install-schedule failure); narrow + plain README sequence with no orchestrator (less out-of-box-friendly than a real `onboard.ps1`).

- **D-D2:** **Minimal pre-flight inside `install-schedule`:** (a) `Config.load()` — raises `ConfigMissing` or `ConfigInvalid` (Phase 6 exception classes) with a remediation message naming `work-journal init`; (b) `shutil.which("work-journal")` — raises `WorkJournalError("work-journal binary not on PATH — re-run after `pipx install ./wheel`")` on None; (c) `shutil.which("copilot")` — raises `WorkJournalError("copilot.exe not on PATH — install GitHub Copilot CLI: `winget install GitHub.cli` + extension")` on None. No ADO probe, no doctor gate, no dry-run. The Phase 9 `onboard.ps1` covers the broader health checks before calling `install-schedule`.

- **D-D3:** **Post-install assertion mirrors v1 install.ps1 lines 220-239 exactly:** assert `Get-ScheduledTask -TaskPath '\WorkJournal\'` returns exactly 2 tasks; per task, assert `Principal.UserId` matches either `$env:USERDOMAIN\$env:USERNAME` or `$env:USERNAME` (v1 documented that the cmdlet sometimes returns short name after SID round-trip — accept both); assert `Principal.LogonType == 'Interactive'`. On mismatch, raise `WorkJournalError` with the actual vs expected values. On success, print to stdout: `Tasks registered:` then for each task `  \WorkJournal\<Name> NextRunTime: <NextRunTime>` (mirrors v1 install.ps1 lines 241-246). Provides SC #1's "verified in the task's Action tab" check at install time, not later.

- **D-D4:** **Delete `scripts/install.ps1` + `scripts/uninstall.ps1` in this phase.** Once `install-schedule` lands, the v1 scripts are dead code. Phase 9 README documents only the new sequence; no two-way doors. Mihir's existing v1 install gets cleanly cut over because the task path (`\WorkJournal\`) and names (`Daily`, `Heartbeat`) are unchanged — `work-journal install-schedule` with `Register-ScheduledTask -Force` replaces them in place; the rendered v1 wrappers at `scripts/run-daily.ps1` + `scripts/run-heartbeat.ps1` become orphan files in the repo until manually cleaned (acceptable; not Phase 8's problem). Rejected: keep v1 PS scripts as fallback (dead code drifts; teammates discovering them get confused); defer the decision to Phase 9 (no reason to — `install-schedule` is a clean replacement).

### Claude's Discretion

Implementation details for the planner / executor:

- **`install-tasks.ps1` parameter shape.** Pick whichever PowerShell idiom yields cleanest cmdlet invocation: positional `param([string]$TaskName, [string]$TriggerType, [string]$Time, [string]$WrapperPath, [string]$WorkingDirectory)` vs named `-TaskName Daily -Trigger 'Daily 17:30' -WrapperPath ...`. Probably named — matches the `New-ScheduledTask*` cmdlet style.
- **Exit code taxonomy for `install-schedule` failures.** Reuse `EXIT_GENERIC_ERROR = 1` for now; only add new codes if a real downstream consumer needs to branch on cause. Pre-flight failures (ConfigMissing, missing `work-journal.exe`, missing `copilot.exe`) all surface as `WorkJournalError` → top-level handler → exit 1.
- **Logging surface.** Add `event="install_schedule.invoked"` / `"install_schedule.preflight_passed"` / `"install_schedule.wrappers_rendered"` / `"install_schedule.tasks_registered"` / `"install_schedule.assertion_passed"` / `"uninstall_schedule.invoked"` / `"uninstall_schedule.tasks_removed"` / `"uninstall_schedule.no_tasks"` namespaces. Same `structlog` JSON sink as the rest of the project (`obs/logging.py`).
- **`--force` flag on install-schedule.** Probably not needed — D-A3 already does `-Force` unconditionally. Only add if a real test ergonomics gap surfaces.
- **`--dry-run` flag on install-schedule** (print what would happen, don't touch Task Scheduler). Useful for debugging on a teammate's machine without actually scheduling. Recommended but not blocking; add only if planner needs it for integration tests.
- **PowerShell version assumption.** v1 worked with both Windows PowerShell 5.1 and PowerShell 7. Don't pin a minimum; let the cmdlets surface their own errors if a teammate has neither (`onboard.ps1` covers PS availability indirectly via the `Install-Module BurntToast` step which requires PS 5.1+).
- **Error-routing of `subprocess.run(["powershell.exe", ...])` non-zero exits.** Capture `stderr`, raise `WorkJournalError` with the captured message. Don't swallow.
- **Idempotency of the wrapper render step.** Probably always-rewrite (no skip-if-unchanged); the templates are tiny and re-rendering is faster than diffing.
- **Whether `install-schedule` and `uninstall-schedule` live as separate `cli/install_schedule.py` + `cli/uninstall_schedule.py` modules or as one `cli/schedule.py` with two subparsers.** Mild preference for two modules to match the existing one-module-per-CLI-subcommand convention from Phases 4/5 (`cli/show.py`, `cli/run.py`, `cli/dry_run.py`). Planner picks.
- **CLI surface in argparse.** Two top-level subcommands `install-schedule` and `uninstall-schedule` (hyphenated to match `dry-run`, mirrored from PowerShell verb-noun style). Both register in `cli/__init__.py:build_parser()` after the existing `init` subparser block.

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Scope & requirements (mandatory)
- `.planning/ROADMAP.md` §Phase 8 — goal, depends-on, requirements list, 5 success criteria
- `.planning/REQUIREMENTS.md` §Scheduler Registration — verbatim text for CWD-04, SCHED-01..05
- `.planning/PROJECT.md` §"Current Milestone: v2.0 Packaged & Portable" — milestone framing; D-D1's "narrow + Phase 9 orchestrator" split is consistent with the "any teammate can install and run" goal
- `CLAUDE.md` §"Technology Stack" — `platformdirs`, `pydantic`, `tzlocal`, `hatchling` versions are locked. No new Python deps in this phase.

### Locked input contract (mandatory)
- `.planning/phases/06-wheel-portable-config-foundation/06-CONTEXT.md` — Phase 6 owns the config schema this subcommand reads. Specifically D-03 (config path), D-05 (per-source enabled), D-07 (PS template relocation to `src/work_journal/resources/scripts/`), D-13 (`schedule.daily_time` field).
- `.planning/phases/07-init-wizard/07-CONTEXT.md` — Phase 7 D-08 + `_SCHEDULE_TIME_RE` already validate `schedule.daily_time` as `HH:MM` zero-padded 24h. The PS trigger `-At` parameter consumes that string directly.
- `src/work_journal/config.py` — pydantic v2 schema; `Config.load()` is the entry point install-schedule calls. Read before referencing config field names.
- `src/work_journal/exceptions.py` — `ConfigMissing`, `ConfigInvalid`, `MissingEnvVar`, `WorkJournalError` base. install-schedule raises `WorkJournalError` subclasses for binary-resolution failures.

### Existing patterns to reuse (mandatory)
- `src/work_journal/state/store.py` — atomic temp+`Path.replace()` pattern for D-B4 wrapper rendering, and `platformdirs.user_data_dir(..., appauthor=False)` convention for resolving `%LOCALAPPDATA%/work-journal/scripts/`.
- `src/work_journal/journal/writer.py` — same atomic-write pattern, second reference point.
- `src/work_journal/cli/init.py` — current `init` subcommand. New `install-schedule` + `uninstall-schedule` subcommands mirror its module-and-subparser shape; `init.py`'s use of `importlib.resources` for the template (Phase 7 D-12, `_TEMPLATE_PACKAGE = "work_journal.resources.config"`) directly mirrors the resource access pattern install-schedule needs for the four packaged PS scripts.
- `src/work_journal/cli/__init__.py` — `build_parser()` argparse dispatch; two new subparsers added after the existing `init` block. Top-level exit-code handling routes `WorkJournalError` subclasses through `_safe_notify` → failure ladder.
- `src/work_journal/cli/bootstrap.py` — current subprocess shell-out pattern (uses `subprocess.run` for `az` shell-out). Mirror for `subprocess.run(["powershell.exe", ...])` invocations.
- `src/work_journal/obs/logging.py` — `get_logger(__name__)` + `event="…"` namespace convention.

### Resources to add (mandatory for D-A2)
- `src/work_journal/resources/scripts/install-tasks.ps1` — NEW; parameterized installer cmdlet sequence (carries forward the cmdlet incantations from `scripts/install.ps1` lines 158-216, parameterized for both Daily and Heartbeat).
- `src/work_journal/resources/scripts/uninstall-tasks.ps1` — NEW; per-task `Get-ScheduledTask -ErrorAction SilentlyContinue` + `Unregister-ScheduledTask -Confirm:$false` + folder cleanup (mirrors `scripts/uninstall.ps1`).

### Resources to rewrite (mandatory for D-B1/D-B3)
- `src/work_journal/resources/scripts/run-daily.ps1.template` — drop venv activation, change `{{REPO_ROOT}}` → `{{WORK_JOURNAL_EXE}}`, keep `{{COPILOT_DIR}}` PATH prepend. Final body ~6 lines.
- `src/work_journal/resources/scripts/run-heartbeat.ps1.template` — same substitution changes, keep the rc==3 BurntToast block. Final body ~25 lines.

### v1 reference (mine, then delete per D-D4)
- `scripts/install.ps1` — v1 installer; cmdlet incantation in lines 158-216 is the verbatim source for D-A1/D-A3; post-install assertion in lines 220-239 is the verbatim source for D-D3. **Delete this file in Phase 8 (D-D4).**
- `scripts/uninstall.ps1` — v1 uninstaller; the `Get-ScheduledTask -ErrorAction SilentlyContinue` + folder-removal pattern is the source for D-A4. **Delete this file in Phase 8 (D-D4).**
- `scripts/run-daily.ps1`, `scripts/run-heartbeat.ps1` — v1's rendered (non-template) wrappers. These are git-tracked artifacts from v1 development; planner decides whether they're worth deleting too (low value either way — rendered files in repo are mildly confusing but harmless). Phase 8's rendered outputs live under `%LOCALAPPDATA%`, never in-repo.

### Historical context (recommended)
- `.planning/milestones/v1.0/phases/05-deployment-polish/05-CONTEXT.md` — Phase 5 D-03 (wrapper rationale), D-04 (\WorkJournal\ folder + Daily/Heartbeat names), D-08 (BurntToast on rc==3), D-09 (Thursday 5:30pm), D-10 (BurntToast install via PSGallery — now Phase 9 onboard.ps1's job), D-11 (uninstall minimalism).
- `.planning/milestones/v1.0/phases/05-deployment-polish/05-RESEARCH.md` §8 — the validated 11-step install sequence, with Pitfalls 2/3 documenting PSGallery/oneget.azureedge.net blocks that informed D-D1's narrow-scope decision.
- `.planning/STATE.md` "Phase 8 research flag" — explicit research question about `schtasks.exe` vs PowerShell + idempotency; resolved by D-A1 + D-A3.

### Downstream-phase intent (read for awareness, do NOT implement)
- ROADMAP Phase 9 (migration + onboarding docs) — owns the top-level `onboard.ps1` orchestrator that sequences pipx + az + Copilot CLI + init + doctor + BurntToast + install-schedule. Phase 9 also owns the v1→v2 migration log line that names the existing `\WorkJournal\` tasks as "replaced in place." Phase 8 ships nothing that pre-empts either.

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- **`shutil.which`** — stdlib; used in Phase 5 `summarize/copilot.py` to find `copilot.exe`. install-schedule uses it identically for both `work-journal` and `copilot`.
- **`platformdirs.user_data_dir("work-journal", appauthor=False)`** — established in `state/store.py:26` and `obs/logging.py:50`. Resolves to `%LOCALAPPDATA%\work-journal\` on Windows; install-schedule appends `/scripts/` for the wrapper render destination.
- **`importlib.resources`** — established pattern from Phase 6 D-07/D-08 + Phase 7 D-12 (`_TEMPLATE_PACKAGE = "work_journal.resources.config"`). install-schedule mirrors: `importlib.resources.files("work_journal.resources.scripts") / "install-tasks.ps1"` etc.
- **Pydantic `Config.load()`** — Phase 6 entry point; raises `ConfigMissing` / `ConfigInvalid`. install-schedule pre-flight calls it before any side-effect.
- **`subprocess.run`** — pattern used in `auth/az_token.py` (shell-out to `az`) and `summarize/copilot.py` (shell-out to `copilot`). install-schedule's `subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(install_tasks_ps1), ...])` follows the same shape (capture stdout/stderr, raise on non-zero, encoding="utf-8" because PS may emit Unicode).
- **Atomic temp+replace** — `state/store.py` and `journal/writer.py` patterns for D-B4 wrapper render.

### Established Patterns
- **One new Python module per CLI command** (Phase 4/5 convention): `cli/install_schedule.py` + `cli/uninstall_schedule.py`. Subparsers + lazy-imported dispatch in `cli/__init__.py`.
- **Sync everywhere; no asyncio** (Phase 2 D-21 / Phase 4 D-01). install-schedule is straight stdlib + one subprocess call.
- **Run_id propagation + structured logging** (Phase 1). install-schedule adds `event="install_schedule.*"` namespace.
- **Failure routing via WorkJournalError** (Phase 1). Pre-flight failures, render failures, PS subprocess non-zero exits, post-install assertion failures all raise WorkJournalError subclasses → top-level handler in `cli/__init__.py:262` → notify ladder.
- **Lazy imports for monkeypatchability** (`config.py:40` lazy-imports `tzlocal`). Lazy-import `subprocess` and `shutil` is unnecessary (stdlib, cheap); but if planner adds platform-specific helpers (e.g., `winreg` for some PATH inspection), lazy-import those.

### Integration Points
- **CLI composition root** (`cli/__init__.py`) — two new subparsers `install-schedule` and `uninstall-schedule` after the existing `init` subparser block. Add to `INTERACTIVE_SUBCOMMANDS` if they need TTY (they shouldn't — they're scriptable).
- **`Config.load()`** in pre-flight (D-D2).
- **`importlib.resources.files("work_journal.resources.scripts")`** for the four PS scripts.
- **Failure-notify ladder** (Phase 1) — install-schedule failures route through `_safe_notify` in `cli/__init__.py`. Teams Notes-to-Self + toast + OneDrive `FAILURE-*.md` + Event Log + log are all still in play.
- **No state.json mutation** by install-schedule or uninstall-schedule — scheduler registration is not journal state.
- **No OneDrive interaction** by install-schedule — the journal file isn't touched.

</code_context>

<specifics>
## Specific Ideas

- **Cmdlet incantation to mine from v1 install.ps1 (D-A1):**
  ```powershell
  $settings = New-ScheduledTaskSettingsSet `
                -StartWhenAvailable `
                -WakeToRun `
                -AllowStartIfOnBatteries `
                -DontStopIfGoingOnBatteries `
                -ExecutionTimeLimit (New-TimeSpan -Minutes 30) `
                -MultipleInstances IgnoreNew `
                -Compatibility Win8
  $principal = New-ScheduledTaskPrincipal `
                 -UserId "$env:USERDOMAIN\$env:USERNAME" `
                 -LogonType Interactive `
                 -RunLevel Limited
  $action = New-ScheduledTaskAction `
              -Execute "powershell.exe" `
              -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$WrapperPath`"" `
              -WorkingDirectory $WorkingDirectory
  Register-ScheduledTask -TaskPath '\WorkJournal\' -TaskName $TaskName `
              -Action $action -Trigger $Trigger -Settings $settings -Principal $principal `
              -Description $Description -Force
  ```
  The Daily trigger: `$trigger = New-ScheduledTaskTrigger -Daily -At $At` where `$At` is the parsed `config.schedule.daily_time`.
  The Heartbeat trigger: `$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Thursday -At $At` with the same `$At`.

- **Wrapper template body example (run-daily.ps1.template after D-B3 rewrite):**
  ```powershell
  $ErrorActionPreference = 'Stop'
  $env:PATH = '{{COPILOT_DIR}};' + $env:PATH
  & '{{WORK_JOURNAL_EXE}}' run
  exit $LASTEXITCODE
  ```
  (Run-heartbeat keeps the existing BurntToast block — see `src/work_journal/resources/scripts/run-heartbeat.ps1.template` for the current structure; only the exe-invocation line and the substitution variables change.)

- **The `WorkingDirectory` passed to `New-ScheduledTaskAction`** in v2 is no longer the repo root (CWD-04 explicitly forbids repo-root dependency). Pick `%LOCALAPPDATA%\work-journal\` (matches state + logs + scripts location). The wrapper itself doesn't depend on cwd; it uses absolute paths.

- **The post-install summary line format** matches v1 install.ps1:246 exactly:
  ```text
  Tasks registered:
    \WorkJournal\Daily      NextRunTime: 5/20/2026 5:30:00 PM
    \WorkJournal\Heartbeat  NextRunTime: 5/21/2026 5:30:00 PM
  ```

- **Test strategy hint:** mock `subprocess.run` for the PS shell-out and assert the argv shape (rendered wrapper path, parameters). Integration test on a real machine via the Pester smoke pattern already established in `scripts/tests/` (Phase 5).

</specifics>

<deferred>
## Deferred Ideas

- **Phase 9 `onboard.ps1` orchestrator** (D-D1) — sequences `pipx install ./wheel` → `az login` → `winget install GitHub.cli` + Copilot CLI extension → `work-journal init` → `work-journal doctor` → `Install-Module BurntToast -Scope CurrentUser -Force -AcceptLicense` → `work-journal install-schedule`. Bails clearly at first failure with named remediation. Phase 8 ships nothing that pre-empts this; Phase 9 owns it end-to-end.

- **`--dry-run` flag on `install-schedule`** — print what would happen without touching Task Scheduler. Useful for debugging on a teammate's machine. Add only if planner / first smoke surfaces a need.

- **`work-journal install-schedule --update-wrappers-only`** — re-render the wrappers without re-registering tasks. Edge case for "user upgraded Copilot CLI and the install dir moved." Defer — `install-schedule` rerun does it for free.

- **`--delete-rendered-scripts` flag on `uninstall-schedule`** — remove the `%LOCALAPPDATA%/work-journal/scripts/` directory too. Defer; v1 D-11 minimalism is the model.

- **Exit code differentiation for install-schedule failures** (`EXIT_CONFIG_MISSING`, `EXIT_PIPX_BIN_MISSING`, `EXIT_PS_REGISTER_FAILED`) — only add if a real downstream consumer needs them. Current `EXIT_GENERIC_ERROR = 1` is fine.

- **Native WinRT toast fallback** (`[Windows.UI.Notifications.ToastNotificationManager]` via reflection) for environments where PSGallery is permanently blocked. Inherited from v1 Phase 5 deferred list; still deferred.

- **Per-task `RandomDelay`** — zero on daily (you want it close to the configured time); a few minutes' jitter on heartbeat would reduce thundering-herd if many teammates installed on the same Thursday. Defer.

- **Cleanup of v1's rendered wrapper outputs in repo** (`scripts/run-daily.ps1`, `scripts/run-heartbeat.ps1`) — D-D4 deletes `install.ps1` + `uninstall.ps1`; the rendered .ps1 outputs are mildly confusing but harmless. Planner picks; small win to delete them too.

- **`work-journal install-schedule` running as a non-admin standard user account** — current cmdlet incantation uses `-RunLevel Limited` which doesn't require admin to register. Verify on first smoke. If it does, defer admin handling to v3 (Mihir + initial teammates are local admins).

</deferred>

---

*Phase: 8-Scheduler Registration Subcommand*
*Context gathered: 2026-05-19*
