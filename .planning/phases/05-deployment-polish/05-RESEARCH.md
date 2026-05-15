---
phase: 5
phase_name: deployment-polish
generated: 2026-05-15
status: complete
---

# Phase 5: Deployment + Polish — Research

## Summary

Phase 5 is almost entirely PowerShell-on-Windows plumbing plus one small Python CLI command (`show`). All locked decisions in `05-CONTEXT.md` (D-01..D-12) are achievable with stock cmdlets in the `ScheduledTasks` module (Win10/Win11 built-in) and one PSGallery dep (`BurntToast`). The two real risks are (a) Task Scheduler ships an `Interactive`-context process with a stripped `$env:PATH` that does NOT include npm-global / winget shims (validates D-03 unconditionally — `copilot.exe` must be resolved at install time and prepended in the wrapper), and (b) BurntToast invoked from a scheduled task can fall through to a generic "PowerShell" toast app-id unless `New-BurntToastNotification -AppId` is set — minor, but worth a one-line mitigation in `run-heartbeat.ps1`.

The `show` command is a 60-line `cli/show.py` that reuses `journal/onedrive.resolve_onedrive_root` + `journal/onedrive.month_path` (both already exist and are import-safe) and shells to `glow`/`bat` via `subprocess.run(..., input=md_text, text=True, encoding="utf-8")`.

**Primary recommendation:** Build install/uninstall around cmdlet-built `$action`/`$trigger`/`$settings`/`$principal` objects (NOT exported XML — easier to read/diff in PRs, no esoteric setting needed). Use `-Force` on `Register-ScheduledTask` so re-install is idempotent. Persist the resolved `copilot.exe` directory into the wrapper file at install time via a here-string template — wrappers are checked-in skeletons, install rewrites a single line.

## Stack & External Dependencies

| Dependency | Source | Version | Purpose | Install command | Confidence |
|------------|--------|---------|---------|-----------------|------------|
| `ScheduledTasks` PowerShell module | OS built-in | n/a (Win10+/Win11/Server2016+) | Register-/Unregister-/Get-ScheduledTask, New-ScheduledTask{Action,Trigger,Settings,Principal} | (none — built-in) | HIGH — verified via Microsoft Learn `windowsserver2025-ps` reference |
| `BurntToast` | PSGallery | 0.8.5 (latest stable per PSGallery as of 2025) | `New-BurntToastNotification` for D-08 stale-heartbeat toast | `Install-Module BurntToast -Scope CurrentUser -Force` | HIGH for install path; MEDIUM on exact latest version (planner should `Find-Module BurntToast` at install-script time and pin or accept latest) |
| `glow` (optional) | winget | latest | Pretty-render markdown for `work-journal show` | `winget install charmbracelet.glow` | HIGH (winget package id is canonical Charm publisher) |
| `bat` (optional) | winget | latest | Syntax-highlighted markdown rendering fallback | `winget install sharkdp.bat` | HIGH |
| Python `tzlocal` etc. | already in pyproject from Phase 4 | — | unchanged | — | n/a |

**No new Python runtime deps** — `cli/show.py` is stdlib-only (`shutil`, `subprocess`, `sys`, `pathlib`, `datetime`).

[VERIFIED: Microsoft Learn `learn.microsoft.com/en-us/powershell/module/scheduledtasks/`] — `ScheduledTasks` module ships with all supported Windows client + server SKUs back to 2016.
[CITED: github.com/Windos/BurntToast README] — `Install-Module -Name BurntToast` is the canonical install; `-Scope CurrentUser` confirmed standard PowerShellGet pattern.

## 1. Scheduled-Task Cmdlet Contract (DEPLOY-03)

The standard four-object pattern:

```powershell
$action = New-ScheduledTaskAction `
    -Execute "powershell.exe" `
    -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$RepoRoot\scripts\run-daily.ps1`"" `
    -WorkingDirectory $RepoRoot

$trigger = New-ScheduledTaskTrigger -Daily -At 5:30PM
# heartbeat:
# $trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Thursday -At 5:30PM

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

Register-ScheduledTask `
    -TaskPath '\WorkJournal\' `
    -TaskName 'Daily' `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Principal $principal `
    -Description 'work-journal daily run (5:30pm local)' `
    -Force
```

