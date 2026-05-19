# Phase 8: Scheduler Registration Subcommand - Pattern Map

**Mapped:** 2026-05-19
**Files analyzed:** 12 new/modified files
**Analogs found:** 12/12

## File Classification

| New/Modified File | Role | Data Flow | Closest Analog | Match Quality |
|-------------------|------|-----------|----------------|---------------|
| `src/work_journal/cli/install_schedule.py` | CLI module | request-response (pre-flight → render → subprocess → assert) | `src/work_journal/cli/init.py` + `src/work_journal/cli/bootstrap.py` | exact (combines both) |
| `src/work_journal/cli/uninstall_schedule.py` | CLI module | request-response (single subprocess) | `src/work_journal/cli/bootstrap.py` | role-match |
| `src/work_journal/cli/__init__.py` (modify) | composition root | argparse dispatch | self (existing `init` block) | exact |
| `src/work_journal/resources/scripts/install-tasks.ps1` | packaged PS resource | Task Scheduler write | `scripts/install.ps1` lines 158-216, 220-246 | exact (verbatim cmdlet block) |
| `src/work_journal/resources/scripts/uninstall-tasks.ps1` | packaged PS resource | Task Scheduler write | `scripts/uninstall.ps1` lines 16-26 | exact |
| `src/work_journal/resources/scripts/run-daily.ps1.template` (rewrite) | PS template | wrapper render → Task action invocation | existing same file (v1 template) | exact (in-place rewrite) |
| `src/work_journal/resources/scripts/run-heartbeat.ps1.template` (rewrite) | PS template | wrapper render → Task action invocation | existing same file (v1 template) | exact (in-place rewrite) |
| `tests/test_install_schedule.py` | test | mocked subprocess + resource read | `tests/test_cli.py::test_bootstrap_command_dispatch` + `tests/test_resources.py` | role-match |
| `tests/test_uninstall_schedule.py` | test | mocked subprocess | `tests/test_cli.py::test_bootstrap_command_dispatch` | role-match |
| `tests/test_resources_packaging.py` | test | importlib.resources read | `tests/test_resources.py` | exact |
| `scripts/tests/install-tasks.Tests.ps1` | Pester smoke test | static text assertions | `scripts/tests/Wrappers.Tests.ps1` + `Uninstall.Tests.ps1` | exact |
| `scripts/install.ps1` + `scripts/uninstall.ps1` (delete) | n/a | n/a | n/a | deletion only |

## Pattern Assignments

### `src/work_journal/cli/install_schedule.py` (CLI module, request-response pipeline)

**Primary analog:** `src/work_journal/cli/init.py`
**Secondary analog (subprocess pattern):** `src/work_journal/cli/bootstrap.py`

**Imports pattern** (mirror `init.py` lines 27-47):
```python
from __future__ import annotations

import argparse
import importlib.resources
import os
import shutil
import subprocess
from pathlib import Path

import platformdirs

from work_journal.config import Config
from work_journal.exceptions import WorkJournalError
from work_journal.obs import get_logger

log = get_logger(__name__)

_SCRIPTS_PKG = "work_journal.resources.scripts"
```

**Atomic template render** (copy from `init.py` lines 164-197 + `state/store.py` lines 78-88; simplified — no validation gate needed for PS wrappers):
```python
# Source: src/work_journal/state/store.py:78-88 + src/work_journal/cli/init.py:164-197
def _render_template(template_name: str, dest: Path, subs: dict[str, str]) -> None:
    body = (
        importlib.resources.files(_SCRIPTS_PKG)
        .joinpath(template_name)
        .read_text(encoding="utf-8")
    )
    for key, val in subs.items():
        body = body.replace("{{" + key + "}}", val)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(f"{dest.name}.tmp.{os.getpid()}")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(body)
        f.flush()
        os.fsync(f.fileno())
    os.replace(str(tmp), str(dest))
```

**platformdirs scripts_dir resolution** (mirror `state/store.py` lines 16-26):
```python
# Source: src/work_journal/state/store.py:16-26 — appauthor=False is load-bearing
def _scripts_dir() -> Path:
    return Path(
        platformdirs.user_data_dir("work-journal", appauthor=False)
    ) / "scripts"
```

