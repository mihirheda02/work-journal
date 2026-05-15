# Phase 5: Deployment + Polish - Context

**Gathered:** 2026-05-15
**Status:** Ready for planning

<domain>
## Phase Boundary

Make the daily run actually run on Mihir's laptop unattended. Phase 5 ships:

1. **`scripts\install.ps1`** — PowerShell installer that (a) runs `work-journal doctor` as a pre-check, (b) invokes `work-journal bootstrap` interactively if no token cache exists, (c) runs a `work-journal dry-run --date <today>` smoke test, (d) installs `BurntToast` (PSGallery, CurrentUser scope), then (e) registers two Windows Scheduled Tasks under a `\WorkJournal\` Task Scheduler folder.
2. **Two scheduled tasks** — `\WorkJournal\Daily` (5:30pm daily, invokes `scripts\run-daily.ps1` which calls `work-journal run`) and `\WorkJournal\Heartbeat` (Thursday 5:30pm, invokes `scripts\run-heartbeat.ps1` which calls `work-journal heartbeat` and pops a BurntToast on stale exit). Both tasks have `StartWhenAvailable=true`, `WakeToRun=true`, explicit `Start In = <repo>`, run as the user (not SYSTEM).
3. **`scripts\run-daily.ps1` + `scripts\run-heartbeat.ps1`** — PowerShell wrappers that activate the venv, prepend `copilot.exe`'s directory to `$env:PATH` (so the scheduled-task process can find Copilot CLI even with Task Scheduler's stripped PATH), then invoke the appropriate `work-journal` subcommand. Wrappers exist precisely so PATH/venv resolution and future toast surface evolution don't require re-registering tasks.
4. **`scripts\uninstall.ps1`** — bare task removal (`Unregister-ScheduledTask -TaskPath '\WorkJournal\' -Confirm:$false` × 2, then remove the empty `\WorkJournal\` folder). Does NOT touch state.json, token cache, logs, OneDrive folder, or BurntToast.
5. **`work-journal show [YYYY-MM]`** — new CLI subcommand. Reads the monthly journal file from `<OneDrive>/work-journal/YYYY/MM.md`. Auto-detects `glow` then `bat` on PATH; if found, pipes through it for nice rendering. Otherwise raw markdown to stdout. Defaults to current month when positional argument omitted.
6. **`README.md`** — currently 1 line. Phase 5 writes it from scratch covering: prerequisites (Python 3.12+, GitHub Copilot CLI, az CLI, OneDrive sync), bootstrap walkthrough, install via `scripts\install.ps1`, manual `work-journal dry-run`/`show` usage, optional `glow`/`bat` install for nicer `show` output, troubleshooting (auth expired, OneDrive path missing, copilot missing, BurntToast install failed), and uninstall steps including manual cleanup of state.json/logs/OneDrive folder/BurntToast.

**Requirements in scope (4):** DEPLOY-02 (install script + 2 tasks), DEPLOY-03 (StartWhenAvailable/WakeToRun/Start In/user context), DEPLOY-04 (README bootstrap + uninstall docs), CLI-05 (`work-journal show`).

**Out of this phase:**
- Anything M365 (deferred to v2; see Phase 2 CONTEXT pivot 2026-05-08).
- `--day YYYY-MM-DD` / `--last N` flags on `show` (deferred — pipe to `tail` / `findstr`).
- Self-update / `work-journal update` CLI.
- Logging dashboard / `work-journal logs` CLI.
- Optional cleanup flags on uninstall (`-DeleteState`, `-DeleteLogs`); deferred — README documents manual cleanup.
- Native WinRT toast fallback for environments where PSGallery/BurntToast is blocked.
- BurntToast action buttons (open OneDrive folder, open logs).

</domain>

<decisions>
## Implementation Decisions

### Install Script UX & Verification