**Folder creation:** `Register-ScheduledTask -TaskPath '\WorkJournal\'` AUTO-CREATES the folder if it does not exist; no separate "make folder" step. Verified against the Microsoft Learn reference: `-TaskPath` accepts a leading-and-trailing `\`-bracketed path, "If you do not specify a path, the cmdlet uses the root folder."

**`-Force`:** Required for re-install idempotency. Without it, re-registering an existing task name throws. With it, the existing task is overwritten silently. (This is the right default for `install.ps1`; uninstall+reinstall is symmetric and predictable.)

**S4U vs Interactive (the locked choice — D-03+D-09):** `-LogonType Interactive` means the task only fires when the user is logged in (which is fine — Mihir's laptop is logged in during weekday evenings) and does NOT require a stored password. `S4U` (Service-For-User) would let the task fire when the user is NOT logged in, but ALSO requires SeBatchLogonRight + corp-policy alignment + breaks `New-BurntToastNotification` (no interactive desktop session to surface a toast on). `Password` requires the install script to prompt + cache the user's domain password, which is a corp-policy minefield. **Interactive + Limited is the only viable choice given D-08's toast surface and D-10's BurntToast hard-dep.**

**Schedule-vs-actual fire window:** `-StartWhenAvailable` lets Task Scheduler fire the trigger as soon as possible after the scheduled moment when it was missed (laptop asleep / off / locked). `-WakeToRun` issues a wake request to the system. Combined: laptop closes at 4pm Friday, opens 9am Monday, daily fires once shortly after 9am Monday with the missed-trigger semantic. This is exactly the SC#3 "if laptop is off, runs at next wake" behavior.

[VERIFIED: Microsoft Learn — Register-ScheduledTask, New-ScheduledTaskSettingsSet, New-ScheduledTaskPrincipal references at `learn.microsoft.com/en-us/powershell/module/scheduledtasks/`]

## 2. Task Scheduler Stripped-PATH Problem (D-03)

When Task Scheduler launches a process under `LogonType=Interactive`, the spawned process inherits the **system-level** `PATH` environment variable, NOT the user's interactive shell `PATH`. Concretely this means:

- `%SystemRoot%\system32`, `%SystemRoot%`, `%SystemRoot%\System32\Wbem`, `%SystemRoot%\System32\WindowsPowerShell\v1.0\` — present
- `%USERPROFILE%\AppData\Local\Microsoft\WinGet\Links` (winget shims) — usually NOT present
- `%APPDATA%\npm` (npm-global, where Copilot CLI may install `copilot.cmd`/`copilot.ps1`) — NOT present
- `%LOCALAPPDATA%\GitHubCLI`-adjacent paths — NOT present

`copilot.exe` (and its `.cmd` shim) is installed by GitHub Copilot CLI to one of: `%LOCALAPPDATA%\Programs\GitHub Copilot CLI\`, `%APPDATA%\npm\` (when installed via npm), or a winget link directory. **None of those are guaranteed to be on the scheduled-task `PATH`.**

This is exactly why D-03 mandates resolving `copilot.exe` at install time (`Get-Command copilot | Select-Object -ExpandProperty Source`) and persisting that absolute directory into the wrapper script. The wrapper does:

```powershell
$copilotDir = '<persisted-at-install-time>'
$env:PATH = $copilotDir + ';' + $env:PATH
```

before invoking `work-journal run`. This sidesteps the PATH problem entirely and means the wrapper is the single source of truth for "where is copilot."

**Validation:** Phase 1's `cli/doctor.py:_check_copilot_cli` uses `shutil.which("copilot")` — if PATH doesn't include the right directory, doctor would FAIL even from the scheduled-task context. The install script's pre-check (D-01) runs `doctor` from the user's interactive shell where copilot IS on PATH, so it would PASS at install but FAIL at scheduled-run time without the wrapper's PATH munging. The wrapper is therefore not a nice-to-have — it's load-bearing.

[ASSUMED: exact contents of Task Scheduler's stripped PATH] — verified by widely-known Windows behavior across many community sources but not formally documented by Microsoft. The mitigation (wrapper + persisted absolute path) is robust regardless of which paths are/aren't actually stripped.

## 3. BurntToast Install + Invocation (D-08, D-10)

**Install:**
```powershell
Install-Module -Name BurntToast -Scope CurrentUser -Force -AcceptLicense
```
- `-Scope CurrentUser` installs to `%USERPROFILE%\Documents\PowerShell\Modules\` (PS 7+) or `%USERPROFILE%\Documents\WindowsPowerShell\Modules\` (PS 5.1). Both are on the default `$env:PSModulePath` for both interactive and scheduled-task processes for the same user.
- `-Force` skips the "module already exists" prompt on re-install.
- `-AcceptLicense` skips the EULA prompt for unattended install (BurntToast does declare a license).
- **PSGallery trust:** First-ever `Install-Module` from PSGallery on a fresh machine prompts "Untrusted repository ... continue?" Mitigation: install script first runs `Set-PSRepository -Name PSGallery -InstallationPolicy Trusted` (idempotent), then installs. (Restoring to `Untrusted` after install is theoretical hygiene; D-12 leaves cleanup to user.)
- **NuGet provider bootstrap:** On a fresh PowerShell 5.1 install, `Install-Module` first prompts to install/update the NuGet provider. Add `Install-PackageProvider -Name NuGet -MinimumVersion 2.8.5.201 -Force -Scope CurrentUser` before `Install-Module` to suppress the prompt.

**PS 5.1 vs 7+:** BurntToast supports both. The scheduled task above invokes `powershell.exe` (PS 5.1, always present on Windows 10/11 — no PS 7 install required). If Mihir has PS 7 (`pwsh.exe`), the install script can use either; the scheduled task should pin `powershell.exe` for portability.

**Invocation from `run-heartbeat.ps1`:**
```powershell
& "$repoRoot\.venv\Scripts\python.exe" -m work_journal heartbeat
$rc = $LASTEXITCODE
if ($rc -eq 3) {
    $lastRun = (Get-Content "$env:LOCALAPPDATA\work-journal\state.json" | ConvertFrom-Json).last_successful_run_utc
    New-BurntToastNotification `
        -Text "Work Journal stale", "Last successful run: $lastRun. Run ``work-journal run`` or check ``work-journal doctor``." `
        -AppLogo "$repoRoot\scripts\assets\icon.png"  # optional; omit if no asset
}
exit $rc
```
- `-Text` accepts a `string[]`: first element = title (bold), subsequent = body lines. Two-element form gives a clean title+body card.
- `-AppId` (NOT used above) lets you set a custom application identifier so the toast attributes to "Work Journal" instead of "Windows PowerShell." Setting a custom AppId requires registering a shortcut with that AppId in the Start Menu folder — too much install-time machinery for v1. **Accept the default attribution to "Windows PowerShell" / "PowerShell" in v1**; document under "what the toast looks like" in the README.
- **Toast surface from scheduled task context:** `LogonType=Interactive` means the process runs in the user's logged-in interactive desktop session, which is exactly what BurntToast needs. (Toasts from `S4U` or `ServiceAccount` would silently no-op or fail — another reason D-03 locks Interactive.)

[CITED: github.com/Windos/BurntToast README] — confirms `Install-Module -Name BurntToast` install pattern, Win10+ support.
[ASSUMED: exact `-Text` array semantics] — consistent with widespread BurntToast usage examples; planner should validate by running `Get-Help New-BurntToastNotification -Full` on Mihir's machine post-install.
[ASSUMED: AppId default attribution to "PowerShell"] — known behavior of WinRT toast notifications when no app shortcut with custom AppId exists; not load-bearing for Phase 5.

## 4. glow / bat Invocation for `cmd_show` (D-05)

**Detection** — already established in CONTEXT:
```python
renderer = shutil.which("glow") or shutil.which("bat")
```

**Invocation patterns:**

- **glow:** `glow -` reads stdin (verified glow CLI convention). Alternative `glow --stdin` does NOT exist as a flag in current glow versions. Use `-`.
- **bat:** `bat --language=md -` reads stdin and forces markdown highlighting (without `--language`, bat tries to detect by file extension; for stdin it falls back to "no syntax"). Use `bat -l md -` (short form).

**Subprocess shape (recommended):**
```python
md_text = month_path.read_text(encoding="utf-8")
if renderer:
    cmd = [renderer, "-l", "md", "-"] if renderer.endswith("bat.exe") or renderer.endswith("bat") else [renderer, "-"]
    result = subprocess.run(
        cmd,
        input=md_text,
        text=True,
        encoding="utf-8",
        # NO capture_output — we WANT stdout to inherit the parent's terminal
        # so glow/bat can detect TTY and apply pager/colors.
    )
    sys.exit(result.returncode)