**Pre-flight + WorkJournalError pattern** (mirror `init.py` lines 60-66 for the subclass shape; reuse `WorkJournalError` directly per CONTEXT D-D2):
```python
# Source: cli/init.py:60-66 (WizardAborted subclass shape) — but D-D2 says
# reuse WorkJournalError directly; only subclass if a new remediation surface
# is needed. Default: plain WorkJournalError with a remediation in the message.
wj_exe = shutil.which("work-journal")
if wj_exe is None:
    raise WorkJournalError(
        "work-journal binary not on PATH — re-run after `pipx install ./wheel`"
    )
copilot_exe = shutil.which("copilot")
if copilot_exe is None:
    raise WorkJournalError(
        "copilot.exe not on PATH — install GitHub Copilot CLI: "
        "`winget install GitHub.cli` + extension"
    )
```

**Subprocess shell-out pattern** (mirror `bootstrap.py` lines 39-44 shape; adapt for `powershell.exe` per RESEARCH Pattern 3):
```python
# Source: cli/bootstrap.py:39-44 (subprocess shape) + RESEARCH §Code Examples Pattern 3
def _ps_invoke(script_path: Path, args: list[str]) -> str:
    proc = subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
         "-File", str(script_path), *args],
        capture_output=True, encoding="utf-8", check=False,
    )
    if proc.returncode != 0:
        raise WorkJournalError(
            f"PowerShell script {script_path.name} exited {proc.returncode}: "
            f"{proc.stderr.strip() or proc.stdout.strip()}"
        )
    return proc.stdout
```

**importlib.resources.as_file bridge** (RESEARCH Pitfall 7; new pattern not in existing code — `init.py` uses `.read_text` only, but for `-File <path>` passing to PowerShell we need a real on-disk path):
```python
# Source: RESEARCH §Pitfalls 7 — required because pipx-installed wheels may
# expose resources as Traversable, not Path; `powershell.exe -File` needs a
# real path. init.py only needs read_text() so it never hit this.
with importlib.resources.as_file(
    importlib.resources.files(_SCRIPTS_PKG) / "install-tasks.ps1"
) as install_tasks_ps1:
    _ps_invoke(install_tasks_ps1, ["-TaskName", "Daily", ...])
```

**Argparse subparser registration** (mirror `init.py` lines 591-596 shape — but follow the existing `cli/__init__.py:build_parser` style of inline registration, not the `add_subparser(sub)` helper; the dispatch in `__init__.py` calls a `cmd_install_schedule(run_id)` function):
```python
# Source: cli/__init__.py:64-81 (init block) — Phase 8 mirrors this shape inline
def cmd_install_schedule(run_id: str) -> int:
    log = get_logger(__name__).bind(subcommand="install-schedule")
    log.info("install_schedule.invoked")
    # ... Stage 1-4 from RESEARCH Pattern 1 ...
    return 0
```

**Logging event namespace** (mirror `init.py` lines 47, 334-340 + `bootstrap.py` line 101):
```python
# Source: project convention (init.py:47 + bootstrap.py:101) — module-level log
# with bind(); per-event names use dotted namespace "install_schedule.*"
log = get_logger(__name__)
log.info("install_schedule.preflight_passed", work_journal_exe=wj_exe, copilot_dir=copilot_dir)
log.info("install_schedule.wrappers_rendered", scripts_dir=str(scripts_dir))
log.info("install_schedule.tasks_registered")
log.info("install_schedule.assertion_passed")
```

---

### `src/work_journal/cli/uninstall_schedule.py` (CLI module, single subprocess)

**Primary analog:** `src/work_journal/cli/bootstrap.py` (shape) + `_ps_invoke` from install_schedule (shared)

