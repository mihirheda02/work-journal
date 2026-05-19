# Work Journal Reference

Manual commands, extended troubleshooting, state and log inspection, and release notes for the maintainer. The day-to-day onboarding flow lives in [../README.md](../README.md).

## Manual commands

### `work-journal show [YYYY-MM]`

Print a journal file to stdout. With no argument, prints the current month. With `YYYY-MM`, prints that specific month. Auto-detects `glow` then `bat` on PATH and pipes through the first found; without either, raw markdown goes to stdout.

### `work-journal doctor`

Health check across token cache, OneDrive path, Copilot CLI presence, state file, timezone, and effective config. Prints `pass`/`fail` per check with per-field remediation on failure.

### `work-journal dry-run --date YYYY-MM-DD`

Preview a single day's entry without writing to the journal. Useful for sanity-checking the digest before a real run or after a config change.

### `work-journal heartbeat`

Exits 3 if `last_successful_run_utc` in `state.json` is more than 7 days old. The scheduled `\WorkJournal\Heartbeat` task invokes this weekly.

### `work-journal run`

The daily entrypoint — what the scheduled `\WorkJournal\Daily` task invokes. Runs the full pipeline: gather, summarize, append.

### `work-journal init --reconfigure`

Re-walk the configuration wizard with the current `config.toml` values pre-filled as defaults. Use this after a tenant change, an ADO project move, or any environment shift.

### `work-journal init --write-default`

Write a commented template `config.toml` to `%LOCALAPPDATA%\work-journal\config.toml` for hand-editing. Skips the interactive wizard.

### `work-journal uninstall-schedule`

Remove both scheduled tasks under `\WorkJournal\` (`Daily` and `Heartbeat`). Idempotent — safe to re-run when tasks are already gone.

## Troubleshooting (extended)

### BurntToast install failed

Check PSGallery trust (`Get-PSRepository PSGallery` should be `Trusted`), check network reachability to `powershellgallery.com`, then run `Install-Module BurntToast -Scope CurrentUser -Force -AcceptLicense`. On corp networks the NuGet provider bootstrap may also need `Install-PackageProvider -Name NuGet -Force -Scope CurrentUser`. Toast is optional — the rest of the failure-notify ladder still works without it.

### Scheduled task didn't fire at the configured time

Check `Get-ScheduledTaskInfo -TaskPath '\WorkJournal\' -TaskName Daily` (especially `LastRunTime` and `LastTaskResult`); open the Task Scheduler Operational log in `taskschd.msc`. Remember `LogonType=Interactive` means the task does NOT fire while you are signed out — `StartWhenAvailable=true` catches it on next sign-in.

### Toast didn't show on stale heartbeat

Confirm a logged-in interactive desktop session is active (toasts no-op from `S4U` / `ServiceAccount` contexts); confirm BurntToast is installed (`Get-Module -ListAvailable BurntToast`); manually run the heartbeat task after editing `state.json` to set `last_successful_run_utc` to a date 8+ days ago. Exit code 3 plus a toast in Action Center confirms the wiring.

### Pre-install bootstrap fails (pipx / venv issues)

If `pipx install` fails because pip itself is missing or broken, run `python -m ensurepip --upgrade`, then `python -m pip install --user pipx`. Re-run `.\onboard.ps1` from the directory holding the wheel.

### Scheduled task fires but no entry appears

Check `%LOCALAPPDATA%\work-journal\logs\` for the run's structured logs; look for `event="run.completed"` versus `event="run.aborted"`. Verify the journal file mtime under `<OneDrive>\work-journal\YYYY\MM.md` matches the expected run time. If logs show `event="run.aborted"` with a `reason=` field, that reason is the failure to remediate.

## Inspecting state and logs

### State: `%LOCALAPPDATA%\work-journal\state.json`

Flat path (an older doubled `\work-journal\work-journal\` layout is auto-migrated on load). Contains `schema_version`, `last_successful_run_utc`, and per-source watermarks. Safe to inspect; hand-edit only when you know what you are doing.

### Logs: `%LOCALAPPDATA%\work-journal\logs\`

14-day rotation, JSON-line plus key=value console format. Grep by `event=` to slice. Each run is tagged with a `run_id` for correlating across log lines.

### Token cache: `%USERPROFILE%\.azure\`

Managed by `az`, not by work-journal. To force a refresh, run `az logout` then `az login`.

### Journal: `<OneDrive>\work-journal\YYYY\MM.md`

Append-only, atomic writes (read whole file, append in memory, write via temp + rename). One file per month.

### Migration from a v1 install on the same machine

If a v1 install previously ran on this machine, v2 reads `state.json` watermarks unchanged on first run — verify with `work-journal heartbeat` exiting 0 once `last_successful_run_utc` is fresh.

## Optional ergonomics

`work-journal show` auto-detects `glow` then `bat` on PATH and pipes through the first found. Without either, raw markdown goes to stdout.

```powershell
winget install charmbracelet.glow
winget install sharkdp.bat
```

Either is a one-time install. Neither is required.

## Uninstall — manual cleanup (optional)

`work-journal uninstall-schedule` plus `pipx uninstall work-journal` (per README §Uninstall) covers the binary and the scheduled tasks. The following lines are independent — run only what you want gone.

```powershell
# Local state, token cache adjacencies, and logs
Remove-Item -Recurse "$env:LOCALAPPDATA\work-journal"

# Revoke the az-cached tokens that work-journal borrows from
az logout

# Remove the BurntToast PowerShell module (left installed by uninstall)
Uninstall-Module BurntToast -AllVersions
```

The empty `\WorkJournal\` Task Scheduler folder is left behind after `uninstall-schedule`; delete it via `taskschd.msc` if desired.

**Warning:** the OneDrive journal folder is your journal. Back up before deleting.

```powershell
# DESTRUCTIVE — back up first
Remove-Item -Recurse "$env:OneDriveCommercial\work-journal"
```

## Cutting a release (for the maintainer)

Releases are cut manually — no CI per D-02.

Bump the version in `pyproject.toml`, commit, tag (`git tag vX.Y.Z`), then run the build + release commands:

```powershell
python -m build
gh release create v2.0.0 dist\*.whl scripts\onboard.ps1 `
  --title "v2.0.0 — packaged + portable" `
  --notes "Install: see README §Onboarding"
```

Each release attaches the wheel plus `onboard.ps1` as assets; teammates download both per README §Onboarding.