- **D-01:** **Install script runs `work-journal doctor` first; if any HEALTH line is red, refuses to register.** Then runs a `work-journal dry-run --date <today>` smoke test (no journal write — calibration only) before task registration. Both must succeed. Rationale: catches token expiry, OneDrive path resolution, Copilot CLI subprocess failures, and prompt-validator regressions end-to-end at install time, when the user is at a real terminal and can react. Adds ~30s to install. The `dry-run` is cheap insurance against tomorrow's 5:30pm run silently invoking the notify ladder for a setup bug.

- **D-02:** **Install script invokes `work-journal bootstrap` interactively if `doctor` reports no token cache.** Device-code flow runs inline; user pastes the code in their browser; install proceeds after a re-run of `doctor`. One command for the happy path. The script must announce clearly ("Token cache not found — running bootstrap...") so the interactive device-code prompt isn't a surprise. If bootstrap is cancelled or fails, install aborts non-zero with remediation text.

- **D-03:** **Scheduled task action = PowerShell wrapper script, not direct python invocation.** Wrappers live at `scripts\run-daily.ps1` and `scripts\run-heartbeat.ps1`. Each wrapper: (a) activates the venv from a path baked-in at install time (`<repo>\.venv\Scripts\Activate.ps1`), (b) prepends the directory containing `copilot.exe` (resolved via `Get-Command copilot` at install time and persisted into the wrapper) to `$env:PATH`, (c) invokes `work-journal run` (or `work-journal heartbeat`). Three reasons over `py -m work_journal` or baking the venv shim path: (1) Task Scheduler ships a stripped PATH that doesn't include the user's npm-global bin or winget shims — `copilot.exe` would be invisible to the scheduled-task process without explicit PATH augmentation; (2) future evolution (toast notifications, `Start-Transcript` for diagnostics, env-var setup) changes the wrapper, not the registered task — no re-install needed; (3) symmetric shape for both daily and heartbeat tasks (shared `_activate.ps1` helper at planner discretion).

- **D-04:** **Tasks live in a `\WorkJournal\` Task Scheduler folder. Names: `Daily` and `Heartbeat`.** Easy to find in `taskschd.msc`, easy to enumerate for uninstall (`Get-ScheduledTask -TaskPath '\WorkJournal\'`), keeps the root clean. Install creates the folder if it doesn't exist; uninstall removes the folder if empty after task removal.

### `work-journal show` Rendering

