# Phase 5: deployment-polish - Pattern Map

**Mapped:** 2026-05-15
**Files analyzed:** 9 (5 PowerShell new, 1 Python new, 1 Python modified, 1 test new, 1 doc rewrite)
**Analogs found:** 5 / 9 in-repo + 4 / 9 from RESEARCH.md (PowerShell — no in-repo precedent)

## File Classification

| New/Modified File | Role | Data Flow | Closest Analog | Match Quality |
|-------------------|------|-----------|----------------|---------------|
| `scripts/install.ps1` | install-script | orchestration / subprocess | RESEARCH.md §1, §3, §8 (no in-repo PS) | research-only |
| `scripts/uninstall.ps1` | uninstall-script | system-state mutation | RESEARCH.md §1 + Pitfall 9 | research-only |
| `scripts/run-daily.ps1` | task-wrapper | subprocess passthrough | RESEARCH.md §9 template | research-only |
| `scripts/run-heartbeat.ps1` | task-wrapper | subprocess + exit-code branch + toast | RESEARCH.md §9 (full template) | research-only |
| `scripts/_activate.ps1` | shared helper (optional) | venv activation + PATH munge | RESEARCH.md §2 + §9 | research-only |
| `src/work_journal/cli/show.py` | CLI subcommand module | read-only file → stdout/subprocess | `src/work_journal/cli/dry_run.py` + `src/work_journal/cli/run.py` | exact (role + flow) |
| `src/work_journal/cli/__init__.py` | CLI composition root | argparse dispatch | self (modified — pattern is in-file) | exact |
| `tests/cli/test_show.py` | pytest module | unit + capsys + monkeypatch | `tests/phase3/test_dry_run_cli.py` + `tests/sources/test_fetch_cli.py` | exact |
| `README.md` | doc | n/a | RESEARCH.md §7 + `.planning/PROJECT.md` voice | research-only |

## Pattern Assignments

### `src/work_journal/cli/show.py` (CLI subcommand, read-only file → stdout)

**Analog:** `src/work_journal/cli/dry_run.py` (closest — also a read-only command that writes only to stdout/stderr) + `src/work_journal/cli/run.py` (lighter `cmd_run` shape).

**Module docstring + imports pattern** (`dry_run.py` lines 1-38):
```python
"""`work-journal show [YYYY-MM]` -- monthly journal viewer (CLI-05).

Reads <OneDrive>/work-journal/YYYY/MM.md and emits to stdout. Auto-detects
glow/bat for pretty rendering; falls back to raw markdown.

Exit codes:
  0  found and printed (or month missing — friendly stderr per D-07)
  1  config error / OneDrive unresolved / renderer subprocess failed
  2  AuthExpired (n/a here — no auth path; reserved for top-level handler)
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from datetime import datetime

from work_journal.config import Config, ConfigError, load_dotenv_if_present
from work_journal.exceptions import OneDriveOffline
from work_journal.journal.onedrive import month_path, resolve_onedrive_root
from work_journal.obs import get_logger

log = get_logger(__name__)
```

**Config + tz resolution pattern** (copy from `dry_run.py` lines 47-67):
```python
env = load_dotenv_if_present()
try:
    cfg = Config.from_env(env=env)
except ConfigError as e:
    print(f"ERROR: config -- {e}", file=sys.stderr)
    return 1
# tz: cfg.local_tz is the source of truth (Phase 4 D-05/D-06 invariant).
local_tz = cfg.local_tz
```

**Default-month-from-now pattern** (new — derived from `cfg.local_tz` per CONTEXT D-06):
```python
if month_arg is None:
    now_local = datetime.now(local_tz)
    year, month = now_local.year, now_local.month
else:
    # Strict YYYY-MM parse; ValueError → exit 1 with stderr (mirror dry_run pattern)
    try:
        parts = month_arg.split("-")
        if len(parts) != 2 or len(parts[0]) != 4 or len(parts[1]) != 2:
            raise ValueError(f"expected YYYY-MM, got {month_arg!r}")
        year, month = int(parts[0]), int(parts[1])
    except ValueError as e:
        print(f"ERROR: invalid month {month_arg!r} -- {e}", file=sys.stderr)
        return 1
```