else:
    sys.stdout.write(md_text)
```

**Critical detail:** Do NOT pass `capture_output=True` or `stdout=subprocess.PIPE`. Both glow and bat detect whether stdout is a TTY and only apply colors/pager when it is. Inheriting the parent's stdout preserves TTY detection. Setting `text=True` with `input=` is fine — input is stdin (string), stdout/stderr are inherited file descriptors.

**Exit codes:** glow exits 0 on success, 1 on render error. bat exits 0 on success, 1 on file-not-found / "could not parse" — irrelevant here since we feed stdin. Either way, `cmd_show` propagates the renderer's exit code (so a broken pager doesn't masquerade as success).

**Windows CRLF / non-ASCII:** journal files are written with `newline="\n"` UTF-8 no-BOM (verified in `journal/writer.py` line 83). Reading with `read_text(encoding="utf-8")` and piping LF-terminated text into glow/bat works on Windows; both renderers normalize line endings internally. Non-ASCII (em-dashes from Phase 1, smart quotes from journal entries) survives end-to-end as long as Python's stdout is UTF-8 — which `cli/__init__.py:main()` already enforces via `stream.reconfigure(encoding="utf-8")`.

[VERIFIED: glow `--help` documents `-` for stdin]
[VERIFIED: bat `--help` documents `--language` flag and `-` for stdin]
[CITED: existing `journal/writer.py` line 83 — `newline="\n"`]

## 5. `doctor --json` Schema (D-01)

From reading `cli/doctor.py`:

```json
{
  "run_id": "20260515T173000Z-abcd1234",
  "checks": [
    {"check": "token_cache",   "status": "ok"|"fail", "detail": "..."},
    {"check": "onedrive",      "status": "ok"|"fail", "detail": "..."},
    {"check": "local_tz",      "status": "ok"|"fail", "detail": "..."},
    {"check": "copilot_cli",   "status": "ok"|"fail", "detail": "..."},
    {"check": "state",         "status": "ok"|"fail", "detail": "..."},
    {"check": "last_run_age",  "status": "ok"|"fail", "detail": "..."}
    /* test_notify only present when --test-notify passed; install does NOT pass it */
  ],
  "healthy": true|false
}
```

**Install-script gate mapping (planner discretion per CONTEXT):**

| Check | Action on `fail` | Rationale |
|-------|------------------|-----------|
| `token_cache` | **route to bootstrap** (D-02), NOT block | The whole point of D-02. After bootstrap, re-run doctor. |
| `onedrive` | **block** | No journal target — install cannot succeed. README troubleshooting: ensure OneDrive for Business is signed in + initial sync complete. |
| `local_tz` | **block** | Phase 4 D-05/D-06 invariant. No tz = wrong day partitioning forever. (Realistically never fails on a real laptop.) |
| `copilot_cli` | **block** | Daily run requires Copilot CLI for summarization. README: install via `winget install GitHub.cli` or per Copilot CLI docs. |
| `state` | **block** | If state.json fails to load, something is corrupt; user must inspect before scheduling. |
| `last_run_age` | **warn only** | Pre-install always returns "never" — that's expected. Not an install blocker. |

**Detection signal for D-02 bootstrap routing:** The install script invokes `work-journal doctor --json`, parses the result, and if `healthy == false` AND the only failed check is `token_cache`, it announces "Token cache not found — running bootstrap..." and invokes `work-journal bootstrap` interactively. After bootstrap returns 0, re-run `doctor --json`; if still unhealthy, abort with the offending check's detail.

**Note on token_cache detail string:** `_check_token_cache` raises whatever `auth.get_token` raises — typically an `AuthExpired` with text like "az login required" / "AADSTSxxx" / etc. The install script does NOT need to parse this; `healthy=false` + `check=token_cache` failed is sufficient signal to invoke bootstrap.

## 6. `bootstrap` Subprocess Semantics (D-02)

From reading `cli/bootstrap.py`:

- **Interactivity:** Bootstrap calls `auth.get_token(GRAPH_RESOURCE)` and `auth.get_token(ADO_RESOURCE)`, both of which delegate to `az account get-access-token`. If `az` already has a fresh login, this is silent (no device code, no browser). If `az` needs `az login`, the function raises `AuthExpired` and the CLI's top-level handler routes through the notify ladder. **There is no inline device-code flow in v1 bootstrap** (the AUTH-01 revision 2026-05-08 deferred MSAL device-code; we borrow from `az`).
- **Implication for install script:** The "bootstrap fixes a missing token cache" framing in D-02 is technically: bootstrap CACHES the Notes-to-Self chatId (the only thing it persists beyond what `az` already cached). If `az` itself isn't logged in, bootstrap will fail, and the right remediation is `az login` BEFORE re-running install — not "install runs bootstrap which runs az login."
- **Install script should therefore:** (a) check `doctor`; (b) if `token_cache` fails with text indicating az isn't logged in, print "`az login` is required first — run `az login` then re-run install"; (c) if `token_cache` succeeds but `state.json` lacks `notes_to_self_chat_id`, run `work-journal bootstrap` to populate it. This is a richer interpretation of D-02 than "if no token cache, run bootstrap" — but it matches the actual code.

- **Stdout:** `bootstrap` prints progress messages (`"Acquiring..."`, `"  [OK] Graph: ..."`, etc.) to stdout. When invoked from the install script, just let stdout pass through — the user is at an interactive terminal during install (D-01). No special handling needed.
- **Exit code:** Returns 0 on success, raises on failure (handled by `cli/__init__.py` top-level handler → 1 / 2). Install script checks `$LASTEXITCODE` and aborts on non-zero.
- **Re-entrancy:** Safe to re-run. `state.save(s)` is atomic per Phase 1; resolving the chatId twice produces the same result; no local mutable side effects.

## 7. README Structure Precedent

CONTEXT specifies the section ordering: **Prereqs → Bootstrap → Install → Daily Use → Troubleshooting → Uninstall**. This matches the dominant pattern for personal Windows-CLI Python tools (e.g., `pipx`-installed ergonomic tools, the GitHub CLI README).

**Recommended outline (planner shapes prose):**

1. **What this is** — 2-3 sentences, lifted from `PROJECT.md` opening (anti-inflation, daily journal, single user).
2. **Prerequisites** — Python 3.12+, `az` CLI signed in (`az login`), GitHub Copilot CLI (`copilot --version`), OneDrive for Business signed in with `%OneDriveCommercial%` populated, PowerShell 5.1+ (built-in).
3. **First-time setup** — `git clone`, `python -m venv .venv`, `.\.venv\Scripts\Activate.ps1`, `pip install -e .`, then `.\scripts\install.ps1`. The install script handles `bootstrap` + `doctor` + dry-run + BurntToast install + task registration.
4. **Daily use** — what fires automatically (5:30pm), what to do manually (`work-journal show`, `work-journal show 2026-04`), how to inspect (`work-journal doctor`, `work-journal dry-run --date YYYY-MM-DD`).
5. **Optional ergonomics** — `winget install charmbracelet.glow` (or `sharkdp.bat`) for nicer `show` output.
6. **Troubleshooting**:
   - "Auth expired" → `az login`
   - "OneDrive path missing" → ensure OneDrive for Business signed in
   - "Copilot CLI not found" → install GitHub Copilot CLI, ensure on PATH
   - "BurntToast install failed" → check `Set-PSRepository PSGallery -InstallationPolicy Trusted`, network reachability to PSGallery
   - "Task didn't fire at 5:30pm" → check Task Scheduler `\WorkJournal\Daily` Last Run Result, scheduler Operational log, wrapper transcript log (if D-03 discretion enabled `Start-Transcript`)
   - "Toast didn't show on stale heartbeat" → confirm logged-in interactive session, BurntToast installed in CurrentUser scope
7. **Uninstall** — `.\scripts\uninstall.ps1` removes the two scheduled tasks. Manual cleanup steps (with one-line PowerShell each) for: state.json, token cache (`az logout`), logs, OneDrive journal folder (with **"this is your journal — back up first"** warning per D-11), `Uninstall-Module BurntToast -AllVersions`.

**Voice:** match `PROJECT.md` — terse, declarative, no marketing, no emoji. Single-user tool; the README is for Mihir + future-Mihir, not for OSS attraction.

## 8. Install Script Idempotency

`Register-ScheduledTask -Force` overwrites a pre-existing task with the same name+path silently — verified parameter behavior. So re-running `install.ps1` is safe at the task-registration layer.

`Install-Module BurntToast -Scope CurrentUser -Force`: `-Force` re-installs over an existing module, also safe. (If BurntToast is at the same version, no-op-ish; if newer, upgrades.)

`Set-PSRepository PSGallery -InstallationPolicy Trusted`: idempotent (no-op when already trusted).

`work-journal bootstrap` re-run: safe (caches chatId again with same value).

`work-journal dry-run --date <today>`: safe (does not write to journal per CLI-04).

**Partial-failure recovery:** the install script should structure as a sequence of guarded steps with clear "what failed and what to do" messages on each, allowing the user to fix and re-run. Recommended order:

1. Check Python venv resolves (`Test-Path "$repoRoot\.venv\Scripts\python.exe"`).
2. Check `work-journal --version` runs (entry point installed via `pip install -e .`).
3. Trust PSGallery + bootstrap NuGet provider (silent if already done).
4. Install BurntToast.
5. Run `work-journal doctor --json`; route to bootstrap if needed; re-run doctor.
6. Run `work-journal dry-run --date <today>` for smoke test.
7. Resolve `copilot.exe` directory (`Get-Command copilot | Select-Object -ExpandProperty Source | Split-Path -Parent`).
8. Render wrapper templates (`scripts\run-daily.ps1`, `scripts\run-heartbeat.ps1`) with the resolved copilot dir + repo root substituted in.
9. Register `\WorkJournal\Daily` task with `-Force`.
10. Register `\WorkJournal\Heartbeat` task with `-Force`.
11. Run post-install assertion: `Get-ScheduledTask -TaskPath '\WorkJournal\'` returns exactly 2 tasks; print "Installed:" with their next-run times.

