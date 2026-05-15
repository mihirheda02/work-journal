# Phase 5: Deployment + Polish - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in CONTEXT.md — this log preserves the alternatives considered.

**Date:** 2026-05-15
**Phase:** 5-Deployment + Polish
**Areas discussed:** Install script UX & verification, `work-journal show` rendering, Heartbeat alarm surface, Uninstall scope

---

## Install Script UX & Verification

### Q1: Pre-registration verification depth

| Option | Description | Selected |
|--------|-------------|----------|
| Register tasks only — trust the user did bootstrap | Smallest install. Setup bugs surface tomorrow at 5:30pm via the notify ladder. | |
| Run `doctor` first; refuse if unhealthy | Catches token/OneDrive/Copilot problems at install time. No `dry-run`. | |
| Doctor + a `dry-run` smoke before registering | Doctor + `work-journal dry-run --date <today>` (no journal write). End-to-end verification at install time, ~30s. | ✓ |

**User's choice:** Doctor + a `dry-run` smoke before registering
**Notes:** Catches the entire dev-vs-scheduled-context gap at install time, when the user is at a real terminal.

---

### Q2: Scheduled task action shape

| Option | Description | Selected |
|--------|-------------|----------|
| Bake the venv `work-journal.exe` absolute path into the task | Brittle if repo moves. Common pattern. | |
| `py -m work_journal run` (no venv path baked) | Tolerates venv recreates but requires deps in py-launcher Python. | |
| PowerShell wrapper script that activates the venv | `scripts\run-daily.ps1` activates venv + augments PATH. Easier evolution. | ✓ (Claude rec) |

**User's choice:** "what do you think is best?" — Claude recommended the PowerShell wrapper.
**Notes:** Three reasons to prefer the wrapper: (1) Task Scheduler ships a stripped PATH that wouldn't see `copilot.exe`; (2) future toast/Start-Transcript changes don't require re-registering tasks; (3) symmetric shape for both daily and heartbeat tasks via shared helper.

---

### Q3: Bootstrap gating in install script

| Option | Description | Selected |
|--------|-------------|----------|
| Bootstrap is a separate manual step before install | Install refuses until token cache exists. Most defensible. | |
| Install script runs bootstrap inline if needed | One command. Install becomes interactive (paste device code). | ✓ |
| Don't gate on bootstrap; print follow-up steps | Smallest install; defers moving parts to user. Risks tomorrow's run failing on AuthExpired. | |

**User's choice:** Install script runs bootstrap inline if needed
**Notes:** Single happy-path command. Install must announce ("Token cache not found — running bootstrap...") before the device-code prompt.

---

### Q4: Task Scheduler organization