**OneDrive path resolution + missing-month friendly stderr** (D-07; uses helpers from `journal/onedrive.py`):
```python
try:
    root = resolve_onedrive_root()
except OneDriveOffline as e:
    print(f"ERROR: {e}", file=sys.stderr)
    return 1
mp = month_path(root, year, month)
if not mp.exists():
    print(f"No journal for {year:04d}-{month:02d} at {mp}", file=sys.stderr)
    log.info("show.month_missing", year=year, month=month, path=str(mp))
    return 0  # D-07: friendly, exit 0
```

**Renderer detection + subprocess pattern** (RESEARCH §4 — copy verbatim, adapted):
```python
md_text = mp.read_text(encoding="utf-8")
renderer = shutil.which("glow") or shutil.which("bat")
if renderer:
    is_bat = renderer.lower().endswith(("bat", "bat.exe"))
    cmd = [renderer, "-l", "md", "-"] if is_bat else [renderer, "-"]
    log.info("show.renderer_detected", renderer=renderer)
    # NO capture_output — let stdout/stderr inherit so glow/bat see TTY.
    result = subprocess.run(cmd, input=md_text, text=True, encoding="utf-8")
    return result.returncode
log.info("show.fallback_raw")
sys.stdout.write(md_text)
return 0
```

**Logging idiom** (Phase 1+ established convention, copy from `run.py` lines 60-69):
```python
log.info("show.invoked", run_id=run_id, year=year, month=month, path=str(mp))
```

---

### `src/work_journal/cli/__init__.py` (CLI composition root, modified)

**Analog:** self — the existing `dry-run` and `run` registrations (lines 103-128 / 186-197) ARE the pattern.

**Subparser registration pattern** (mirror lines 103-118 — `dry-run` is closest because both take an optional/positional date-shaped argument):
```python
sh = sub.add_parser(
    "show",
    help="Print a monthly journal file to stdout (defaults to current month).",
)
sh.add_argument(
    "month",
    nargs="?",
    default=None,
    help="YYYY-MM -- the month to print (defaults to current local-tz month per CLI-05/D-06)",
)
```

**Dispatch + lazy import pattern** (mirror lines 186-193):
```python
if args.cmd == "show":
    from work_journal.cli.show import cmd_show

    return cmd_show(
        run_id=run_id,
        month_arg=args.month,
    )
```

**Note:** `show` is NOT in `INTERACTIVE_SUBCOMMANDS` (line 23) — it's headless-safe (no prompts), but it DOES go to a real terminal interactively. Logging mode follows the headless default; no change needed.

---

### `tests/cli/test_show.py` (pytest module, unit + capsys + monkeypatch)

**Analog:** `tests/phase3/test_dry_run_cli.py` (exact match — same shape: `main([...])` invocation + `capsys` + `monkeypatch.setenv` + `monkeypatch.setattr`) and `tests/sources/test_fetch_cli.py` (env-stub pattern).

**Note on test path:** existing CLI tests live in `tests/phase3/test_dry_run_cli.py` (phase-scoped subdir) and `tests/test_cli.py` (root). CONTEXT specifies `tests/cli/test_show.py` — planner will need to create the `tests/cli/` directory and an `__init__.py`. The test SHAPE comes from the analogs.

**Env minimum + chdir pattern** (copy `_set_min_env` from `test_dry_run_cli.py` lines 24-29):
```python
def _set_min_env(monkeypatch, tmp_path):
    monkeypatch.setenv("WORK_JOURNAL_ADO_ORG", "myorg")
    monkeypatch.chdir(tmp_path)  # avoid stray .env at repo root
```

**Main-invocation + capsys pattern** (copy from `test_dry_run_cli.py` lines 63-67):
```python
def test_show_missing_month_friendly_stderr_exit_zero(tmp_path, monkeypatch, capsys):
    from work_journal.cli import main
    _set_min_env(monkeypatch, tmp_path)
    monkeypatch.setenv("OneDriveCommercial", str(tmp_path))  # OneDrive root → tmp
    rc = main(["show", "2026-01"])  # tmp_path/work-journal/2026/01.md does not exist
    assert rc == 0
    err = capsys.readouterr().err
    assert "No journal for 2026-01" in err
```