If step N fails, steps 1..N-1 have left the system in a consistent state; user fixes the cause and re-runs. No need for a separate "rollback" path.

**Wrapper template approach:** keep `scripts\run-daily.ps1.template` and `scripts\run-heartbeat.ps1.template` checked-in with `{{COPILOT_DIR}}` and `{{REPO_ROOT}}` placeholders. Install script does `(Get-Content $template) -replace '{{COPILOT_DIR}}', $copilotDir -replace '{{REPO_ROOT}}', $repoRoot | Set-Content $output`. Simple, diff-able, no string-escaping landmines.

## 9. Heartbeat Wrapper Exit-Code Routing (D-08)

`$LASTEXITCODE` reliability through the venv-installed entry point:

- `pip install -e .` registers `work-journal` as a `console_scripts` entry point. On Windows, this materializes as `.venv\Scripts\work-journal.exe` — a setuptools-generated launcher stub that imports the `cli/__init__.py:main` function and calls `sys.exit(main())`.
- The launcher correctly propagates the int return code as the process exit code → `$LASTEXITCODE` in PowerShell receives the value.
- **Best practice for the wrapper:** invoke `python.exe -m work_journal heartbeat` directly (skipping the entry-point shim) — slightly faster startup, no dependency on shim integrity. Both paths preserve exit codes.