- **D-05:** **Auto-detect `glow` then `bat` on PATH; pipe through the first found, else raw markdown to stdout.** Implementation: `shutil.which("glow")` → `shutil.which("bat")` → fallback. If a renderer is detected, stream the markdown to its stdin and let it write to the inherited stdout (no temp file, no `Start-Process` — same console). README documents `winget install charmbracelet.glow` and `winget install sharkdp.bat` as optional ergonomics with one-line install commands. Default behavior with neither installed is fully functional (raw markdown is what you'd get with `Get-Content` anyway).

- **D-06:** **CLI flag surface = positional `[YYYY-MM]` only, exactly per CLI-05.** `work-journal show` (current local-tz month) and `work-journal show 2026-05` (specific month). No `--day`, no `--last N`. Pipe to `tail` / `findstr` / `Select-String` for narrowing. Smaller surface to test and document. `--day` overlaps with `dry-run --date`; `--last` adds parsing complexity for marginal value.

- **D-07:** **Missing month → friendly stderr message, exit 0.** When the requested month's `<OneDrive>/work-journal/YYYY/MM.md` doesn't exist, print `No journal for YYYY-MM at <full path>` to stderr (so pipelines stay clean — stdout empty, stderr visible interactively) and exit 0. Treats "no entries yet" the same as "empty file" semantically. A typo is a low-stakes mistake that shouldn't surface as a script failure.

### Heartbeat Alarm Surface

- **D-08:** **Stale heartbeat surfaces as a Windows toast via BurntToast.** `scripts\run-heartbeat.ps1` calls `work-journal heartbeat`; on `EXIT_HEARTBEAT_STALE` (code 3, defined in `cli/__init__.py`), the wrapper invokes `New-BurntToastNotification -Text "Work Journal stale — last successful run YYYY-MM-DD", "Run \`work-journal run\` or check \`work-journal doctor\`."`. The existing Event Log write + non-zero exit + Teams Notes-to-Self via `_safe_notify` (Phase 1) all stay — toast is additive, ROADMAP SC #1 explicitly mentions it, and a toast on the active session is the most likely-to-be-seen surface for a personal laptop alarm.

- **D-09:** **Weekly heartbeat task fires Thursday 5:30pm.** Same `StartWhenAvailable=true` / `WakeToRun=true` semantics as the daily task; if the laptop is off Thursday, fires at next wake within the trigger window. Friday 5:30pm was the natural pairing with the daily run but rejected — Mihir explicitly noted he might not be at the computer Friday evening. Thursday catches a quiet midweek before the weekend gap.

- **D-10:** **Install script installs BurntToast as a hard dependency** via `Install-Module BurntToast -Scope CurrentUser -Force`. CurrentUser scope places it in `%USERPROFILE%\Documents\PowerShell\Modules` (or the WindowsPowerShell variant), which is on the default `$env:PSModulePath` for both the install context and the scheduled-task process. No admin required. Install fails non-zero if PSGallery is unreachable or the module install errors — the heartbeat alarm is a Phase-5 ROADMAP success criterion, not optional. README documents BurntToast as an installed dependency and notes that `Uninstall-Module BurntToast` after `uninstall.ps1` is manual user cleanup.

### Uninstall Scope

- **D-11:** **`uninstall.ps1` is bare task removal.** `Unregister-ScheduledTask -TaskPath '\WorkJournal\' -Name Daily -Confirm:$false`, same for `Heartbeat`, then remove the empty `\WorkJournal\` folder if `Get-ScheduledTask -TaskPath '\WorkJournal\'` returns empty. Does NOT touch: state.json (`%LOCALAPPDATA%\work-journal\state.json`), token cache (`%LOCALAPPDATA%\work-journal\token_cache.bin` or wherever Phase 1 placed it), logs (`%LOCALAPPDATA%\work-journal\logs\`), the OneDrive journal folder (`<OneDrive>/work-journal/`), or BurntToast. README documents the manual `Remove-Item` for each leftover that the user might want gone (with the OneDrive folder explicitly flagged as "your journal — back up before deleting"). Smallest, most predictable surface; reinstall is symmetric (`install.ps1` again) and preserves journal continuity.

- **D-12:** **BurntToast is left installed on uninstall.** It's a general-purpose PowerShell module that other tooling on the laptop may use; uninstalling it is a user choice, not the work-journal uninstaller's call. README documents `Uninstall-Module BurntToast -AllVersions` as a manual cleanup step.

### Claude's Discretion

The following are implementation details; planner / executor decides:

- **Wrapper internal structure** — shared `scripts\_activate.ps1` helper that both wrappers dot-source vs. inlined activation+PATH munging in each wrapper. Lean toward shared helper for DRY; planner picks based on how much logic ends up shared.
- **`Start-Transcript` in wrappers** — whether to log the wrapper's own stdout/stderr to a rotating file under `%LOCALAPPDATA%\work-journal\logs\scheduler\` for post-mortem when a scheduled run misbehaves at the wrapper layer (before Python even starts). Probably yes for `run-daily.ps1`, with a 14-day retention mirroring Phase 1's `TimedRotatingFileHandler`. Planner picks the location and rotation.
- **Task registration mechanism** — `Register-ScheduledTask` cmdlet with cmdlet-built `$action`/`$trigger`/`$settings`/`$principal` (cleaner, easier to read) vs. exporting a Task Scheduler XML file and importing it (more control over esoteric settings). Cmdlet path is the default; XML only if a specific knob isn't exposed.
- **`ExecutionTimeLimit` on tasks** — bound at e.g. 30 minutes so a hung Copilot subprocess (the Phase 3 lesson about `-p -` not reading stdin in 1.0.39 is a class of bug that could recur with a future CLI version) doesn't pin the task indefinitely. Planner picks the value; 30min is a reasonable default given a real catch-up of 7 days × ~1min per Copilot call ≈ 7min worst case, with comfortable headroom.
- **`RandomDelay` on triggers** — likely zero for the daily task (you want it close to 5:30pm), maybe a few minutes' jitter on heartbeat (less time-critical). Planner picks.
- **BurntToast notification text/buttons** — single-line "Work Journal stale" vs. multi-line with last-success date + remediation hint. Action buttons (e.g., open OneDrive folder, open logs folder) are deferred per the Out-of-Scope list. Planner shapes the toast text to match the run_id propagation idiom from Phase 1.
- **`cmd_show` module placement** — new `src/work_journal/cli/show.py` (mirrors Phase 4 pattern of one new module per CLI command). Composition root in `cli/__init__.py` adds the `show` subparser and lazy-imports `cmd_show`. Reuse `journal/onedrive.py` to resolve OneDrive root and `journal/writer.py` (or a new helper) to compute the monthly file path so `show` and `append_day` agree on path conventions.
- **Doctor pre-check thresholds** — which HEALTH lines are install-blocking. At minimum: token cache invalid → block (D-02 routes through bootstrap); OneDrive path unresolved → block (no journal target); Copilot CLI not on PATH → block (summarizer would fail). State age, last-run-age, and tzlocal resolution → warn but don't block (these aren't install-time problems). Planner picks the exact mapping; `doctor --json` already returns structured output.
- **Show command rendering pipe** — when `glow`/`bat` is detected, use `subprocess.run([renderer, "-"], input=markdown_text, text=True, encoding="utf-8")` (renderer reads stdin, writes to inherited stdout). Avoid `Start-Process` (new window) and avoid temp files (sync hazards on OneDrive paths). Planner verifies behavior on a Windows console with non-ASCII month entries.
- **README structure** — sections (Prereqs / Bootstrap / Install / Daily Use / Troubleshooting / Uninstall) and length. No screenshots in v1 — pure markdown so it renders consistently in OneDrive previews and on GitHub. Planner shapes the prose; voice should match PROJECT.md (terse, no marketing).
- **Install/uninstall idempotency** — install detects existing tasks under `\WorkJournal\` and offers to overwrite (`-Force`) or aborts; uninstall is no-op-on-already-gone. Planner picks the exact UX.
- **Bootstrap detection signal** — D-02 says install runs bootstrap if no token cache. Planner picks the canonical detection: `doctor --json` field, direct file existence check on the cache path, or a dedicated `work-journal doctor --check token` flag. Probably parse `doctor --json` since it's the existing structured surface.

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Project-level (read first)
- `.planning/PROJECT.md` — Core Value (anti-inflation), constraints (Windows Task Scheduler, OneDrive storage, Python 3.x), explicit out-of-scope (no GH Actions runner, no PATs, no MCP runtime deps).
- `.planning/REQUIREMENTS.md` — 4 Phase 5 requirements: DEPLOY-02, DEPLOY-03, DEPLOY-04, CLI-05. Read DEPLOY-01 (Phase 1 — pyproject scaffold) too — it constrains how the install script discovers the project root and venv.
- `.planning/ROADMAP.md` §"Phase 5: Deployment + Polish" — goal statement and 4 success criteria.
- `.planning/STATE.md` — current project state.

### Phase 1 carry-forward (auth, doctor, heartbeat, exit codes, notify ladder)
- `src/work_journal/cli/__init__.py` — argparse dispatch + exit codes (`EXIT_OK=0`, `EXIT_GENERIC_ERROR=1`, `EXIT_AUTH_EXPIRED=2`, `EXIT_HEARTBEAT_STALE=3`). Phase 5 adds the `show` subparser here. Heartbeat wrapper (D-08) keys off code 3 specifically.
- `src/work_journal/cli/bootstrap.py` — interactive device-code flow. Install script invokes `work-journal bootstrap` (D-02) when token cache is absent.
- `src/work_journal/cli/doctor.py` — health checks (token cache, OneDrive path, Copilot CLI, state, last-run age). Install script invokes `work-journal doctor` (D-01) before task registration. Planner reads `doctor --json` schema to decide install-block thresholds.
- `src/work_journal/cli/heartbeat.py` — staleness check; exits `EXIT_HEARTBEAT_STALE` (3) when `last_successful_run > 7 days`. Heartbeat wrapper (D-08) reads this exit code.
- `src/work_journal/notify/ladder.py` — 5-rung notify ladder. `_safe_notify` in `cli/__init__.py` calls it on unhandled errors; install/uninstall scripts do NOT need to invoke this directly.

### Phase 1 carry-forward (journal writer, OneDrive)
- `src/work_journal/journal/onedrive.py` — `%OneDriveCommercial%` resolution. `cmd_show` reuses this to find the OneDrive root.
- `src/work_journal/journal/writer.py` — `append_day(month_md, day, body_md)`. The monthly file path convention (`<OneDrive>/work-journal/YYYY/MM.md`) lives here. `cmd_show` derives the same path; planner extracts a shared helper if it isn't already factored.

### Phase 3 carry-forward (Copilot CLI subprocess)
- `src/work_journal/summarize/copilot.py` — `run_copilot(prompt_text)`. Documents the Copilot CLI 1.0.39 invocation contract (`-p @<temp_file> --allow-all-tools`, NOT `-p -`). Wrapper PATH augmentation (D-03) exists specifically so `copilot.exe` is findable from Task Scheduler context.
- `src/work_journal/cli/dry_run.py` — Phase 5 install script invokes `work-journal dry-run --date <today>` for the smoke test (D-01). Read this to understand exit semantics + side effects (no journal write).

### Phase 4 carry-forward (orchestrator + tzlocal)
- `.planning/phases/04-orchestration-catch-up/04-CONTEXT.md` — sets the architecture pattern (one new module + thin cli command, sync everywhere, port + adapter at orchestration boundary). Phase 5 follows the same shape for `cli/show.py`.
- `src/work_journal/cli/run.py` — Phase 4's `cmd_run`. The daily wrapper (D-03) invokes `work-journal run`, which dispatches here.
- `src/work_journal/config.py` — `Config.local_tz` (Phase 4 D-05, via `tzlocal`). `cmd_show` uses `cfg.local_tz` to compute "current month" when the positional argument is absent.

### Phase 1 docs (logging, observability)
- `src/work_journal/obs/logging.py` — `get_logger(__name__)`. `cmd_show` adds `event="show.invoked"`, `event="show.month_missing"`, etc. Wrappers can also use this if planner decides Python-side logging is sufficient instead of `Start-Transcript`.

### Research outputs
- `.planning/research/STACK.md` — runtime deps. Phase 5 wrap-up adds `BurntToast` (PowerShell module, not a Python dep, but document it).
- `.planning/research/PITFALLS.md` — Pitfall about Task Scheduler stripped PATH (if recorded) is the canonical reason for D-03's wrapper choice. If not yet recorded, planner adds it during phase wrap-up.

### External docs (read before writing scheduled-task XML)
- Microsoft Learn — `Register-ScheduledTask`, `New-ScheduledTaskTrigger`, `New-ScheduledTaskSettingsSet`, `New-ScheduledTaskPrincipal`. The combination of `-StartWhenAvailable`, `-WakeToRun` (settings), `-RunLevel Limited` + `-LogonType Interactive` (principal) is the DEPLOY-03 contract; planner verifies the exact cmdlet flags.
- BurntToast README on PSGallery — `New-BurntToastNotification` parameter shapes; documents that toasts require an active user session (which the scheduled task provides via `-LogonType Interactive`).
- GitHub Copilot CLI docs (`https://docs.github.com/en/copilot/how-tos/copilot-cli/automate-copilot-cli/automate-with-actions`) — confirms the `--no-ask-user`/`--allow-all-tools` headless contract that the wrapper inherits.

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- **`cli/__init__.py`** — argparse + composition root. Phase 5 adds `sub.add_parser("show", ...)` with one positional argument and dispatches to `cli/show.py:cmd_show`. Mirrors the Phase 4 `run` registration.
- **`cli/doctor.py`** — full health report exists. Install script (D-01) calls `work-journal doctor --json` and parses the result. No new doctor logic needed.
- **`cli/bootstrap.py`** — interactive device-code flow exists. Install script (D-02) invokes `work-journal bootstrap` directly when token cache is absent.
- **`cli/heartbeat.py`** — exit-code 3 on stale exists. Wrapper (D-08) reads the exit code; no Python-side change needed for the toast.
- **`cli/run.py`** — Phase 4's `cmd_run`. Daily wrapper (D-03) invokes `work-journal run`; no flags (D-08 from Phase 4).
- **`cli/dry_run.py`** — `--date` flag exists. Install script smoke test (D-01) invokes `work-journal dry-run --date <today>` and asserts exit 0.
- **`journal/onedrive.py`** — `%OneDriveCommercial%` resolution. `cmd_show` reuses to find the OneDrive root.
- **`journal/writer.py`** — monthly file path convention. `cmd_show` derives the same path; planner factors a helper if not already shared.
- **`config.py`** — `Config.local_tz`. `cmd_show` uses to compute "current month" default.
- **`obs/logging.py`** — `get_logger(__name__)`. `cmd_show` adds `event="show.*"` namespace.

