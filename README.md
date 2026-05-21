# Work Journal

An automated daily workflow that runs on a Windows laptop at ~5:30pm, gathers everything you produced or contributed to that day across Azure DevOps and local AI coding sessions (Claude Code, Copilot CLI), and appends a concise entry to a markdown file in OneDrive for Business. The journal accumulates month over month as a real, low-fluff record of "what did I actually do" that survives memory loss.

Each daily entry must reflect real outcomes and substantive contributions — never activity-as-output theater. If a day was light, the entry is light (or empty); the journal's credibility depends on never inflating.

## Prerequisites

- **Python 3.12+** on PATH (`python --version`).
- **Azure CLI** installed. The onboarding script will prompt you to `az login` if you are not already signed in. Auth (Graph identity calls + ADO) borrows tokens from `az` at runtime.
- **GitHub Copilot CLI** installed and on PATH. `Get-Command copilot` must succeed before onboarding finishes — the path is baked into the freshly registered scheduled-task wrappers.
- **OneDrive for Business** signed in with initial sync complete (optional — the default journal location is `~/work-journal`, but you can point it at your OneDrive folder during onboarding).
- **PowerShell 5.1+** (built-in on Windows 10/11). The scheduled tasks invoke `powershell.exe`, not `pwsh.exe`.
- **pipx** (optional but recommended). If missing, the onboarding script prints a one-line remediation: `python -m pip install --user pipx`.
- **`gh` CLI** (optional). Path A onboarding uses `gh` to download release assets; Path B (browser download) works without `gh`.

## Onboarding

Two ways to get the release assets onto your machine. Either way, you end with the wheel and `onboard.ps1` in the same folder, then run `.\onboard.ps1`.

### Path A — `gh` CLI (preferred)

Run from a directory where you want the release assets to land (e.g., `$HOME\Downloads\work-journal`).

```powershell
gh release download --repo mihirheda/work-journal `
                   --pattern '*.whl' --pattern 'onboard.ps1'
.\onboard.ps1
```

`onboard.ps1` walks 7 steps and prints `==> Onboarding complete` on success. On any failure it exits with the step number and a copy-pasteable remediation line.

### Path B — browser

1. Open https://github.com/mihirheda/work-journal/releases/latest
2. Download both `work_journal-*.whl` and `onboard.ps1` into the same folder.
3. From that folder in PowerShell: `.\onboard.ps1`

If the script is blocked by Windows execution policy, run `Unblock-File .\onboard.ps1` first, or `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned -Force`.

## Daily use

- The daily task fires automatically at the configured time (default 17:30 local).
- Entries land in the configured output directory (default `~/work-journal/YYYY/MM.md`, one file per month, append-only).
- Catch-up logic backfills missed days up to a 7-day cap.
- A brief PowerShell window flash on schedule is by-design — the task uses `LogonType=Interactive` so no password is stored anywhere.
- The task does not fire while you are signed out. `StartWhenAvailable=true` + `WakeToRun=true` catch missed triggers on next sign-in or wake.

## Common errors

### `az login` required

Symptoms: `AADSTS...` errors, or the CLI prints "az login required". Run `az login`. The work-journal token borrow picks up the refreshed `az` cache on the next call.

### OneDrive not signed in

If you configured the journal to write to an OneDrive-synced folder, ensure OneDrive for Business is signed in and the initial sync has completed. If the path in `config.toml` uses `${OneDriveCommercial}`, consider replacing it with an absolute path — the env var is volatile and may not be set in Task Scheduler sessions.

### Copilot CLI not on PATH

Install per the GitHub Copilot CLI docs, then confirm `copilot.exe` is on PATH via `Get-Command copilot`. Re-run `.\onboard.ps1` so the path is baked into the freshly registered task wrappers.

### Config validation failures (`ConfigInvalid` / `ConfigMissing` / `MissingEnvVar`)

Run `work-journal doctor` for per-field validation. If the error is `ConfigMissing`, run `work-journal init` to walk the wizard. If the error is `MissingEnvVar`, the message names which environment variable is missing — either set it or replace the `${VAR}` reference in `config.toml` with an absolute path.

## Uninstall

```powershell
work-journal uninstall-schedule
pipx uninstall work-journal
```

Removes both scheduled tasks under `\WorkJournal\` and the pipx-installed binary. Does NOT touch state, token cache, logs, or your journal. For deeper cleanup (state, OneDrive journal, BurntToast module, az tokens), see [docs/REFERENCE.md](docs/REFERENCE.md) §Uninstall — manual cleanup.

## Deeper docs

For manual commands, deeper troubleshooting, and inspecting state and logs, see [docs/REFERENCE.md](docs/REFERENCE.md).