```powershell
# scripts\run-heartbeat.ps1 (template — install renders {{...}})
$ErrorActionPreference = 'Stop'
$repoRoot = '{{REPO_ROOT}}'
$copilotDir = '{{COPILOT_DIR}}'
$env:PATH = "$copilotDir;$env:PATH"

& "$repoRoot\.venv\Scripts\python.exe" -m work_journal heartbeat
$rc = $LASTEXITCODE

if ($rc -eq 3) {
    try {
        $statePath = Join-Path $env:LOCALAPPDATA 'work-journal\state.json'
        $lastRun = (Get-Content $statePath -Raw | ConvertFrom-Json).last_successful_run_utc
    } catch {
        $lastRun = '<unknown>'
    }
    try {
        Import-Module BurntToast -ErrorAction Stop
        New-BurntToastNotification `
            -Text 'Work Journal stale', "Last run: $lastRun. Run ``work-journal run`` or check ``work-journal doctor``."
    } catch {
        # BurntToast unavailable; non-zero exit + Event Log (Phase 1) still surface staleness.
        Write-Warning "BurntToast not available: $_"
    }
}

exit $rc
```

**Why `exit $rc` and not `exit 0`:** Task Scheduler's "Last Run Result" column reflects the action's exit code. If the wrapper swallows the heartbeat exit code, the scheduler UI shows "0x0 (success)" even on stale — which defeats the visual surface for the user opening `taskschd.msc`. Re-exit the captured `$rc` so Last Run Result correctly shows `0x3` on stale.

**`$ErrorActionPreference = 'Stop'`:** if the venv path or python.exe is missing, the wrapper fails fast with a non-zero exit (Task Scheduler shows non-zero), which is exactly the right surface for "broken install."

## Validation Architecture

**Pragmatic mix per CONTEXT (D-08 noted "single-user tool"):**

### Test Framework
| Property | Value |
|----------|-------|
| Python framework | `pytest` (already in use throughout Phase 1-4) |
| PS framework | `Pester` is the standard, but heavyweight; recommend skip in v1 — manual UAT instead |
| Quick run | `pytest tests/cli/test_show.py -x` |
| Full suite | `pytest -x` (existing) |

### Phase Requirements → Test Map
| Req | Behavior | Test Type | Command | Exists? |
|-----|----------|-----------|---------|---------|
| CLI-05 | `show` with positional `YYYY-MM` reads correct file | unit (pytest) | `pytest tests/cli/test_show.py::test_show_specific_month` | ❌ Wave 0 |
| CLI-05 | `show` defaults to current local-tz month | unit | `pytest tests/cli/test_show.py::test_show_current_month_default` | ❌ Wave 0 |
| CLI-05 | `show` missing month → friendly stderr + exit 0 (D-07) | unit | `pytest tests/cli/test_show.py::test_show_missing_month` | ❌ Wave 0 |
| CLI-05 | Renderer detection: glow → bat → raw fallback | unit (mock `shutil.which`) | `pytest tests/cli/test_show.py::test_renderer_detection` | ❌ Wave 0 |
| CLI-05 | Renderer subprocess receives md via stdin | unit (mock `subprocess.run`) | `pytest tests/cli/test_show.py::test_renderer_invocation` | ❌ Wave 0 |
| DEPLOY-02 | Install script registers exactly 2 tasks under `\WorkJournal\` | install-script self-check | `Get-ScheduledTask -TaskPath '\WorkJournal\'` returns 2 (run as the install script's final step) | ❌ Wave 0 (script itself) |
| DEPLOY-02 | Uninstall removes both tasks + folder | manual UAT | After `uninstall.ps1`, `Get-ScheduledTask -TaskPath '\WorkJournal\'` returns nothing | manual |
| DEPLOY-03 | Daily task fires at next wake when laptop was asleep | manual UAT (overnight) | Sleep laptop before 5:30pm → wake next morning → check `Get-ScheduledTaskInfo -TaskPath '\WorkJournal\' -TaskName Daily` LastRunTime | manual |
| DEPLOY-03 | Daily task runs as user, not SYSTEM | install-script self-check | Assert `(Get-ScheduledTask -TaskPath '\WorkJournal\' -TaskName Daily).Principal.UserId -eq "$env:USERDOMAIN\$env:USERNAME"` | ❌ Wave 0 (script itself) |
| DEPLOY-04 | README documents bootstrap + uninstall | doc review | Manual readthrough | manual |