| Option | Description | Selected |
|--------|-------------|----------|
| `\WorkJournal\` folder, `Daily` + `Heartbeat` | Easy to find in taskschd.msc, easy to enumerate for uninstall. | ✓ |
| Root, prefixed names: `WorkJournal-Daily` / `-Heartbeat` | Simpler PowerShell, less tidy in tree view. | |

**User's choice:** `\WorkJournal\` folder, `Daily` + `Heartbeat`

---

## `work-journal show` Rendering

### Q1: Output behavior

| Option | Description | Selected |
|--------|-------------|----------|
| Raw markdown to stdout, whole month | Smallest, Unix-y. | |
| Default current month, with `--last N` / `--day` flags | More useful day-to-day; bigger flag surface. | |
| Auto-render via `glow`/`bat` if present | Detect on PATH, fallback to raw. Optional dep documented in install instructions. | ✓ |

**User's choice:** "auto-render and tell user to install glow/bat in install instructions if they would like nice render. otherwise fallback to raw markdown"
**Notes:** README documents `winget install charmbracelet.glow` and `winget install sharkdp.bat` as optional ergonomics.

---

### Q2: Flag surface richness

| Option | Description | Selected |
|--------|-------------|----------|
| CLI-05 minimum: positional `[YYYY-MM]` only | Pipe to your own tools for last-N-days / single-day. | ✓ |
| Add `--day YYYY-MM-DD` + `--last N` for ergonomics | Convenient, but bigger surface. | |

**User's choice:** CLI-05 minimum: positional `[YYYY-MM]` only

---

### Q3: Missing-month behavior

| Option | Description | Selected |
|--------|-------------|----------|
| Silent empty, exit 0 | Composes well in pipelines but can look broken. | |
| Friendly stderr message, exit 0 | Visible interactively, pipelines stay clean. | ✓ |
| Error message, exit 1 | Useful for scripting; less friendly on typo. | |

**User's choice:** Friendly stderr message, exit 0

---

## Heartbeat Alarm Surface

### Q1: Toast surface

| Option | Description | Selected |
|--------|-------------|----------|
| BurntToast notification on stale (recommended by ROADMAP SC #1) | `Install-Module BurntToast` dep. Most visible. | ✓ |
| Native WinRT toast — no extra module | More fragile; PS edition / WinRT loading quirks. | |
| Event Log + Teams-via-notify-ladder only — no toast | Smaller surface, but ROADMAP SC #1 explicitly mentions toast. | |

**User's choice:** BurntToast notification on stale

---

### Q2: Heartbeat day/time

| Option | Description | Selected |
|--------|-------------|----------|
| Sunday 6:00pm | End of week. | |
| Monday 9:00am | Catches a quiet weekend; risk of dismissal during meetings. | |
| Friday 5:30pm (paired with daily) | Mirrors daily cadence. | |

**User's choice:** "can we do thursday at 5:30? I might not be on my computer friday at 5:30" — Thursday 5:30pm
**Notes:** Usability decision — Mihir explicitly noted Friday evening unreliability.

---

### Q3: BurntToast install path

| Option | Description | Selected |
|--------|-------------|----------|
| Install script installs BurntToast (hard dep) | `Install-Module BurntToast -Scope CurrentUser -Force`. Install fails if PSGallery unreachable. | ✓ |
| Try to install; degrade to Event Log if absent | Soft fallback. | |
| Documented prereq — user installs themselves | Smallest install footprint; relies on README. | |

**User's choice:** Install script installs BurntToast (hard dep)

---

## Uninstall Scope

### Q1: Cleanup default

| Option | Description | Selected |
|--------|-------------|----------|
| Bare task removal only | `Unregister-ScheduledTask` × 2. Token cache, state.json, logs, OneDrive folder all preserved. | ✓ |
| Tasks + local state by default; `-KeepState` to preserve | Removes `%LOCALAPPDATA%\work-journal\` content; OneDrive untouched. | |
| Remove tasks; interactive prompt for local state cleanup | User-friendly, not scriptable. | |

**User's choice:** Bare task removal only
**Notes:** Smallest, most predictable. Reinstall + preserved state is the smoothest "moved to a new laptop" path. README documents manual cleanup steps for users wanting a clean wipe.

---

### Q2: BurntToast handling on uninstall

| Option | Description | Selected |
|--------|-------------|----------|
| Leave BurntToast installed (recommended) | General-purpose module; user removes manually if desired. | ✓ |
| Uninstall BurntToast too | Cleaner removal but risks breaking other tooling. | |

**User's choice:** Leave BurntToast installed

---

## Claude's Discretion

Areas where the user explicitly deferred or which were captured in CONTEXT.md as planner/executor implementation choices:

- Wrapper script internal structure (shared `_activate.ps1` helper vs inlined activation in each wrapper).
- `Start-Transcript` enable/disable in wrappers + log location/rotation.
- `Register-ScheduledTask` cmdlet vs Task Scheduler XML import for task registration.
- `ExecutionTimeLimit` value on the tasks (CONTEXT recommends ~30 minutes).
- `RandomDelay` on triggers (zero for daily, small jitter for heartbeat).
- BurntToast notification text/structure (single-line vs multi-line with last-success date + remediation).
- `cmd_show` rendering pipe mechanics (`subprocess.run` with stdin pipe, no temp files, no Start-Process).
- Doctor pre-check threshold mapping — which HEALTH lines block install vs warn.
- README structure, section ordering, and length.
- Install/uninstall idempotency UX (overwrite existing tasks vs abort).
- Bootstrap-needed detection signal (`doctor --json` parse vs file-existence check vs new doctor sub-flag).

The user's only direct delegation moment was on Q2 of Install Script UX ("what do you think is best?"), where Claude recommended the PowerShell wrapper with three concrete reasons.

## Deferred Ideas

Surfaced during discussion, captured for later phases or v2:

- `--day YYYY-MM-DD` and `--last N` flags on `show` (overlap with `dry-run --date`; pipe to `tail`/`findstr` in v1).
- BurntToast action buttons (open OneDrive folder, open logs, run immediately).
- Native WinRT toast fallback for environments where PSGallery becomes unreachable.
- `-DeleteState` / `-DeleteLogs` / `-KeepState` flags on `uninstall.ps1`.
- README screenshots / GIFs of Task Scheduler view, BurntToast notification, `show` output.
- `work-journal logs` CLI for tail-style log inspection.
- `work-journal update` self-update CLI.
- `Start-Transcript` location/rotation as a user-facing flag.
- Pre-flight network reachability check in install script.
- Mobile-friendly `show` output (TTY-vs-pipe behavior).
- Install script telemetry / analytics (explicit no for single-user tool).