**Module skeleton** (no pre-flight beyond `Config.load()` is optional — uninstall doesn't need config; just shells the packaged script):
```python
# Source: cli/bootstrap.py shape (top-level cmd_<name>(run_id) function)
def cmd_uninstall_schedule(run_id: str) -> int:
    log = get_logger(__name__).bind(subcommand="uninstall-schedule")
    log.info("uninstall_schedule.invoked")
    with importlib.resources.as_file(
        importlib.resources.files(_SCRIPTS_PKG) / "uninstall-tasks.ps1"
    ) as ps:
        stdout = _ps_invoke(ps, [])
    if "nothing to remove" in stdout:
        log.info("uninstall_schedule.no_tasks")
    else:
        log.info("uninstall_schedule.tasks_removed")
    print(stdout, end="")
    return 0
```

(`_ps_invoke` can be imported from `install_schedule` or duplicated — planner picks. Recommend importing to keep one definition.)

---

### `src/work_journal/cli/__init__.py` (composition root, MODIFY)

**Subparser insertion point** — after the `init` block (lines 64-81), before `heartbeat` (line 83). Mirror the existing flag-free subparser shape used by `bootstrap`/`run`/`heartbeat`:

**Pattern to copy** (`cli/__init__.py` lines 40-43 + lines 145-151):
```python
# Source: cli/__init__.py:40-43 (bootstrap) and :145-151 (run) — bare subparser
sub.add_parser(
    "install-schedule",
    help="Register Daily + Heartbeat Windows Scheduled Tasks under \\WorkJournal\\",
)
sub.add_parser(
    "uninstall-schedule",
    help="Remove Daily + Heartbeat Scheduled Tasks (idempotent; no state touched)",
)
```

**Lazy-import dispatch insertion point** — inside `main()`'s try block, after the `init` branch (lines 210-217), mirror exactly:
```python
# Source: cli/__init__.py:198-217 — lazy import + dispatch shape
if args.cmd == "install-schedule":
    from work_journal.cli.install_schedule import cmd_install_schedule

    return cmd_install_schedule(run_id=run_id)
if args.cmd == "uninstall-schedule":
    from work_journal.cli.uninstall_schedule import cmd_uninstall_schedule

    return cmd_uninstall_schedule(run_id=run_id)
```

**INTERACTIVE_SUBCOMMANDS** (line 23) — do NOT add the new subcommands (per RESEARCH Open Q 3: "they're scriptable"). Leave the frozenset unchanged.

**Error routing** — automatic. `WorkJournalError` raised by `cmd_install_schedule` flows through the existing handler at lines 262-270 (`_safe_notify` + `exit 1`).

---

### `src/work_journal/resources/scripts/install-tasks.ps1` (NEW packaged PS resource)

**Analog:** `scripts/install.ps1` lines 158-216 (cmdlet block) + lines 220-246 (assertion + summary print)

**Parameter header** (new; matches `New-ScheduledTask*` named-parameter idiom per CONTEXT D-A2/Discretion):
```powershell
param(
    [Parameter(Mandatory)][string]$TaskName,            # "Daily" or "Heartbeat"
    [Parameter(Mandatory)][ValidateSet('Daily','Weekly')][string]$TriggerType,
    [string]$DayOfWeek = 'Thursday',                    # used only when TriggerType=Weekly
    [Parameter(Mandatory)][string]$At,                  # "HH:MM" zero-padded
    [Parameter(Mandatory)][string]$WrapperPath,
    [Parameter(Mandatory)][string]$WorkingDirectory,
    [Parameter(Mandatory)][string]$Description
)
$ErrorActionPreference = 'Stop'
```

**Verbatim cmdlet block** (copy from `scripts/install.ps1` lines 158-193; substitute `$dailyWrapper`/`$repoRoot`/literal time with the parameters above):
```powershell
# Source: scripts/install.ps1:158-193 (verbatim, parameterized per D-A2)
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

if ($TriggerType -eq 'Daily') {
    $trigger = New-ScheduledTaskTrigger -Daily -At $At
} else {
    $trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek $DayOfWeek -At $At
}

Register-ScheduledTask `
    -TaskPath '\WorkJournal\' `
    -TaskName $TaskName `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Principal $principal `
    -Description $Description `
    -Force | Out-Null
```

**Note:** Per RESEARCH Open Q 2, the post-install assertion should NOT live in `install-tasks.ps1` (it can't succeed mid-pipeline when only one task is registered). Factor into a separate `assert-tasks.ps1` invoked once after both registrations — see next section.

---

### `src/work_journal/resources/scripts/assert-tasks.ps1` (NEW packaged PS resource — recommended split per RESEARCH Open Q 2)

**Analog:** `scripts/install.ps1` lines 220-246 (verbatim)

**Verbatim block** (copy lines 220-246; emit `Tasks registered:` summary so Python's `_ps_invoke` returns it via stdout for printing):
```powershell
# Source: scripts/install.ps1:220-246 (verbatim — accepts SAM-name SID round-trip per D-D3)
$ErrorActionPreference = 'Stop'
$registered = @(Get-ScheduledTask -TaskPath '\WorkJournal\')
if ($registered.Count -ne 2) {
    throw "Expected 2 tasks under \WorkJournal\, found $($registered.Count)"
}
foreach ($t in $registered) {
    $expectedDomainQualified = "$env:USERDOMAIN\$env:USERNAME"
    $expectedShort = $env:USERNAME
    $actualUser = $t.Principal.UserId
    if ($actualUser -ne $expectedDomainQualified -and $actualUser -ne $expectedShort) {
        throw "Task \WorkJournal\$($t.TaskName) UserId mismatch: expected '$expectedDomainQualified' or '$expectedShort', got '$actualUser'"
    }
    if ($t.Principal.LogonType -ne 'Interactive') {
        throw "Task \WorkJournal\$($t.TaskName) LogonType mismatch: expected 'Interactive', got '$($t.Principal.LogonType)'"
    }
}
Write-Output "Tasks registered:"
foreach ($name in @('Daily', 'Heartbeat')) {
    $info = Get-ScheduledTaskInfo -TaskPath '\WorkJournal\' -TaskName $name
    Write-Output ("  \WorkJournal\{0,-10} NextRunTime: {1}" -f $name, $info.NextRunTime)
}
```

(If planner picks single-script approach, append this block to end of `install-tasks.ps1` guarded by a `-Assert` switch so it only runs on the second invocation. Two scripts is cleaner.)

---

### `src/work_journal/resources/scripts/uninstall-tasks.ps1` (NEW packaged PS resource)

**Analog:** `scripts/uninstall.ps1` lines 16-33 (verbatim shape; add D-A4's `nothing to remove` + folder cleanup)

**Verbatim base** (copy `scripts/uninstall.ps1` lines 18-26):
```powershell
# Source: scripts/uninstall.ps1:16-26 — verbatim per-task SilentlyContinue + Unregister
$ErrorActionPreference = 'Continue'
$removed = 0
foreach ($name in @('Daily', 'Heartbeat')) {
    $existing = Get-ScheduledTask -TaskPath '\WorkJournal\' -TaskName $name -ErrorAction SilentlyContinue
    if ($existing) {
        Unregister-ScheduledTask -TaskPath '\WorkJournal\' -TaskName $name -Confirm:$false
        Write-Output "  removed \WorkJournal\$name"
        $removed++
    }
}
if ($removed -eq 0) {
    Write-Output "nothing to remove"
    exit 0
}
```

**Folder cleanup addition** (new — D-A4 says "remove `\WorkJournal\` folder if empty"; v1 uninstall.ps1 deliberately left the folder per Pitfall 9 but D-A4 overrides). Use the Schedule.Service COM API per RESEARCH §Code Examples (no `Remove-ScheduledTaskFolder` cmdlet exists):
```powershell
# Source: RESEARCH §Code Examples (uninstall-tasks.ps1 idempotent removal block)
try {
    $remaining = Get-ScheduledTask -TaskPath '\WorkJournal\' -ErrorAction SilentlyContinue
    if ($null -eq $remaining -or $remaining.Count -eq 0) {
        $svc = New-Object -ComObject 'Schedule.Service'
        $svc.Connect()
        $root = $svc.GetFolder('\')
        $root.DeleteFolder('WorkJournal', 0)
    }
} catch {
    # folder cleanup is best-effort; tasks are gone, which is what matters
}
```

---

### `src/work_journal/resources/scripts/run-daily.ps1.template` (REWRITE)

**Analog:** existing file (v1 template — rewrite per D-B1/D-B3)

**Substitution token change:** `{{REPO_ROOT}}` → `{{WORK_JOURNAL_EXE}}`; keep `{{COPILOT_DIR}}`.

**Final body** (6 lines per RESEARCH §Code Examples + CONTEXT specifics):
```powershell
# Source: RESEARCH §Code Examples (run-daily.ps1.template after D-B3 rewrite)
# Header comment block preserved; drop venv activation; drop {{REPO_ROOT}}.
$ErrorActionPreference = 'Stop'
$env:PATH = '{{COPILOT_DIR}};' + $env:PATH
& '{{WORK_JOURNAL_EXE}}' run
exit $LASTEXITCODE
```

**Critical:** the existing `Wrappers.Tests.ps1` (line 22) asserts `'-m work_journal run'`. That test will need to be updated OR the new `install-tasks.Tests.ps1` should supersede it for the new templates.

---

### `src/work_journal/resources/scripts/run-heartbeat.ps1.template` (REWRITE)

**Analog:** existing file (v1 template — rewrite per D-B1/D-B3, KEEP rc==3 BurntToast block)

**Body** (keep the structure from lines 33-48 of the current template; only swap invocation line + drop `$repoRoot`):
```powershell
# Source: existing run-heartbeat.ps1.template (current file lines 1-52) +
# RESEARCH §Code Examples — invocation line swap only, BurntToast block preserved.
$ErrorActionPreference = 'Stop'
$env:PATH = '{{COPILOT_DIR}};' + $env:PATH

& '{{WORK_JOURNAL_EXE}}' heartbeat
$rc = $LASTEXITCODE

if ($rc -eq 3) {
    # EXIT_HEARTBEAT_STALE — emit BurntToast (carry-forward D-08).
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
        Write-Warning "BurntToast not available: $_"
    }
}
exit $rc
```

---

### `tests/test_install_schedule.py` (NEW)

**Primary analog:** `tests/test_cli.py` lines 1-22 (imports + module docstring), 108-143 (bootstrap dispatch with mocked subprocess-equivalent boundary)
**Secondary analog:** `tests/test_resources.py` lines 1-78 (importlib.resources read-and-assert patterns for PS templates)

**Imports + autouse fixture pattern** (mirror `test_cli.py` lines 1-55):
```python
# Source: tests/test_cli.py:1-55 — module imports + _autoseed_config autouse fixture
from __future__ import annotations
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from work_journal.cli import main
```

**Mock subprocess pattern** (adapt `test_cli.py` lines 116-131 `monkeypatch.setattr(... httpx.get, fake_get)` shape; substitute `subprocess.run`):
```python
# Source: tests/test_cli.py:116-131 — same monkeypatch-the-boundary shape
def test_sched_01_daily_task_registered(tmp_state_dir: Path, monkeypatch):
    calls = []
    def fake_run(cmd, **kw):
        calls.append(cmd)
        return MagicMock(returncode=0, stdout="Tasks registered:\n  ...\n", stderr="")
    monkeypatch.setattr("work_journal.cli.install_schedule.subprocess.run", fake_run)
    monkeypatch.setattr(
        "work_journal.cli.install_schedule.shutil.which",
        lambda name: {"work-journal": "C:/pipx/bin/work-journal.exe",
                       "copilot": "C:/copilot/copilot.exe"}.get(name),
    )

    rc = main(["install-schedule"])
    assert rc == 0
    # Assert the Daily-task invocation argv shape (CWD-04 / SCHED-01)
    daily_call = next(c for c in calls if "-TaskName" in c and "Daily" in c)
    assert "-At" in daily_call
    assert "17:30" in daily_call  # from autoseeded config
```

**Resource content regex assertion** (mirror `test_resources.py` lines 55-65):
```python
# Source: tests/test_resources.py:55-65 — importlib.resources.read_text + assertions
def test_sched_05_idempotent_register_force():
    import importlib.resources
    text = (
        importlib.resources.files("work_journal.resources.scripts")
        .joinpath("install-tasks.ps1")
        .read_text(encoding="utf-8")
    )
    # SCHED-05: -Force on Register-ScheduledTask is the idempotency primitive
    assert "Register-ScheduledTask" in text
    assert "-Force" in text
```

---

### `tests/test_uninstall_schedule.py` (NEW)

**Primary analog:** same as `test_install_schedule.py` — mocked `subprocess.run` shape.

**Per-scenario pattern** (3 scenarios per D-A4: both present, one present, both absent):
```python
# Source: tests/test_cli.py:108-143 shape — return-value-per-scenario
def test_sched_04_safe_when_absent(tmp_state_dir: Path, monkeypatch):
    def fake_run(cmd, **kw):
        return MagicMock(returncode=0, stdout="nothing to remove\n", stderr="")
    monkeypatch.setattr(
        "work_journal.cli.uninstall_schedule.subprocess.run", fake_run
    )
    rc = main(["uninstall-schedule"])
    assert rc == 0
```

---

### `tests/test_resources_packaging.py` (NEW)

**Analog:** `tests/test_resources.py` — duplicate the cwd-independent pattern (lines 28-34 and 68-77) for the four new PS scripts.

**Pattern** (mirror `test_resources.py` lines 52-65 with the new resource names):
```python
# Source: tests/test_resources.py:52-78 — parameterize over new resource names
@pytest.mark.parametrize(
    "name",
    [
        "install-tasks.ps1",
        "uninstall-tasks.ps1",
        "assert-tasks.ps1",            # if planner adopts the split
        "run-daily.ps1.template",
        "run-heartbeat.ps1.template",
    ],
)
def test_ps_resource_loads_via_importlib_resources(name: str):
    text = (
        importlib.resources.files("work_journal.resources.scripts")
        .joinpath(name)
        .read_text(encoding="utf-8")
    )
    assert len(text) > 0
```

**Token-presence assertion update** (the existing `test_resources.py::test_ps_template_loads_via_importlib_resources` line 64 asserts `{{REPO_ROOT}}` which will be REMOVED in the rewrite — that test must be updated or the assertion swapped to `{{WORK_JOURNAL_EXE}}`. Planner picks: update existing or supersede via the new file.):
```python
assert "{{WORK_JOURNAL_EXE}}" in text  # new token per D-B3
assert "{{COPILOT_DIR}}" in text       # retained
```

---

### `scripts/tests/install-tasks.Tests.ps1` (NEW Pester smoke)

**Analog:** `scripts/tests/Wrappers.Tests.ps1` (parameter check + cmdlet presence) + `scripts/tests/Uninstall.Tests.ps1` (forbidden-operation gates)

**Test structure** (mirror `Wrappers.Tests.ps1` lines 8-45 + `Uninstall.Tests.ps1` lines 12-62):
```powershell
# Source: scripts/tests/Wrappers.Tests.ps1:8-45 + Uninstall.Tests.ps1:12-62
BeforeAll {
    $script:src = Get-Content "$PSScriptRoot\..\..\src\work_journal\resources\scripts\install-tasks.ps1" -Raw
}

Describe 'install-tasks.ps1 contract' {
    It 'declares the required parameters (D-A2 named param shape)' {
        $script:src | Should -Match 'param\s*\('
        foreach ($p in @('TaskName','TriggerType','At','WrapperPath','WorkingDirectory','Description')) {
            $script:src | Should -Match "\`$$p"
        }
    }
    It 'uses Register-ScheduledTask -Force (SCHED-05 idempotency)' {
        $script:src | Should -Match 'Register-ScheduledTask[\s\S]+-Force'
    }
    It 'sets WakeToRun + StartWhenAvailable (SCHED-02)' {
        $script:src | Should -Match '-WakeToRun'
        $script:src | Should -Match '-StartWhenAvailable'
    }
    It 'uses LogonType Interactive (SCHED-02)' {
        $script:src | Should -Match '-LogonType\s+Interactive'
    }
    It 'targets \WorkJournal\ task path' {
        $script:src | Should -Match "\\WorkJournal\\"
    }
}
```

---

## Shared Patterns

### Atomic temp+replace write
**Source:** `src/work_journal/state/store.py` lines 78-88 (canonical) + `src/work_journal/cli/init.py` lines 164-197 (with validation gate variant)
**Apply to:** `install_schedule.py::_render_template` for both `run-daily.ps1` and `run-heartbeat.ps1`
```python
# Source: src/work_journal/state/store.py:78-88
tmp = target.with_name(f"{STATE_FILENAME}.tmp.{os.getpid()}")
with open(tmp, "w", encoding="utf-8", newline="\n") as f:
    f.write(payload)
    f.flush()
    os.fsync(f.fileno())
os.replace(tmp, target)
```

### platformdirs.user_data_dir resolution
**Source:** `src/work_journal/state/store.py` lines 16-26
**Apply to:** `install_schedule._scripts_dir()` — `appauthor=False` is load-bearing
```python
# Source: src/work_journal/state/store.py:16-26 — DO NOT omit appauthor=False
return Path(platformdirs.user_data_dir("work-journal", appauthor=False)) / "scripts"
```

### importlib.resources for packaged assets
**Source:** `src/work_journal/cli/init.py` lines 219-223 (read_text) + RESEARCH §Pitfalls 7 (`as_file` bridge for `-File <path>`)
**Apply to:**
- `_render_template`: `.read_text()` is fine (text-only access)
- `_ps_invoke`: MUST use `importlib.resources.as_file(...)` context manager to obtain a real `Path` for `powershell.exe -File`

### get_logger + event-namespace convention
**Source:** `src/work_journal/cli/init.py` line 47 + `src/work_journal/cli/bootstrap.py` line 20 (module-level `log`); event names use dotted namespace
**Apply to:** both new CLI modules
```python
log = get_logger(__name__)
log.info("install_schedule.invoked")  # dotted, lowercase, period-separated
```

### WorkJournalError as single fault channel
**Source:** `src/work_journal/exceptions.py` lines 11-13 (base) + `src/work_journal/cli/__init__.py` lines 262-270 (top-level handler)
**Apply to:** all pre-flight failures, all `_ps_invoke` non-zero exits, assertion failures. Do NOT create new exception subclasses unless a unique remediation surface emerges (CONTEXT D-D2 reuses `WorkJournalError` directly).

### CLI subparser + lazy-import dispatch
**Source:** `src/work_journal/cli/__init__.py` lines 40-43 (subparser shape), 198-217 (lazy import in `main()`), 23 (`INTERACTIVE_SUBCOMMANDS` — DO NOT add the new commands)
**Apply to:** the modification of `__init__.py`

### Subprocess shell-out
**Source:** `src/work_journal/cli/bootstrap.py` lines 39-44 (using `httpx.get` — similar capture shape) + RESEARCH §Code Examples Pattern 3 (specific PS form)
**Apply to:** `_ps_invoke` in `install_schedule.py`
- Always `capture_output=True`
- Always `encoding="utf-8"` (Windows cp1252 corrupts non-ASCII)
- Always `check=False` + explicit `if returncode != 0: raise WorkJournalError(...)` per RESEARCH Pitfall 6
- Always list-form args, `shell=False` (default)

## No Analog Found

| File | Role | Data Flow | Reason |
|------|------|-----------|--------|
| (none) | — | — | All 12 files map to existing analogs in either `src/work_journal/` or v1 `scripts/`. |

The closest thing to a gap is the `importlib.resources.as_file` bridge for passing packaged PS scripts to `powershell.exe -File` — `init.py` only uses `.read_text()` so this pattern is new. RESEARCH §Pitfalls 7 documents it explicitly.

## Metadata

**Analog search scope:** `src/work_journal/cli/`, `src/work_journal/state/`, `src/work_journal/journal/`, `src/work_journal/obs/`, `src/work_journal/resources/scripts/`, `scripts/`, `scripts/tests/`, `tests/`
**Files scanned:** 11 (init.py, bootstrap.py, __init__.py, store.py, writer.py, exceptions.py, logging.py, install.ps1, uninstall.ps1, run-daily.ps1.template, run-heartbeat.ps1.template) + 3 test analogs (test_cli.py, test_resources.py, Wrappers.Tests.ps1 / Uninstall.Tests.ps1)
**Pattern extraction date:** 2026-05-19

## PATTERN MAPPING COMPLETE