### Sampling Rate
- **Per task commit:** `pytest tests/cli/test_show.py -x`
- **Per wave merge:** `pytest -x` (full suite)
- **Phase gate:** Full suite green + Mihir runs `install.ps1` end-to-end on his laptop, verifies both tasks present in `taskschd.msc`, runs `Start-ScheduledTask -TaskPath '\WorkJournal\' -TaskName Daily` manually to fire-test, then waits for the actual 5:30pm trigger the same day or next.

### Wave 0 Gaps
- [ ] `tests/cli/test_show.py` — covers CLI-05 (5 tests above)
- [ ] `tests/conftest.py` — already exists from Phase 1; add fixture `tmp_onedrive_root` if not present
- [ ] PowerShell scripts (`install.ps1`, `uninstall.ps1`, `run-daily.ps1`, `run-heartbeat.ps1`) — **manual UAT only in v1**, no Pester. The scripts ARE small enough (each <100 lines) that visual review + a single end-to-end install run is sufficient verification for a single-user tool. Defer Pester to v2 if maintenance burden grows.

### Manual UAT Plan (post-install)
1. Run `.\scripts\install.ps1`. Expect: doctor green, dry-run prints today's summary, BurntToast installs, 2 tasks registered. Print of next-run times.
2. `taskschd.msc` → navigate to `\WorkJournal\` → confirm Daily + Heartbeat present, principal=Mihir's account, settings show "Wake the computer to run this task" + "Run task as soon as possible after a scheduled start is missed".
3. Right-click Daily → Run. Expect: opens a brief PowerShell window, then closes; `work-journal show` shows today's entry.
4. Manually run `& "$repoRoot\scripts\run-heartbeat.ps1"` (simulating Thursday 5:30pm). Since `last_successful_run_utc` was just updated by step 3, expect `$LASTEXITCODE` = 0, no toast.
5. Edit `state.json` to set `last_successful_run_utc` to 8 days ago, re-run heartbeat wrapper. Expect: `$LASTEXITCODE` = 3, BurntToast notification appears.
6. `.\scripts\uninstall.ps1`. Expect: both tasks removed, `\WorkJournal\` folder gone, state/journal/logs/BurntToast UNTOUCHED. `work-journal show` still works.

## Pitfalls & Landmines

1. **Task Scheduler stripped PATH** (canonical, see §2). Mitigation: D-03's wrapper PATH munging.
2. **PSGallery first-run trust prompt** blocks non-interactive install. Mitigation: `Set-PSRepository PSGallery -InstallationPolicy Trusted` BEFORE `Install-Module` in the install script.
3. **NuGet provider bootstrap prompt** on fresh PS 5.1. Mitigation: explicit `Install-PackageProvider -Name NuGet -Force -Scope CurrentUser` first.
4. **`-LogonType Interactive` means task does not fire when user is logged out**. This is acceptable per CONTEXT (laptop is logged in during weekday evenings) and is the only way to keep BurntToast working. **README must explicitly call out** that the task will not fire if Mihir is signed out — and `StartWhenAvailable` will catch it on next sign-in. (No corp policy issue since Interactive needs no stored credential.)
5. **OneDrive sync race on monthly file** during `show` while a parallel `run` is writing. Phase 1's writer uses an `.lock` sibling file via `msvcrt.locking`; `show` is read-only and uses `read_text` — at worst it gets a slightly-pre-write snapshot. Acceptable; not worth a reader-lock complication. Document: "if you `show` while a run is in progress, you may not see the very newest entry — re-run after a moment."
6. **`copilot.exe` location varies** by install method (npm-global vs winget vs official installer). Mitigation: `Get-Command copilot` resolution at install time + persisted absolute path in wrapper. Re-run install if Copilot CLI is reinstalled to a different location.
7. **BurntToast toast attributes to "Windows PowerShell"** in v1 (no custom AppId / Start Menu shortcut). This is cosmetic; planner decides whether to invest in custom AppId registration (out of scope per CONTEXT defaults).
8. **`-Force` on `Register-ScheduledTask` overwrites silently.** This is the desired idempotency behavior, but means an install bug could overwrite a hand-edited task without warning. Mitigation: install script logs "Replacing existing task: ..." when `Get-ScheduledTask -TaskPath '\WorkJournal\' -TaskName <name> -ErrorAction SilentlyContinue` returns non-null before the `-Force` registration.
9. **Empty `\WorkJournal\` folder removal:** `Unregister-ScheduledTask` deletes a task; the empty parent folder needs explicit removal via `[Microsoft.Win32.TaskScheduler.TaskService]` COM API or the `schtasks.exe /delete /tn '\WorkJournal\'` (with no task name + folder path is supported on recent Windows, but quirky). Pragmatic choice: leave the empty folder. It's harmless. README documents that uninstall leaves the folder; user can delete it manually via `taskschd.msc` if desired. (Updates D-04: planner can choose folder-cleanup attempt or document leave-behind.)
10. **`Start-Transcript` interaction with concurrent runs:** if two scheduled-task instances ever overlap, both transcripts try to open the same log file → second fails. `MultipleInstances IgnoreNew` in settings prevents this for the daily task. Heartbeat is weekly so no overlap risk.
11. **`work-journal heartbeat` exits 3 only when stale.** If `state.json` is missing or unreadable, it raises `StateSchemaMismatch` → exit 1, NOT 3. Wrapper's `if ($rc -eq 3)` correctly does not toast on a different failure (which would be a doctor problem, not a stale-journal problem) — but Mihir won't see the failure either. Acceptable: Phase 1 notify ladder still fires Event Log + Teams DM rung on heartbeat-process failures.