**Help/argparse smoke test** (copy from `test_dry_run_cli.py` lines 86-93):
```python
def test_show_help_prints(capsys):
    from work_journal.cli import main
    with pytest.raises(SystemExit) as excinfo:
        main(["show", "--help"])
    assert excinfo.value.code == 0
    out = capsys.readouterr().out
    assert "month" in out.lower()
```

**Renderer-detection mock pattern** (new — combine `monkeypatch.setattr` + `shutil.which` stub):
```python
def test_renderer_detection_glow_then_bat_then_raw(tmp_path, monkeypatch, capsys):
    from work_journal.cli import main
    from work_journal.cli import show as show_mod
    _set_min_env(monkeypatch, tmp_path)
    # Seed file
    monkeypatch.setenv("OneDriveCommercial", str(tmp_path))
    journal = tmp_path / "work-journal" / "2026" / "05.md"
    journal.parent.mkdir(parents=True)
    journal.write_text("# May 2026\n\n## 2026-05-08\n\n- did a thing\n", encoding="utf-8")
    # Force no renderer
    monkeypatch.setattr(show_mod.shutil, "which", lambda name: None)
    rc = main(["show", "2026-05"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "did a thing" in out
```

**Subprocess invocation assertion** (use `monkeypatch.setattr(show_mod.subprocess, "run", spy)` — analog: `test_dry_run_cli.py` lines 56-61 patches `run_copilot` on the bound module name).

---

### `scripts/run-daily.ps1` (task-wrapper, subprocess passthrough)

**Analog:** **No in-repo precedent.** Pattern source = RESEARCH.md §9 (heartbeat template, simplified).

**Required structure** (RESEARCH §2 + §9):
```powershell
$ErrorActionPreference = 'Stop'
$repoRoot = '{{REPO_ROOT}}'           # rendered at install time (RESEARCH §8)
$copilotDir = '{{COPILOT_DIR}}'        # rendered at install time

# D-03: prepend Copilot CLI dir because Task Scheduler ships stripped PATH.
$env:PATH = "$copilotDir;$env:PATH"

# Optional Start-Transcript per CONTEXT discretion (RESEARCH §1 + Open Q 2):
# $logDir = Join-Path $env:LOCALAPPDATA 'work-journal\logs\scheduler'
# New-Item -ItemType Directory -Force -Path $logDir | Out-Null
# Start-Transcript -Path (Join-Path $logDir "daily-$(Get-Date -Format yyyy-MM-dd).log") -Append

& "$repoRoot\.venv\Scripts\python.exe" -m work_journal run
$rc = $LASTEXITCODE

# Stop-Transcript  # if Start-Transcript above
exit $rc
```

**Idiom notes:**
- `python.exe -m work_journal run` (NOT `work-journal.exe run`) per RESEARCH §9 — skips entry-point shim, exit-code propagation guaranteed.
- `exit $rc` (NOT `exit 0`) so Task Scheduler's "Last Run Result" reflects the real status.
- `$ErrorActionPreference = 'Stop'` — broken venv path → fast non-zero exit.

---

### `scripts/run-heartbeat.ps1` (task-wrapper, subprocess + exit-code branch + toast)

**Analog:** **No in-repo precedent.** Pattern source = RESEARCH.md §9 (full template, copy verbatim with `{{...}}` substitution at install).

**Required structure** (D-08 + RESEARCH §9):
```powershell
$ErrorActionPreference = 'Stop'
$repoRoot = '{{REPO_ROOT}}'
$copilotDir = '{{COPILOT_DIR}}'
$env:PATH = "$copilotDir;$env:PATH"

& "$repoRoot\.venv\Scripts\python.exe" -m work_journal heartbeat
$rc = $LASTEXITCODE

if ($rc -eq 3) {
    # EXIT_HEARTBEAT_STALE — emit BurntToast (D-08).
    try {
        $statePath = Join-Path $env:LOCALAPPDATA 'work-journal\state.json'
        $lastRun = (Get-Content $statePath -Raw | ConvertFrom-Json).last_successful_run_utc
    } catch { $lastRun = '<unknown>' }
    try {
        Import-Module BurntToast -ErrorAction Stop
        New-BurntToastNotification `
            -Text 'Work Journal stale', "Last run: $lastRun. Run ``work-journal run`` or check ``work-journal doctor``."
    } catch {
        Write-Warning "BurntToast not available: $_"
    }
}