### Established Patterns
- **One new Python module per CLI command** (Phase 4 D-?-style): `cli/show.py:cmd_show`. Subparser registered + lazy-imported in `cli/__init__.py`. Same as `run`, `dry-run`, `fetch`, `doctor`, `heartbeat`, `bootstrap`.
- **Sync everywhere; no asyncio** (Phase 2 D-21 / Phase 4 D-01). `cmd_show` is straight stdlib I/O.
- **Atomic + idempotent persisted artifacts** (Phase 1 throughout). `cmd_show` is read-only — no atomic-write concerns. The install/uninstall scripts manipulate Task Scheduler (system state, not file state); cmdlet semantics are atomic at the per-task level.
- **Run_id propagation** (Phase 1). `cmd_show` participates: `cli/__init__.py` already binds run_id; `cmd_show` logs `event="show.invoked", run_id=...`.
- **Structured logging with `event=` namespaces** (Phase 1+). `cmd_show` adds `show.invoked`, `show.month_missing`, `show.renderer_detected`, `show.fallback_raw`.
- **Failure isolation at the source level; abort at the orchestration layer** (Phase 4 D-02/D-03). `cmd_show` is read-only — no failure isolation needed; FileNotFoundError on the monthly path → friendly stderr per D-07. UnicodeDecodeError on a corrupted journal file → propagates to the top-level handler in `cli/__init__.py` (already routed).

