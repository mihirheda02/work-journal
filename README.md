# Work Journal

An automated daily AI workflow that runs on a Windows laptop at ~5:30pm, gathers everything produced or contributed to that day across Azure DevOps and local AI coding sessions (Claude Code, Copilot CLI), and appends a concise entry to a markdown file in OneDrive for Business. The journal is for the operator — a real, low-fluff record of "what did I actually do" that survives memory loss and accumulates month over month.

Each daily entry must reflect real outcomes and substantive contributions — never activity-as-output theater. If a day was light, the entry is light (or empty); the journal's credibility depends on never inflating.

Single-user tool. The README is for present-Mihir and future-Mihir, not for OSS attraction.

## Prerequisites

- **Python 3.12+** on PATH (`python --version`).
- **Azure CLI** installed and signed in. `az login` must have succeeded; `az account show` must return your tenant. Auth (Graph identity calls + ADO) borrows tokens from `az` — if `az` is not logged in, install aborts.
- **GitHub Copilot CLI** installed and on your interactive PATH **before** running `install.ps1`. `copilot --version` must succeed in the same shell you launch the installer from. The installer resolves `(Get-Command copilot).Source` and bakes the directory into the scheduled-task wrappers, so Copilot CLI must be discoverable at install time.
- **OneDrive for Business** signed in with initial sync complete. `echo $env:OneDriveCommercial` must print a path (or `echo %OneDriveCommercial%` from cmd.exe). The journal lives at `<OneDrive>\work-journal\YYYY\MM.md`.
- **PowerShell 5.1+** (built-in on Windows 10/11). The scheduled tasks invoke `powershell.exe`, not `pwsh.exe`.

## First-time setup

```powershell
git clone <repo-url> work-journal
cd work-journal
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e .
.\scripts\install.ps1
```

The install script runs `work-journal doctor` (token cache, OneDrive path, Copilot CLI, state, tz checks), runs `work-journal bootstrap` if `state.json` is missing the Notes-to-Self chatId (note: if `az` itself isn't logged in, run `az login` first per the install script's remediation), runs a `work-journal dry-run --date <today>` smoke test, installs the **BurntToast** PowerShell module from PSGallery, then registers two scheduled tasks under `\WorkJournal\` in Task Scheduler — `Daily` (5:30pm every day) and `Heartbeat` (Thursday 5:30pm). Re-running `install.ps1` is idempotent (`-Force` overwrites existing tasks).

## Daily use

The daily task fires automatically at 5:30pm local time. Entries land in `<OneDrive>\work-journal\YYYY\MM.md` (one file per month, append-only). Catch-up logic backfills missed days up to a 7-day cap.

When the daily task fires it briefly opens a PowerShell window on screen before closing. This is by-design: the scheduled task uses `LogonType=Interactive` so no password is stored anywhere. The trade-off is a brief on-screen flash. Not a bug.

The task does not fire while you're signed out. `StartWhenAvailable=true` + `WakeToRun=true` catch the missed trigger on next sign-in / wake.

### Manual commands

- `work-journal show` — print the current month's journal to stdout.
- `work-journal show 2026-04` — print a specific month.
- `work-journal doctor` — health check (token cache, OneDrive, Copilot CLI, state, tz).
- `work-journal dry-run --date YYYY-MM-DD` — preview a day's entry without writing to the journal.
- `work-journal heartbeat` — exits 3 if `last_successful_run_utc` is more than 7 days old.
- `work-journal run` — the daily entrypoint (what the scheduled task invokes).

### Inspecting state and logs

- State: `%LOCALAPPDATA%\work-journal\state.json` (flat path; an older doubled `\work-journal\work-journal\` layout is auto-migrated on load).
- Logs: `%LOCALAPPDATA%\work-journal\logs\` (14-day rotation, JSON-line + key=value console).
- Token cache: managed by `az` under `%USERPROFILE%\.azure\`.
- Journal: `<OneDrive>\work-journal\YYYY\MM.md`.

## Optional ergonomics

`work-journal show` auto-detects `glow` then `bat` on PATH and pipes through the first found. Without either, raw markdown goes to stdout.

```powershell
winget install charmbracelet.glow
winget install sharkdp.bat
```

Either is a one-time install. Neither is required.

## Troubleshooting

- **Auth expired** (`AADSTS...`, "az login required"): run `az login`. The work-journal token borrow will pick up the refreshed `az` cache on the next call.
- **OneDrive path missing** (doctor reports `onedrive: fail`): ensure OneDrive for Business is signed in and the initial sync has completed. Verify `$env:OneDriveCommercial` is populated in PowerShell. Sign out + sign back in to OneDrive if the env var is empty despite the client running.
- **Copilot CLI not found** (doctor reports `copilot_cli: fail`): install per the GitHub Copilot CLI docs and confirm `copilot.exe` is on PATH (`Get-Command copilot`). Re-run `.\scripts\install.ps1` so the new directory is baked into the wrappers. If Copilot CLI was reinstalled to a different location, you must re-run install — the wrappers cache the old path.
- **BurntToast install failed**: check PSGallery trust (`Get-PSRepository PSGallery` should be `Trusted`), check network reachability to `powershellgallery.com`, then manually run `Install-Module BurntToast -Scope CurrentUser -Force -AcceptLicense`. On corp networks the NuGet provider bootstrap may also need `Install-PackageProvider -Name NuGet -Force -Scope CurrentUser`.
- **Task didn't fire at 5:30pm**: check `Get-ScheduledTaskInfo -TaskPath '\WorkJournal\' -TaskName Daily` (especially `LastRunTime` and `LastTaskResult`); open the Task Scheduler Operational log in `taskschd.msc`. Remember `LogonType=Interactive` means the task does NOT fire while you're signed out — `StartWhenAvailable=true` will catch it on next sign-in.
- **Toast didn't show on stale heartbeat**: confirm a logged-in interactive desktop session is active (toasts no-op from `S4U`/`ServiceAccount` contexts); confirm BurntToast is installed (`Get-Module -ListAvailable BurntToast`); manually run `& .\scripts\run-heartbeat.ps1` after editing `state.json` to set `last_successful_run_utc` to a date 8+ days ago. Exit code 3 + a toast in Action Center confirms the wiring.
- **Pre-install bootstrap fails**: if `pip install -e .` fails because the venv is missing pip or pyyaml (stale partial setup), run `python -m ensurepip --upgrade` inside the activated venv, then re-run `pip install -e .`.

## Uninstall

```powershell
.\scripts\uninstall.ps1
```

Removes the two scheduled tasks under `\WorkJournal\` (`Daily` and `Heartbeat`). Idempotent — safe to re-run when tasks are already gone. Does NOT touch state, token cache, logs, OneDrive journal, or BurntToast (D-11/D-12). The empty `\WorkJournal\` Task Scheduler folder is left behind; delete it via `taskschd.msc` if desired.

### Manual cleanup (optional)

Each line is independent. Run only what you want gone.

```powershell
# Local state, token cache adjacencies, and logs
Remove-Item -Recurse "$env:LOCALAPPDATA\work-journal"

# Revoke the az-cached tokens that work-journal borrows from
az logout

# Remove the BurntToast PowerShell module (left installed by uninstall — D-12)
Uninstall-Module BurntToast -AllVersions
```

**Warning:** the OneDrive journal folder is your journal. Back up before deleting.

```powershell
# DESTRUCTIVE — back up first
Remove-Item -Recurse "$env:OneDriveCommercial\work-journal"
```