exit $rc
```

**Idiom notes:**
- Exit-code 3 is the contract from `cli/__init__.py` line 21 (`EXIT_HEARTBEAT_STALE`) and `cli/heartbeat.py` (delegates to `notify.ladder.heartbeat_check`).
- BurntToast import is `try`/`catch`-wrapped — toast is additive, NOT load-bearing (Event Log + Teams DM still fire from Phase 1).
- `exit $rc` — preserves Task Scheduler "Last Run Result = 0x3" visual surface.

---

### `scripts/install.ps1` (install-script, orchestration + subprocess)

**Analog:** **No in-repo precedent.** Pattern source = RESEARCH.md §1, §3, §8 (full task-registration block + idempotency sequence).

**Sequence skeleton** (RESEARCH §8 — 11 ordered steps):
```powershell
$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path "$PSScriptRoot\..").Path

# 1. venv check
if (-not (Test-Path "$repoRoot\.venv\Scripts\python.exe")) {
    throw "venv missing at $repoRoot\.venv. Run: python -m venv .venv; .\.venv\Scripts\Activate.ps1; pip install -e ."
}

# 2. work-journal entrypoint check
& "$repoRoot\.venv\Scripts\python.exe" -m work_journal --version | Out-Null
if ($LASTEXITCODE -ne 0) { throw "work-journal CLI not installed (pip install -e .)" }

# 3. Trust PSGallery + bootstrap NuGet (RESEARCH §3 — silent if already done)
Set-PSRepository -Name PSGallery -InstallationPolicy Trusted
Install-PackageProvider -Name NuGet -MinimumVersion 2.8.5.201 -Force -Scope CurrentUser | Out-Null

# 4. BurntToast install (D-10 hard dep)
Install-Module -Name BurntToast -Scope CurrentUser -Force -AcceptLicense

# 5. Doctor pre-check (D-01) + bootstrap routing (D-02)
$doctorJson = & "$repoRoot\.venv\Scripts\python.exe" -m work_journal doctor --json | ConvertFrom-Json
if (-not $doctorJson.healthy) {
    $tokenFail = $doctorJson.checks | Where-Object { $_.check -eq 'token_cache' -and $_.status -eq 'fail' }
    if ($tokenFail) {
        Write-Host "Token cache not found -- running bootstrap..."
        & "$repoRoot\.venv\Scripts\python.exe" -m work_journal bootstrap
        if ($LASTEXITCODE -ne 0) { throw "bootstrap failed; aborting install." }
        # re-run doctor; abort if still unhealthy
        $doctorJson = & "$repoRoot\.venv\Scripts\python.exe" -m work_journal doctor --json | ConvertFrom-Json
        if (-not $doctorJson.healthy) { throw "doctor still unhealthy after bootstrap; see details above." }
    } else {
        throw "doctor unhealthy: $($doctorJson.checks | Where-Object {$_.status -eq 'fail'} | ConvertTo-Json -Compress)"
    }
}

# 6. Smoke test (D-01)
$today = Get-Date -Format 'yyyy-MM-dd'
& "$repoRoot\.venv\Scripts\python.exe" -m work_journal dry-run --date $today
if ($LASTEXITCODE -ne 0) { throw "dry-run smoke test failed; aborting install." }

# 7. Resolve copilot.exe directory (RESEARCH §2 — load-bearing for D-03)
$copilotPath = (Get-Command copilot -ErrorAction Stop).Source
$copilotDir = Split-Path -Parent $copilotPath