### Integration Points
- **Input:** `args.month` from argparse (positional `[YYYY-MM]`, default None). `Config.from_env()` for `local_tz` and OneDrive resolution.
- **Output:** markdown to stdout (raw or via `glow`/`bat` subprocess pipe), friendly stderr message + exit 0 when month missing, structured log lines per event.
- **CLI surface:** new `show` subcommand in `cli/__init__.py` argparse dispatcher.
- **External processes:** install script invokes `work-journal doctor`, `work-journal bootstrap`, `work-journal dry-run --date <today>`. Uninstall script only touches Task Scheduler. Wrappers (`run-daily.ps1`, `run-heartbeat.ps1`) invoke `work-journal run` and `work-journal heartbeat` respectively.
- **Task Scheduler surface:** two tasks under `\WorkJournal\`. Install creates them; uninstall removes them. Daily trigger 5:30pm; weekly trigger Thursday 5:30pm. Both with `StartWhenAvailable=true`, `WakeToRun=true`, explicit `Start In = <repo>`, principal = current user with `LogonType=Interactive`.

</code_context>

<specifics>
## Specific Ideas

- **Wrapper as the evolution surface, not the task XML.** D-03's wrapper choice exists specifically so future changes (toast text, env vars, `Start-Transcript` location, additional pre-flight checks like network reachability) don't require unregistering and re-registering the scheduled tasks. Once the tasks point at the wrappers, the wrappers can be edited freely.
- **Thursday 5:30pm for heartbeat is a usability decision, not a technical one.** Mihir might not be at the laptop Friday evening; Thursday 5:30pm catches a midweek window where the toast actually gets seen. This is the kind of "talk to your user" detail that locks in a small but real UX win.
- **`show` is deliberately Unix-y.** Positional arg only, raw markdown by default, friendly stderr on missing — composes with `tail`, `Select-String`, `Out-File`, etc. The `glow`/`bat` auto-detect is the only ergonomic gesture; everything else is honest plumbing.
- **Install script verifies end-to-end before registering.** D-01's combination of `doctor` (cheap, fast, no Copilot subprocess) followed by `dry-run` (slow, real Copilot, real validators) catches the entire matrix of "things that work in dev but fail in scheduled context" at a moment when the user is at a real terminal and can fix them. Failing tomorrow at 5:30pm via the notify ladder is a strictly worse experience.
- **BurntToast is a hard dep.** Heartbeat alarm is in ROADMAP SC #1. Soft-failing on a missing toast module reduces the alarm to Event Log + Teams DM, both of which are easier to miss on a personal laptop. If PSGallery is genuinely blocked by corporate policy at install time, the install fails loudly — that's the right outcome (Phase 1 verified PSGallery works for Mihir's tenant; this would be a regression worth surfacing).
- **Uninstall does the minimum.** The journal IS the value of this whole system; uninstall must never threaten it. Even local state cleanup is opt-out / manual, because reinstall + preserved state is the smoothest "moved to a new laptop" path. README documents the manual cleanup steps for users who want a clean wipe.

</specifics>

<deferred>
## Deferred Ideas

- **`--day YYYY-MM-DD` flag on `show`.** Overlaps with `dry-run --date`; pipe to `findstr "## 2026-05-14"` instead. Revisit if real use shows daily lookups are the dominant access pattern.
- **`--last N` flag on `show`.** Same — pipe to `tail` / `Select-Object -Last N`.
- **BurntToast action buttons** (open OneDrive folder, open logs folder, run `work-journal run` immediately). Single-line toast covers v1; buttons add interaction-handling complexity and aren't in any ROADMAP SC.
- **Native WinRT toast fallback** (`[Windows.UI.Notifications.ToastNotificationManager]` via reflection) for environments where PSGallery becomes unreachable. D-10 chose hard-fail on BurntToast install; if that becomes a real friction point, this is the escape.
- **`-DeleteState` / `-DeleteLogs` flags on `uninstall.ps1`.** D-11 chose bare task removal + manual cleanup steps in README. If real use shows users want a one-command full wipe, add the flags then.
- **`-KeepState` flag on `uninstall.ps1`.** Inverse of the above; same reasoning. Default behavior already preserves state.
- **README screenshots / GIFs** of Task Scheduler view, BurntToast notification, `show` output. Pure markdown is the v1 choice for OneDrive-preview compatibility; revisit if the README needs to attract contributors (it doesn't — single-user tool).
- **`work-journal logs` CLI** to print the last N lines of the structured log file. Useful for "what happened yesterday at 17:31" — but `Get-Content .\logs\work-journal.json | Select-Object -Last 50` works fine in v1.
- **`work-journal update` self-update CLI.** Out of scope for v1; user runs `git pull && pip install -e .` or a manual reinstall.
- **`Start-Transcript` location and rotation policy** as a user-facing flag. Planner picks a sensible default (probably `%LOCALAPPDATA%\work-journal\logs\scheduler\YYYY-MM-DD.log`); user can ignore unless something goes wrong.
- **Pre-flight network reachability check** in install script (can we reach `dev.azure.com` and `graph.microsoft.com`?). `doctor` doesn't currently do this; if scheduled-run failures correlate with network state more than auth state, add it. Today: `doctor` covers the "stuff most likely to break" matrix.
- **Mobile-friendly `show` output** (different formatting when stdout is not a TTY, say JSON for piping into another tool). Not requested; phone access is "open OneDrive app and read the .md file."
- **Install script telemetry / analytics.** Single-user tool — explicit no.

</deferred>

---

*Phase: 5-Deployment + Polish*
*Context gathered: 2026-05-15*