## Open Questions for Planner

1. **Folder cleanup on uninstall** (pitfall 9 above): leave `\WorkJournal\` folder behind, or attempt removal? **Recommendation:** leave it; document in README. Folder removal via PowerShell is fragile; harmless to leave.
2. **`Start-Transcript` location and rotation** (CONTEXT discretion): recommend `%LOCALAPPDATA%\work-journal\logs\scheduler\daily-YYYY-MM-DD.log`, 14-day retention via wrapper-side `Get-ChildItem | Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-14) } | Remove-Item`. Heartbeat scheduler-log is low-volume (weekly) — same retention is fine.
3. **Wrapper template substitution** (§8): use `{{COPILOT_DIR}}` / `{{REPO_ROOT}}` placeholders + `-replace` rendering (recommended), or generate the entire wrapper from scratch via here-string (also viable). Recommend the template approach so wrappers are diffable + reviewable in PRs.
4. **`work-journal bootstrap` re-run when chatId already cached:** is it a no-op or does it re-resolve? From `bootstrap.py`, it re-resolves and re-saves — safe but wastes a Graph call. Install script can skip the bootstrap step if `state.json.notes_to_self_chat_id` is already populated. Minor optimization; planner picks.

## Sources

### Primary (HIGH confidence)
- [Microsoft Learn — Register-ScheduledTask](https://learn.microsoft.com/en-us/powershell/module/scheduledtasks/register-scheduledtask?view=windowsserver2025-ps) — verified parameter signature, `-TaskPath` folder auto-creation, `-Force` overwrite behavior
- [Microsoft Learn — New-ScheduledTaskSettingsSet](https://learn.microsoft.com/en-us/powershell/module/scheduledtasks/new-scheduledtasksettingsset?view=windowsserver2025-ps) — verified `-StartWhenAvailable`, `-WakeToRun`, `-AllowStartIfOnBatteries`, `-DontStopIfGoingOnBatteries`, `-ExecutionTimeLimit`, `-MultipleInstances`
- [Microsoft Learn — New-ScheduledTaskPrincipal](https://learn.microsoft.com/en-us/powershell/module/scheduledtasks/new-scheduledtaskprincipal?view=windowsserver2025-ps) — verified `-LogonType` enum (Interactive / S4U / Password / etc), `-RunLevel` (Limited / Highest), `-UserId`
- [BurntToast README](https://github.com/Windos/BurntToast) — verified install command, Win10+ support, PS 5.1 + 7+ compatibility
- `src/work_journal/cli/doctor.py` (read at research time) — verified JSON schema for D-01
- `src/work_journal/cli/heartbeat.py` (read) — verified exit code 3 for D-08
- `src/work_journal/cli/bootstrap.py` (read) — verified D-02 detection signal interpretation
- `src/work_journal/cli/__init__.py` (read) — verified exit code constants, UTF-8 stdout reconfigure
- `src/work_journal/journal/onedrive.py` + `journal/writer.py` (read) — verified file path conventions for §4

### Tertiary (LOW — mitigated by code-level workarounds)
- Task Scheduler stripped-PATH details (§2) — widely-known but not formally documented; mitigation (D-03 wrapper) is robust regardless.
- BurntToast `-Text` array semantics (§3) — verified by community usage but not in fetched README; planner re-verifies via `Get-Help` post-install.

## RESEARCH COMPLETE