# 8. Render wrappers from templates (RESEARCH §8)
foreach ($name in @('run-daily', 'run-heartbeat')) {
    $tpl = "$repoRoot\scripts\$name.ps1.template"
    $out = "$repoRoot\scripts\$name.ps1"
    (Get-Content $tpl -Raw) `
        -replace '\{\{REPO_ROOT\}\}', $repoRoot `
        -replace '\{\{COPILOT_DIR\}\}', $copilotDir `
        | Set-Content -Path $out -Encoding UTF8
}

# 9-10. Register tasks (RESEARCH §1)
# ... see RESEARCH §1 verbatim block for $action/$trigger/$settings/$principal + Register-ScheduledTask -Force
```

**Verbatim task-registration block** (copy from RESEARCH §1 lines 38-69 — `$action`/`$trigger`/`$settings`/`$principal` + `Register-ScheduledTask -TaskPath '\WorkJournal\' -TaskName 'Daily' -Force`).

**Heartbeat trigger variant** (D-09 — Thursday 5:30pm):
```powershell
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Thursday -At 5:30PM
```

---

### `scripts/uninstall.ps1` (uninstall-script, system-state mutation)

**Analog:** **No in-repo precedent.** Pattern source = RESEARCH.md §1 (Pitfall 9 documents the bare-task-removal contract from D-11).

**Required structure**:
```powershell
$ErrorActionPreference = 'Continue'  # uninstall is no-op-on-already-gone (D-11)

foreach ($name in @('Daily', 'Heartbeat')) {
    $existing = Get-ScheduledTask -TaskPath '\WorkJournal\' -TaskName $name -ErrorAction SilentlyContinue
    if ($existing) {
        Unregister-ScheduledTask -TaskPath '\WorkJournal\' -TaskName $name -Confirm:$false
        Write-Host "Removed: \WorkJournal\$name"
    } else {
        Write-Host "Already gone: \WorkJournal\$name"
    }
}

# Folder cleanup: per Pitfall 9, leave the empty \WorkJournal\ folder behind
# (removal via PowerShell is fragile; harmless to leave). README documents.

Write-Host "Uninstall complete. State, token cache, logs, OneDrive journal, and BurntToast UNTOUCHED (D-11/D-12)."
Write-Host "Manual cleanup steps documented in README."
```

**Idiom notes:**
- `$ErrorActionPreference = 'Continue'` (NOT `Stop`) — uninstall is best-effort.
- D-11/D-12: NEVER touch `state.json`, token cache, `%LOCALAPPDATA%\work-journal\logs\`, OneDrive folder, BurntToast.

---

### `scripts/_activate.ps1` (shared helper, optional per CONTEXT discretion)

**Analog:** **No in-repo precedent.** Per CONTEXT "Claude's Discretion": "lean toward shared helper for DRY; planner picks based on how much logic ends up shared."

**Recommendation:** Given the wrappers share only ~3 lines (PATH munge + ErrorActionPreference), **inline in each wrapper** rather than dot-source. Re-evaluate if `Start-Transcript` adds 5+ shared lines.

If created, structure:
```powershell
# scripts\_activate.ps1 -- dot-sourced by run-daily.ps1 / run-heartbeat.ps1.
# Expects $repoRoot and $copilotDir set in caller scope.
$ErrorActionPreference = 'Stop'
$env:PATH = "$copilotDir;$env:PATH"
```

---

### `README.md` (doc rewrite)

**Analog:** Currently 1 line; pattern source = RESEARCH.md §7 outline + `.planning/PROJECT.md` voice.

**Section ordering** (RESEARCH §7, locked by D-04):
1. What this is (2-3 sentences from `PROJECT.md` opening)
2. Prerequisites (Python 3.12+, `az` CLI signed in, GitHub Copilot CLI, OneDrive for Business, PowerShell 5.1+)
3. First-time setup (`git clone`, venv, `pip install -e .`, `.\scripts\install.ps1`)
4. Daily use (auto-fires 5:30pm; manual `work-journal show`/`doctor`/`dry-run`)
5. Optional ergonomics (`winget install charmbracelet.glow`, `winget install sharkdp.bat`)
6. Troubleshooting (auth expired, OneDrive missing, copilot missing, BurntToast install, task didn't fire, toast didn't show)
7. Uninstall (`.\scripts\uninstall.ps1` + manual cleanup with **"this is your journal — back up first"** warning per D-11)

**Voice:** terse, declarative, no marketing, no emoji (RESEARCH §7 "single-user tool; the README is for Mihir + future-Mihir, not for OSS attraction").

---

## Shared Patterns

### Module docstring + exit-code map

**Source:** every existing `cli/*.py` module (e.g., `cli/run.py` lines 1-22, `cli/dry_run.py` lines 1-16).
**Apply to:** `cli/show.py`.
**Idiom:** module docstring opens with the CLI surface (`` `work-journal show [YYYY-MM]` -- ... ``), then a fenced "Exit codes:" block.

### Config loading

**Source:** `cli/run.py` lines 38-46, `cli/dry_run.py` lines 47-53.
**Apply to:** `cli/show.py`.
```python
env = load_dotenv_if_present()
try:
    cfg = Config.from_env(env=env)
except ConfigError as e:
    print(f"ERROR: config -- {e}", file=sys.stderr)
    return 1
```

### Structured logging with `event=` namespaces

**Source:** Phase 1 convention — `obs.get_logger(__name__)` + `log.info("namespace.event_name", **kwargs)`. See `cli/run.py` lines 60-69.
**Apply to:** `cli/show.py` — events: `show.invoked`, `show.month_missing`, `show.renderer_detected`, `show.fallback_raw`.

### Argparse subparser registration + lazy dispatch

**Source:** `cli/__init__.py` lines 103-128 (`dry-run` registration) + lines 186-193 (dispatch).
**Apply to:** `cli/__init__.py` (new `show` subparser + dispatch branch).

### Pytest CLI test scaffolding

**Source:** `tests/phase3/test_dry_run_cli.py` (esp. `_set_min_env` helper, `main([...])` invocation, `capsys`).
**Apply to:** `tests/cli/test_show.py`.

### PowerShell wrapper template substitution

**Source:** RESEARCH.md §8 — `{{REPO_ROOT}}` / `{{COPILOT_DIR}}` placeholders rendered by `install.ps1` via `(Get-Content $tpl) -replace ...`.
**Apply to:** `scripts/run-daily.ps1` + `scripts/run-heartbeat.ps1` (checked-in as `.template` files; rendered at install time).

### Task-Scheduler cmdlet block

**Source:** RESEARCH.md §1 (`$action`/`$trigger`/`$settings`/`$principal` + `Register-ScheduledTask -Force`).
**Apply to:** `scripts/install.ps1` (used twice — Daily + Heartbeat with different `$trigger`).

## No Analog Found

| File | Role | Reason |
|------|------|--------|
| `scripts/install.ps1` | install-script | No PowerShell scripts exist in repo. Pattern is RESEARCH.md §1 + §3 + §8. |
| `scripts/uninstall.ps1` | uninstall-script | Same. Pattern is RESEARCH.md §1 + Pitfall 9. |
| `scripts/run-daily.ps1` | task-wrapper | Same. Pattern is RESEARCH.md §9 (simplified). |
| `scripts/run-heartbeat.ps1` | task-wrapper | Same. Pattern is RESEARCH.md §9 (full template). |
| `scripts/_activate.ps1` | shared helper | Same; AND optional per CONTEXT discretion. Recommend inline-in-wrappers unless Start-Transcript expands shared logic. |
| `README.md` | doc | Existing 1-line stub has no pattern. Voice from `.planning/PROJECT.md`; structure from RESEARCH.md §7. |

## Metadata

**Analog search scope:**
- `src/work_journal/cli/**/*.py` (7 files)
- `tests/**/*.py` (32 files; focused on `tests/phase3/test_dry_run_cli.py` + `tests/sources/test_fetch_cli.py`)
- `scripts/**/*` (does not exist) and `**/*.ps1` (only `.venv/Scripts/activate.ps1`, irrelevant — generated venv shim, not a project pattern)

**Files scanned:** 9 in-repo files read end-to-end (cli/__init__.py, cli/run.py, cli/dry_run.py, cli/heartbeat.py, cli/doctor.py [60 lines], journal/onedrive.py, tests/phase3/test_dry_run_cli.py, tests/sources/test_fetch_cli.py [80 lines], README.md [1 line]).

**Pattern extraction date:** 2026-05-15

## PATTERN MAPPING COMPLETE
