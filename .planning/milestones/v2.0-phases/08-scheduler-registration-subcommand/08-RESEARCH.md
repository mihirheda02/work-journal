# Phase 8: Scheduler Registration Subcommand - Research

**Researched:** 2026-05-19
**Domain:** Windows Task Scheduler registration via PowerShell shell-out from a pipx-installed Python CLI
**Confidence:** HIGH

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions

**Area 1 — Task registration mechanism:**
- **D-A1:** PowerShell shell-out via `Register-ScheduledTask` cmdlets (carry forward v1 Phase 5 pattern). `install-schedule` does `subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", install_tasks_ps1, ...])`. Rejected: `schtasks.exe` (XML quoting nightmare; weaker idempotency), pywin32/COM (overkill).
- **D-A2:** Single parameterized `install-tasks.ps1` + `uninstall-tasks.ps1` packaged as `importlib.resources` under `src/work_journal/resources/scripts/`. Both scripts handle Daily and Heartbeat by parameter. Use named parameters matching `New-ScheduledTask*` cmdlet style.
- **D-A3:** Always `Register-ScheduledTask -Force` on install. Satisfies SCHED-05 via in-place update semantics. No diff-and-update.
- **D-A4:** Per-task existence check on uninstall — `Get-ScheduledTask -ErrorAction SilentlyContinue` → `Unregister-ScheduledTask -Confirm:$false` only when present; remove `\WorkJournal\` folder if empty afterward; print `nothing to remove` and exit 0 when both absent.

**Area 2 — PS wrapper templates:**
- **D-B1:** Keep `run-daily.ps1.template` + `run-heartbeat.ps1.template` (already under `src/work_journal/resources/scripts/` per Phase 6 D-07). Rewrite for v2: drop venv activation, change substitutions per D-B3, keep PATH augmentation + heartbeat rc==3 BurntToast block.
- **D-B2:** `shutil.which("work-journal")` at install-schedule time → absolute path baked into wrapper. Raise `WorkJournalError("work-journal binary not on PATH — re-run after `pipx install ./wheel`")` on None.
- **D-B3:** Two template substitutions: `{{WORK_JOURNAL_EXE}}` and `{{COPILOT_DIR}}` (from `Path(shutil.which("copilot")).parent`). Daily wrapper: prepend `{{COPILOT_DIR}}` to `$env:PATH`, invoke `{{WORK_JOURNAL_EXE}} run`, exit `$LASTEXITCODE`. Heartbeat keeps rc==3 BurntToast block; state path stays inline as `Join-Path $env:LOCALAPPDATA 'work-journal\state.json'`.
- **D-B4:** Render to `%LOCALAPPDATA%/work-journal/scripts/` via `platformdirs.user_data_dir("work-journal", appauthor=False)` + `/scripts/`. `mkdir -p` before writing. Atomic temp+replace pattern reused from `state/store.py` and `journal/writer.py`.

**Area 3 — Heartbeat schedule:**
- **D-C1:** Hardcode Thursday at `config.schedule.daily_time` (v1 Phase 5 D-09). PowerShell: `New-ScheduledTaskTrigger -Weekly -DaysOfWeek Thursday -At <parsed>`. No new config fields.

**Area 4 — Scope:**
- **D-D1:** Narrow `install-schedule` + Phase 9 `onboard.ps1` orchestrator. `install-schedule` = pre-flight → render wrappers → register two tasks → post-install assertion. NO doctor, NO dry-run, NO BurntToast install, NO pipx, NO az login.
- **D-D2:** Minimal pre-flight: (a) `Config.load()`; (b) `shutil.which("work-journal")`; (c) `shutil.which("copilot")`. Each raises `WorkJournalError` with a named remediation on failure.
- **D-D3:** Post-install assertion mirrors v1 install.ps1 lines 220-239: exactly 2 tasks under `\WorkJournal\`, `Principal.UserId` matches `$env:USERDOMAIN\$env:USERNAME` OR `$env:USERNAME` (accept both — v1 documented SID round-trip name variance), `Principal.LogonType == 'Interactive'`. On success print `Tasks registered:` then `  \WorkJournal\<Name> NextRunTime: <NextRunTime>` for each.
- **D-D4:** Delete `scripts/install.ps1` + `scripts/uninstall.ps1` in this phase. v1→v2 cutover is clean because task path/names are unchanged; `-Force` replaces in place.

### Claude's Discretion

- `install-tasks.ps1` parameter shape — named parameters (matches `New-ScheduledTask*` style).
- Exit code taxonomy — reuse `EXIT_GENERIC_ERROR = 1` for all install-schedule failures.
- Logging surface — add `event="install_schedule.*"` and `event="uninstall_schedule.*"` namespaces (invoked, preflight_passed, wrappers_rendered, tasks_registered, assertion_passed, tasks_removed, no_tasks).
- `--force` flag — probably not needed (D-A3 always uses `-Force`).
- `--dry-run` flag — recommended but not blocking; add only if planner needs for integration tests.
- PowerShell version — don't pin a minimum; let cmdlets surface their own errors.
- Error-routing of `subprocess.run` non-zero exits — capture stderr, raise `WorkJournalError`. Don't swallow.
- Idempotency of wrapper render — always-rewrite (no skip-if-unchanged); templates are tiny.
- Module shape — mild preference for `cli/install_schedule.py` + `cli/uninstall_schedule.py` (matches one-module-per-CLI convention from Phases 4/5).
- CLI surface — hyphenated subcommands `install-schedule` and `uninstall-schedule` registered after `init` block in `cli/__init__.py:build_parser()`.

### Deferred Ideas (OUT OF SCOPE)

- Phase 9 `onboard.ps1` orchestrator (sequences pipx + az + winget Copilot CLI + init + doctor + BurntToast + install-schedule with named remediations at each failure).
- v1→v2 migration of an existing `\WorkJournal\Daily` + `\WorkJournal\Heartbeat` pair (Phase 9 owns docs and migration log line; cutover itself is automatic via `-Force`).
- Doctor pre-check, dry-run smoke test, BurntToast install inside install-schedule.
- `--dry-run` flag (deferred).
- BurntToast as a prerequisite (Phase 9 onboard.ps1; missing at runtime is non-fatal — toast just doesn't fire).
</user_constraints>

<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| CWD-04 | Task Scheduler entries registered by `install-schedule` invoke the absolute path of the pipx-installed `work-journal` binary; task succeeds regardless of working directory the scheduler launches into | D-B2 `shutil.which("work-journal")` resolves abs path; D-A1 cmdlet sets `-WorkingDirectory` on action; wrapper inherits no implicit cwd. Verified: `Register-ScheduledTask -Action`'s `-WorkingDirectory` parameter is the Action's `WorkingDirectory` field (HIGH — official Microsoft Learn). |
| SCHED-01 | `work-journal install-schedule` registers a daily Windows Scheduled Task that runs `work-journal run` at the configured time (note: REQUIREMENTS.md says `schtasks.exe`, but D-A1 overrides to PowerShell cmdlets — teammates still never touch Task Scheduler UI, intent preserved) | D-A1/D-A2: parameterized `install-tasks.ps1` invoked via subprocess; cmdlet incantation in §Code Examples below. |
| SCHED-02 | Task configured with `StartWhenAvailable=true`, `WakeToRun=true`, user-session context (not SYSTEM), and absolute path to pipx-installed `work-journal.exe` discovered via `shutil.which` | D-A1 `New-ScheduledTaskSettingsSet -StartWhenAvailable -WakeToRun`; `New-ScheduledTaskPrincipal -LogonType Interactive`; D-B2 abs-path resolution. |
| SCHED-03 | `install-schedule` also registers weekly heartbeat task at fixed offset from daily time (re-using v1 NOTIF-03 pattern) | D-C1: Thursday at `config.schedule.daily_time`; same parameterized script with `-Trigger Weekly -DayOfWeek Thursday`. |
| SCHED-04 | `work-journal uninstall-schedule` removes both tasks cleanly; safe to run when tasks don't exist | D-A4: per-task `Get-ScheduledTask -ErrorAction SilentlyContinue` then conditional `Unregister-ScheduledTask`; prints `nothing to remove` exit 0 when absent. |
| SCHED-05 | Re-running `install-schedule` updates existing task in place (idempotent) — never produces duplicates or leaves orphans | D-A3: `Register-ScheduledTask -Force` is documented in-place replacement (HIGH — Microsoft Learn: "If the task already exists, the cmdlet replaces it without prompting"). Same task path + same task name = guaranteed replace. |
</phase_requirements>

## Project Constraints (from CLAUDE.md)

- Python 3.12 target (`hatchling`, `pydantic` v2, `platformdirs` 4.9.6, `structlog` 25.5.0 locked).
- **No new Python dependencies in this phase** — all needed primitives (`shutil`, `subprocess`, `importlib.resources`, `platformdirs`) are already in the dependency set.
- Sync-only, no asyncio (Phase 2 D-21 / Phase 4 D-01).
- Atomic temp+replace for any file write (mirror `state/store.py`, `journal/writer.py`).
- `WorkJournalError` is the single fault channel; all install-schedule failures route through it to the top-level `cli/__init__.py` handler.
- `shell=False` default; never `shell=True` with derived content.
- `encoding="utf-8"` on every subprocess call (Windows default cp1252 corrupts PS Unicode output).

## Summary

This is an integration phase — every component is already validated. The PowerShell cmdlet incantation, the wrapper-template pattern, the `\WorkJournal\` task path, the post-install assertion, the uninstall idempotency check — all carry forward verbatim from v1's `scripts/install.ps1` and `scripts/uninstall.ps1`, which ran in production on Mihir's laptop. Phase 8's novelty is purely the Python-driven shell-out, the `importlib.resources` packaging of the four PS scripts, the `%LOCALAPPDATA%/work-journal/scripts/` render destination, and the two `shutil.which()` pre-flight checks that replace v1's repo-root assumption.

Risk concentrations are external, not internal: (1) Task Scheduler's stripped PATH not finding `copilot.exe` (already solved by D-B3's `{{COPILOT_DIR}}` PATH prepend); (2) `Register-ScheduledTask` cmdlet returning a `Principal.UserId` that round-trips through SID and emits the SAM name instead of `DOMAIN\user` (already solved by D-D3's accept-both); (3) PowerShell version variance (5.1 vs 7) — irrelevant here because all `ScheduledTasks` cmdlets are present in both.

**Primary recommendation:** Implement as two thin Python modules (`cli/install_schedule.py`, `cli/uninstall_schedule.py`) that pre-flight, render templates atomically, and `subprocess.run` the packaged PS scripts. The PS scripts do the actual Scheduled Task work because the cmdlets ARE the API. Do not introduce pywin32 or wrap COM.

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|-------------|----------------|-----------|
| Config validation (`schedule.daily_time` parse) | Python CLI | — | `Config.load()` lives in Python (`config.py`); install-schedule is a pure consumer. |
| Binary path resolution (`work-journal`, `copilot`) | Python CLI | — | `shutil.which` is a Python-level concern; result is baked into the wrapper at render time. |
| Wrapper template render | Python CLI | — | `importlib.resources` read + atomic `Path.replace()` write are stdlib Python. |
| Task Scheduler registration | PowerShell script | Python subprocess wrapper | `Register-ScheduledTask` cmdlets are the canonical Microsoft API surface; Python shells out and routes stderr to `WorkJournalError`. |
| Per-task existence check + conditional unregister | PowerShell script | Python subprocess wrapper | `Get-ScheduledTask -ErrorAction SilentlyContinue` is the PS-native idempotency primitive. |
| Post-install assertion | PowerShell script | Python subprocess wrapper | `Get-ScheduledTask | Select Principal.UserId, Principal.LogonType` runs cheapest in PS; output captured and surfaced by Python. |
| Stdout/exit-code formatting | Python CLI | — | Python composes the final user-facing `Tasks registered: ...` lines after capturing the PS subprocess output. |
| Error notification ladder | Python CLI | — | `cli/__init__.py`'s `_safe_notify` already wires Teams + toast + OneDrive `FAILURE-*.md` + Event Log + log. install-schedule failures inherit it for free by raising `WorkJournalError`. |

## Standard Stack

### Core (already locked in `pyproject.toml`)
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| stdlib `subprocess` | 3.12 | Shell out to `powershell.exe` | Only sensible primitive; no third-party wrapper needed. |
| stdlib `shutil.which` | 3.12 | Resolve abs path of `work-journal.exe` and `copilot.exe` | Cross-version, honors `PATHEXT`, returns None cleanly. |
| stdlib `importlib.resources` | 3.12 | Read packaged PS scripts and templates from `work_journal.resources.scripts` | Standard `files(...)` API since 3.9; already used in Phase 7 D-12. |
| `platformdirs` | 4.9.6 (locked) | `user_data_dir("work-journal", appauthor=False)` → `%LOCALAPPDATA%/work-journal/` | Established convention in `state/store.py:26` and `obs/logging.py:50`. |
| `pydantic` v2 | locked | `Config.load()` returns validated `Config` model with `.schedule.daily_time` | Phase 6 schema; install-schedule is a pure read consumer. |
| `structlog` | 25.5.0 (locked) | `get_logger(__name__)` + `event=` namespace | Project-wide convention (`obs/logging.py`). |

**No new Python dependencies.** [VERIFIED: pyproject.toml, CLAUDE.md "Technology Stack" section]

### PowerShell module dependency
| Module | Required Cmdlets | Availability |
|--------|------------------|--------------|
| `ScheduledTasks` (built-in) | `New-ScheduledTaskAction`, `New-ScheduledTaskTrigger`, `New-ScheduledTaskSettingsSet`, `New-ScheduledTaskPrincipal`, `Register-ScheduledTask`, `Get-ScheduledTask`, `Unregister-ScheduledTask` | Ships in Windows 8 / Server 2012+; present in both Windows PowerShell 5.1 and PowerShell 7 on Windows. [CITED: learn.microsoft.com/en-us/powershell/module/scheduledtasks/] |
| `BurntToast` (third-party) | `New-BurntToastNotification` (heartbeat rc==3 only) | NOT a prerequisite of install-schedule; Phase 9 onboard.ps1 installs. Missing-at-runtime is non-fatal — heartbeat wrapper just doesn't fire toast. |

### Alternatives Considered

| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| PowerShell cmdlet shell-out | `schtasks.exe` | XML quoting nightmare for `WakeToRun` + Interactive principal; idempotency requires delete+create rather than in-place `-Force`. [ASSUMED: D-A1 rejection rationale; verified by REQUIREMENTS.md SCHED-01 wording vs. v1 install.ps1 implementation choice] |
| PowerShell cmdlet shell-out | `pywin32` COM (`win32com.client.Dispatch("Schedule.Service")`) | Heavy COM dep for two static tasks; harder to read/debug; no advantage over cmdlets. [ASSUMED] |
| `subprocess.run` | `pywin32 win32serviceutil` | Wrong abstraction — Scheduled Tasks ≠ Services. [VERIFIED: knowledge] |
| In-process Python registration | None viable | No first-class Python binding to Task Scheduler that approaches cmdlet ergonomics. [ASSUMED] |

## Architecture Patterns

### System Architecture Diagram

```
                          ┌─────────────────────────────────────────┐
                          │  $ work-journal install-schedule        │
                          └───────────────────┬─────────────────────┘
                                              │
                                              ▼
                          ┌─────────────────────────────────────────┐
                          │  cli/install_schedule.py: main()        │
                          │  (run_id binding, structlog scope)      │
                          └───────────────────┬─────────────────────┘
                                              │
                       ┌──────────────────────┼───────────────────────┐
                       ▼                      ▼                       ▼
              ┌────────────────┐   ┌───────────────────┐   ┌─────────────────────┐
              │ Config.load()  │   │ shutil.which(     │   │ shutil.which(       │
              │ → schedule     │   │   "work-journal") │   │   "copilot")        │
              │   .daily_time  │   │ → abs exe path    │   │ → abs exe → .parent │
              └────────┬───────┘   └─────────┬─────────┘   └──────────┬──────────┘
                       │                     │                        │
                       └─────────────────────┼────────────────────────┘
                                             │   (all three required;
                                             │    raise WorkJournalError on miss)
                                             ▼
                          ┌─────────────────────────────────────────┐
                          │ importlib.resources.files(              │
                          │   "work_journal.resources.scripts")     │
                          │ → read run-daily.ps1.template,          │
                          │     run-heartbeat.ps1.template,         │
                          │     install-tasks.ps1, uninstall-tasks.ps1 │
                          └───────────────────┬─────────────────────┘
                                              │
                                              ▼
                          ┌─────────────────────────────────────────┐
                          │ Render wrappers:                        │
                          │   substitute {{WORK_JOURNAL_EXE}},      │
                          │              {{COPILOT_DIR}}            │
                          │   atomic temp+replace into              │
                          │   %LOCALAPPDATA%/work-journal/scripts/  │
                          └───────────────────┬─────────────────────┘
                                              │
                                              ▼
                          ┌─────────────────────────────────────────┐
                          │ subprocess.run([                         │
                          │   "powershell.exe",                      │
                          │   "-NoProfile",                          │
                          │   "-ExecutionPolicy", "Bypass",          │
                          │   "-File", install-tasks.ps1,            │
                          │   -TaskName Daily ...                    │
                          │ ], capture_output=True, encoding="utf-8")│
                          │ — invoked twice (Daily, Heartbeat)       │
                          └───────────────────┬─────────────────────┘
                                              │      (non-zero → raise WorkJournalError)
                                              ▼
                          ┌─────────────────────────────────────────┐
                          │ Post-install assertion (PS):             │
                          │   Get-ScheduledTask -TaskPath '\WorkJournal\'│
                          │   assert count == 2                      │
                          │   assert each Principal.UserId ∈         │
                          │     {DOMAIN\user, user}                  │
                          │   assert each Principal.LogonType        │
                          │     == 'Interactive'                     │
                          └───────────────────┬─────────────────────┘
                                              │
                                              ▼
                          ┌─────────────────────────────────────────┐
                          │ Print stdout:                            │
                          │   "Tasks registered:"                    │
                          │   "  \WorkJournal\Daily    NextRunTime: …"│
                          │   "  \WorkJournal\Heartbeat NextRunTime: …"│
                          │ exit 0                                   │
                          └─────────────────────────────────────────┘

                          ─── Failure path (any stage) ───
                          WorkJournalError → cli/__init__.py top-level →
                          _safe_notify ladder (Teams DM / toast / OneDrive
                          FAILURE-*.md / Event Log / structlog) → exit 1
```

### Recommended Project Structure

```
src/work_journal/
├── cli/
│   ├── __init__.py              # ADD two subparsers (install-schedule, uninstall-schedule)
│   ├── install_schedule.py      # NEW
│   └── uninstall_schedule.py    # NEW
└── resources/
    └── scripts/
        ├── install-tasks.ps1            # NEW (parameterized for Daily + Heartbeat)
        ├── uninstall-tasks.ps1          # NEW (per-task existence check)
        ├── run-daily.ps1.template       # REWRITE (drop venv, use {{WORK_JOURNAL_EXE}})
        └── run-heartbeat.ps1.template   # REWRITE (drop venv, use {{WORK_JOURNAL_EXE}}, keep BurntToast block)

%LOCALAPPDATA%/work-journal/
└── scripts/                     # CREATED at install-schedule runtime
    ├── run-daily.ps1            # Rendered output; absolute paths baked in
    └── run-heartbeat.ps1        # Rendered output; absolute paths baked in

scripts/                         # Repo root
├── install.ps1                  # DELETE (D-D4)
├── uninstall.ps1                # DELETE (D-D4)
├── run-daily.ps1                # Orphan from v1 dev — leave or delete (planner choice; "low value either way")
└── run-heartbeat.ps1            # Orphan from v1 dev — same
```

### Pattern 1: Pre-flight → Render → Subprocess → Assert
**What:** Linear pipeline where each stage's output is the next stage's input; any stage failure raises `WorkJournalError` early before side-effects compound.
**When to use:** Whenever a CLI subcommand has external preconditions, file-system side-effects, and external-system side-effects in that order — fail before the file system gets touched; fail before the external system gets touched.
**Example (skeleton):**
```python
# Source: project pattern (mirrors cli/init.py + cli/bootstrap.py shape)
def main(args: argparse.Namespace) -> int:
    log = get_logger(__name__).bind(run_id=run_id(), subcommand="install-schedule")
    log.info("install_schedule.invoked")

    # Stage 1: pre-flight (D-D2)
    config = Config.load()  # raises ConfigMissing / ConfigInvalid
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
    copilot_dir = str(Path(copilot_exe).parent)
    log.info("install_schedule.preflight_passed",
             work_journal_exe=wj_exe, copilot_dir=copilot_dir)

    # Stage 2: render wrappers (D-B3, D-B4)
    scripts_dir = Path(platformdirs.user_data_dir("work-journal", appauthor=False)) / "scripts"
    scripts_dir.mkdir(parents=True, exist_ok=True)
    _render_template("run-daily.ps1.template", scripts_dir / "run-daily.ps1",
                     {"WORK_JOURNAL_EXE": wj_exe, "COPILOT_DIR": copilot_dir})
    _render_template("run-heartbeat.ps1.template", scripts_dir / "run-heartbeat.ps1",
                     {"WORK_JOURNAL_EXE": wj_exe, "COPILOT_DIR": copilot_dir})
    log.info("install_schedule.wrappers_rendered", scripts_dir=str(scripts_dir))

    # Stage 3: register tasks (D-A1, D-A2)
    install_tasks_ps1 = _materialize_resource("install-tasks.ps1")
    _ps_invoke(install_tasks_ps1, [
        "-TaskName", "Daily",
        "-TriggerType", "Daily",
        "-At", config.schedule.daily_time,
        "-WrapperPath", str(scripts_dir / "run-daily.ps1"),
        "-WorkingDirectory", str(scripts_dir),
        "-Description", "Work Journal daily 17:30 ingest+summarize+write",
    ])
    _ps_invoke(install_tasks_ps1, [
        "-TaskName", "Heartbeat",
        "-TriggerType", "Weekly",
        "-DayOfWeek", "Thursday",
        "-At", config.schedule.daily_time,
        "-WrapperPath", str(scripts_dir / "run-heartbeat.ps1"),
        "-WorkingDirectory", str(scripts_dir),
        "-Description", "Work Journal weekly heartbeat check (last_successful_run staleness)",
    ])
    log.info("install_schedule.tasks_registered")

    # Stage 4: assertion (D-D3) — implemented inside install-tasks.ps1's final block
    # so it runs server-side; we just consume the stdout it returns.
    # ... (parse and print "Tasks registered: ..." lines) ...
    return 0
```

### Pattern 2: Atomic Template Render (carry forward from `state/store.py`)
**What:** Read packaged template via `importlib.resources`, substitute `{{TOKEN}}` placeholders, write to `<dest>.tmp`, then `Path(<dest>.tmp).replace(<dest>)` — atomic on Windows since Python 3.3.
**When to use:** Any wrapper render to a stable on-disk location where partial-write corruption would brick re-runs.
**Example:**
```python
# Source: src/work_journal/state/store.py atomic write pattern
def _render_template(template_name: str, dest: Path, substitutions: dict[str, str]) -> None:
    body = (importlib.resources.files("work_journal.resources.scripts")
            / template_name).read_text(encoding="utf-8")
    for key, val in substitutions.items():
        body = body.replace("{{" + key + "}}", val)
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    tmp.write_text(body, encoding="utf-8")
    tmp.replace(dest)  # atomic on Windows since Python 3.3
```

### Pattern 3: PowerShell Subprocess with Captured stderr → WorkJournalError
**What:** Always `capture_output=True, encoding="utf-8"`; on non-zero exit, raise `WorkJournalError` with the captured stderr in the message body so it reaches the notify ladder verbatim.
**When to use:** Every `subprocess.run(["powershell.exe", ...])` call.
**Example:**
```python
def _ps_invoke(script_path: Path, args: list[str]) -> str:
    """Returns stdout on success; raises WorkJournalError on non-zero exit."""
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

### Anti-Patterns to Avoid

- **`shell=True` on the powershell.exe invocation.** Quoting hell; security risk if any task name/path becomes user-derived later. Always list-form, `shell=False` (default).
- **`open(dest, 'w')` without atomic temp+rename.** Partial writes on crash; OneDrive's not in the picture here (`%LOCALAPPDATA%` is not synced), but project convention still applies.
- **Skipping `encoding="utf-8"` on subprocess.** Windows default cp1252 corrupts the `→` and `…` and any non-ASCII task description.
- **Hardcoding `C:\Users\<name>\AppData\Local\work-journal\scripts\`.** Breaks if user profile is on D:. Always `platformdirs.user_data_dir("work-journal", appauthor=False)`.
- **Asserting `Principal.UserId == "DOMAIN\\user"` strictly.** v1 documented that `Register-ScheduledTask` may return the SAM short name after SID round-trip; accept both forms (D-D3).
- **Trying to delete the rendered wrappers in uninstall-schedule.** D-A4 + D-D4 reasoning: uninstall is minimalist, never threatens the journal or its surrounding state; rendered wrappers under `%LOCALAPPDATA%` are harmless if left behind.
- **Adding `-RunLevel Highest` to the principal.** v1 used `-RunLevel Limited` and that's correct — Mihir's OneDrive folder and `%LOCALAPPDATA%` are user-scope; elevation is unneeded and triggers UAC consent prompts on some configurations. [VERIFIED: v1 install.ps1 lines 158-216]
- **Forgetting `-MultipleInstances IgnoreNew`.** Without it, two overlapping daily runs (rare but possible on resume-from-sleep) can fight over `state.json`.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Task Scheduler XML emission | Custom XML builder | `Register-ScheduledTask` cmdlet | The cmdlet IS the supported API; XML schema changes silently between Windows versions. |
| Idempotency check | Pre-list tasks, diff, decide create/update | `Register-ScheduledTask -Force` | One-call atomic in-place replace; no race window. [VERIFIED: Microsoft Learn] |
| Per-user binary resolution | Probe `%LOCALAPPDATA%\pipx\venvs\work-journal\Scripts\` | `shutil.which("work-journal")` | `pipx` honors `PIPX_BIN_DIR`; teammates may have custom installs; `shutil.which` is the canonical answer. |
| Template engine | jinja2 / mako | Plain `str.replace("{{TOKEN}}", val)` | Two substitution tokens, no logic, no conditionals — engines add 1+ MB of dep for zero benefit. |
| Atomic write helper | Custom `os.O_TMPFILE` dance | `tmp.write_text(...) ; tmp.replace(dest)` | `Path.replace` is atomic on Windows; project pattern already established in `state/store.py`. |
| Subprocess Unicode handling | Custom decode logic | `encoding="utf-8"` arg to `subprocess.run` | Built-in since Python 3.6. |
| Test orchestration for cmdlets | Real Task Scheduler interaction in CI | Mock the `_ps_invoke` boundary | Unit tests should not register real tasks; mock at the subprocess seam. |

**Key insight:** Every layer of this phase has a single canonical answer in Python's stdlib or Windows' built-in cmdlets. The temptation to build "a nicer abstraction" is the failure mode — abstractions over `Register-ScheduledTask` always end up reimplementing it badly.

## Runtime State Inventory

> Applies because Phase 8 mutates external runtime state (Task Scheduler entries) and replaces v1 artifacts.

| Category | Items Found | Action Required |
|----------|-------------|------------------|
| **Stored data** | None. install-schedule and uninstall-schedule do not read or write `state.json`, journal markdown, or any datastore. [VERIFIED: D-D2 + decision context "No state.json mutation by install-schedule or uninstall-schedule"] | None. |
| **Live service config** | **Existing `\WorkJournal\Daily` + `\WorkJournal\Heartbeat` tasks on Mihir's laptop** (registered by v1 `scripts/install.ps1`). These are NOT in git; they live in Windows Task Scheduler database. | Automatic in-place replacement via `Register-ScheduledTask -Force` (D-A3). Same task path, same task names → atomic update. **Action item that bleeds into Phase 9:** docs/migration log line naming the cutover. |
| **OS-registered state** | **Task Scheduler tasks at `\WorkJournal\Daily` and `\WorkJournal\Heartbeat`.** Task `Description` field contains the human-readable string set at registration time and is NOT updated automatically if the project renames. | The descriptions are set in `install-tasks.ps1` as parameters; planner should pick descriptions consistent with v2 voice (e.g., "Work Journal v2 daily ingest+summarize+write"). Re-running install-schedule updates the description as part of `-Force`. |
| **Secrets / env vars** | None changed. install-schedule reads `$env:USERDOMAIN`, `$env:USERNAME`, `$env:LOCALAPPDATA` at PS-side; nothing written. No SOPS, no .env, no API keys involved. | None. |
| **Build artifacts / installed packages** | **`work-journal.exe` shim location depends on `pipx` interpreter.** If teammate `pipx upgrade` swaps the venv path, the previously-rendered wrapper at `%LOCALAPPDATA%/work-journal/scripts/run-daily.ps1` still points at the OLD `work-journal.exe` path. | Re-running `install-schedule` after `pipx upgrade` re-renders the wrapper with the new abs path (D-B2). Phase 9 README must document this; Phase 8's job is to ensure the re-render is idempotent and side-effect-free at the Task Scheduler level (which `-Force` guarantees). |

**Specifically NOT in this inventory:**
- ChromaDB / Mem0 / Redis — none in this project.
- n8n workflows / Datadog / Tailscale / Cloudflare Tunnel — none in this project.
- pm2 / launchd / systemd — Windows-only project; only Task Scheduler is in scope.
- egg-info / built wheels — pipx manages the wheel install; out of scope.

## Common Pitfalls

### Pitfall 1: Task Scheduler launches the task into `C:\Windows\System32` (or similar stripped cwd)
**What goes wrong:** Wrapper script runs but any relative path resolution (e.g., `Get-Content config.toml`) silently uses System32, fails, or worse, reads the wrong file.
**Why it happens:** Without `-WorkingDirectory` on `New-ScheduledTaskAction`, Task Scheduler picks an unpredictable cwd.
**How to avoid:** Always set `-WorkingDirectory $WrapperPath_directory` on the action. The wrapper itself uses `$env:LOCALAPPDATA` and the baked-in abs `{{WORK_JOURNAL_EXE}}` path — no relative paths anywhere. (Satisfies CWD-04.)
**Warning signs:** Task "completes successfully" in Task Scheduler UI but `state.json` doesn't advance.
[VERIFIED: Microsoft Learn `New-ScheduledTaskAction -WorkingDirectory`]

### Pitfall 2: Task Scheduler's PATH does not include `%LOCALAPPDATA%\GitHubCLI\` (or wherever Copilot CLI is)
**What goes wrong:** Wrapper invokes `work-journal run`; work-journal subprocess-invokes `copilot`; `copilot` not found; daily run fails.
**Why it happens:** Task Scheduler honors System PATH + the launching user's PATH, but `winget`-installed apps sometimes land in user-scoped dirs that aren't in System PATH and don't propagate cleanly to non-interactive contexts.
**How to avoid:** D-B3's `{{COPILOT_DIR}}` PATH prepend in the wrapper. Resolved at install-schedule time via `Path(shutil.which("copilot")).parent`.
**Warning signs:** Manual `copilot --version` from a regular shell works fine; daily run fails with `FileNotFoundError: copilot`.
[VERIFIED: v1 Phase 5 D-03 and pitfalls documented in v1 `05-RESEARCH.md` §8]

### Pitfall 3: `Principal.UserId` round-trips through SID and returns SAM name instead of `DOMAIN\user`
**What goes wrong:** Post-install assertion fails despite the task being correctly registered.
**Why it happens:** Some Windows builds resolve `New-ScheduledTaskPrincipal -UserId "DOMAIN\user"` to the underlying SID and re-emit as `user` when queried. v1 documented this for Mihir's specific corp environment.
**How to avoid:** D-D3's accept-both: `Principal.UserId ∈ {f"{USERDOMAIN}\\{USERNAME}", USERNAME}`.
**Warning signs:** Post-install assertion fails with `expected 'CORP\mihirheda' got 'mihirheda'` even though the task works correctly when run.
[CITED: v1 install.ps1 lines 220-239 comment block]

### Pitfall 4: PSGallery (`oneget.azureedge.net`) blocked by corp policy on first BurntToast install
**What goes wrong:** `Install-Module BurntToast` fails inside what teammates might think is install-schedule's responsibility.
**Why it happens:** Many corp networks block PowerShellGallery's CDN.
**How to avoid:** **Not Phase 8's problem** — D-D1 explicitly defers BurntToast install to Phase 9 `onboard.ps1`. Phase 8 install-schedule must NOT attempt `Install-Module`. Document in the assistant message back to the planner that this risk is consciously parked.
**Warning signs:** N/A for this phase if D-D1 is honored.

### Pitfall 5: Re-render of wrapper updates the file but the task Action.Arguments still points at the same path (good!) — but `-WorkingDirectory` might differ if scripts_dir changes
**What goes wrong:** Edge case — if `platformdirs` ever resolves differently between runs (e.g., user moves profile), the registered task's `-WorkingDirectory` is stale.
**Why it happens:** Profile relocation is rare but possible.
**How to avoid:** `-Force` re-registration is part of every install-schedule run, so the WorkingDirectory always reflects the current `scripts_dir`. As long as teammates re-run install-schedule after profile changes, no drift.
**Warning signs:** Daily run starts failing with cwd-related errors after a Windows reset/migrate.

### Pitfall 6: `subprocess.run` without `check=False` + manual error handling raises `CalledProcessError` instead of `WorkJournalError`
**What goes wrong:** Top-level handler in `cli/__init__.py` doesn't know how to handle `CalledProcessError` — it isn't routed through `_safe_notify`.
**How to avoid:** Always `check=False`, then explicit if-non-zero → `raise WorkJournalError(...)` in `_ps_invoke` (Pattern 3 above).
**Warning signs:** install-schedule failure produces a raw Python traceback instead of a Teams DM + Event Log entry.

### Pitfall 7: `importlib.resources.files("work_journal.resources.scripts")` returns a `Traversable`, not a `Path` — and `subprocess.run(... "-File", traversable)` may fail
**What goes wrong:** On a zip-installed wheel, `Traversable` is not a real on-disk path and PowerShell can't `-File` it.
**Why it happens:** pipx installs unzipped, so `files()` usually returns a real path, but the API doesn't guarantee it.
**How to avoid:** Use `importlib.resources.as_file(...)` context manager to get a guaranteed on-disk `Path` before passing to PowerShell:
```python
with importlib.resources.as_file(
    importlib.resources.files("work_journal.resources.scripts") / "install-tasks.ps1"
) as install_tasks_ps1:
    _ps_invoke(install_tasks_ps1, [...])
```
**Warning signs:** install-schedule fails on weird wheel installs with `Cannot find path '<MultiplexedPath ...>'`.
[VERIFIED: PEP 643 / `importlib.resources` docs — `as_file` is the documented bridge]

## Code Examples

### install-tasks.ps1 cmdlet incantation (D-A1 verbatim from v1 install.ps1 lines 158-216)
```powershell
# Source: scripts/install.ps1 lines 158-216 (v1 production-validated on Windows 11 Enterprise)
# Parameterized per D-A2 for Daily vs Heartbeat reuse.
param(
    [Parameter(Mandatory)][string]$TaskName,          # "Daily" or "Heartbeat"
    [Parameter(Mandatory)][string]$TriggerType,       # "Daily" or "Weekly"
    [string]$DayOfWeek = "Thursday",                  # only used when TriggerType=Weekly
    [Parameter(Mandatory)][string]$At,                # e.g. "17:30"
    [Parameter(Mandatory)][string]$WrapperPath,
    [Parameter(Mandatory)][string]$WorkingDirectory,
    [Parameter(Mandatory)][string]$Description
)
$ErrorActionPreference = 'Stop'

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
} elseif ($TriggerType -eq 'Weekly') {
    $trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek $DayOfWeek -At $At
} else {
    throw "Unknown TriggerType: $TriggerType"
}

Register-ScheduledTask -TaskPath '\WorkJournal\' -TaskName $TaskName `
    -Action $action -Trigger $trigger -Settings $settings -Principal $principal `
    -Description $Description -Force | Out-Null
```

### Post-install assertion block (D-D3 — emit at end of install-tasks.ps1 after BOTH tasks registered, OR run as a separate `assert-tasks.ps1` after both invocations)
```powershell
# Source: scripts/install.ps1 lines 220-239 (v1 verbatim, accepts both UserId forms)
$tasks = Get-ScheduledTask -TaskPath '\WorkJournal\' -ErrorAction Stop
if ($tasks.Count -ne 2) {
    throw "Expected 2 tasks under \WorkJournal\, found $($tasks.Count)"
}
$expectedLong  = "$env:USERDOMAIN\$env:USERNAME"
$expectedShort = "$env:USERNAME"
foreach ($t in $tasks) {
    $uid = $t.Principal.UserId
    if ($uid -ne $expectedLong -and $uid -ne $expectedShort) {
        throw "Task $($t.TaskName) Principal.UserId '$uid' is neither '$expectedLong' nor '$expectedShort'"
    }
    if ($t.Principal.LogonType -ne 'Interactive') {
        throw "Task $($t.TaskName) Principal.LogonType '$($t.Principal.LogonType)' is not 'Interactive'"
    }
}

Write-Output "Tasks registered:"
foreach ($t in $tasks) {
    $info = Get-ScheduledTaskInfo -TaskPath $t.TaskPath -TaskName $t.TaskName
    Write-Output ("  {0}{1}  NextRunTime: {2}" -f $t.TaskPath, $t.TaskName, $info.NextRunTime)
}
```

### uninstall-tasks.ps1 idempotent removal (D-A4)
```powershell
# Source: scripts/uninstall.ps1 v1 pattern
$ErrorActionPreference = 'Stop'
$removed = 0
foreach ($name in @('Daily', 'Heartbeat')) {
    $t = Get-ScheduledTask -TaskPath '\WorkJournal\' -TaskName $name -ErrorAction SilentlyContinue
    if ($null -ne $t) {
        Unregister-ScheduledTask -TaskPath '\WorkJournal\' -TaskName $name -Confirm:$false
        Write-Output "  removed \WorkJournal\$name"
        $removed++
    }
}
if ($removed -eq 0) {
    Write-Output "nothing to remove"
    exit 0
}

# Remove folder if empty (best-effort; ignore failure)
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
[Note: Task Scheduler PowerShell module has no `Remove-ScheduledTaskFolder`; folder deletion requires the Schedule.Service COM API. This is a known gap in the `ScheduledTasks` module. — VERIFIED: Microsoft Learn `ScheduledTasks` module command list contains no folder-removal cmdlet]

### run-daily.ps1.template after D-B3 rewrite
```powershell
# Source: D-B3 — rewrite of v1 scripts/run-daily.ps1; venv activation removed; no {{REPO_ROOT}}
$ErrorActionPreference = 'Stop'
$env:PATH = '{{COPILOT_DIR}};' + $env:PATH
& '{{WORK_JOURNAL_EXE}}' run
exit $LASTEXITCODE
```

### run-heartbeat.ps1.template after D-B3 rewrite (sketch — keep existing rc==3 BurntToast block)
```powershell
# Source: D-B3 — substitution changes only; BurntToast block preserved verbatim
$ErrorActionPreference = 'Stop'
$env:PATH = '{{COPILOT_DIR}};' + $env:PATH
& '{{WORK_JOURNAL_EXE}}' heartbeat
$rc = $LASTEXITCODE

if ($rc -eq 3) {
    $statePath = Join-Path $env:LOCALAPPDATA 'work-journal\state.json'
    try {
        Import-Module BurntToast -ErrorAction Stop
        New-BurntToastNotification `
            -Text "Work Journal heartbeat", `
                  "last_successful_run is stale (>7 days). Check $statePath."
    } catch {
        # BurntToast missing or unavailable — non-fatal; Event Log + Teams DM already fired from Python side
    }
}
exit $rc
```

### Python wrapper: `cli/install_schedule.py` module skeleton
```python
# Source: project convention — mirrors cli/init.py shape
from __future__ import annotations
import argparse
import importlib.resources
import shutil
import subprocess
from pathlib import Path

import platformdirs

from work_journal.config import Config
from work_journal.exceptions import WorkJournalError
from work_journal.obs.logging import get_logger
from work_journal.obs.run_id import run_id

_SCRIPTS_PKG = "work_journal.resources.scripts"


def add_subparser(subparsers: argparse._SubParsersAction) -> None:
    p = subparsers.add_parser(
        "install-schedule",
        help="Register Daily + Heartbeat Windows Scheduled Tasks under \\WorkJournal\\",
    )
    p.set_defaults(func=main)


def main(args: argparse.Namespace) -> int:
    log = get_logger(__name__).bind(run_id=run_id(), subcommand="install-schedule")
    log.info("install_schedule.invoked")
    # ... (Stage 1-4 from Pattern 1 above) ...
    return 0
```

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| v1: `scripts/install.ps1` invoked manually from repo root | v2: `work-journal install-schedule` invoked from any cwd | This phase | CWD-04 satisfied; teammates don't need to clone the repo. |
| v1: PS scripts rendered to `<repo>/scripts/` | v2: Templates packaged in wheel; rendered to `%LOCALAPPDATA%/work-journal/scripts/` | Phase 6 D-07 + Phase 8 D-B4 | Wheel-installable; sync-safe; no repo dependency. |
| v1: `pip install -e .` assumed; venv activation in wrapper | v2: `pipx install ./wheel`; no venv activation in wrapper (the exe shim handles it) | Phase 6 | Cleaner wrapper; portability across machines. |
| `appdirs` | `platformdirs` 4.9.6 | Project-wide since Phase 1 | Active maintenance; correct Windows behavior. |

**Deprecated/outdated:**
- `scripts/install.ps1` and `scripts/uninstall.ps1` — deleted by D-D4.
- Reliance on `Set-Location $PSScriptRoot` in wrappers — replaced by `-WorkingDirectory` on the action.

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | `schtasks.exe` would be a "quoting nightmare" relative to PowerShell cmdlets for `WakeToRun` + Interactive principal | Alternatives Considered | Low — D-A1 is locked regardless; this is rationale-only. |
| A2 | `pywin32` COM approach has no compensating advantage over `Register-ScheduledTask` | Alternatives Considered | Low — D-A1 locked. |
| A3 | Description fields set in `install-tasks.ps1` should use v2 voice ("Work Journal v2 daily ingest+summarize+write") | Runtime State Inventory § OS-registered state | Low — descriptions are cosmetic; planner picks final wording. |
| A4 | PowerShell 5.1 and PowerShell 7 both ship the `ScheduledTasks` module with identical cmdlet surface | Standard Stack § PowerShell module | Low-Medium — verified for cmdlet *names*; cmdlet *parameter sets* are stable in this module since Win8. |
| A5 | `importlib.resources.as_file()` bridge is required (vs. `files() / "x"` being safe to pass directly to subprocess) | Pitfall 7 | Low — using `as_file()` is always safe; if not strictly needed it costs nothing. |
| A6 | `New-BurntToastNotification` being missing at runtime won't cause the heartbeat task itself to exit non-zero (only the toast doesn't fire) | run-heartbeat.ps1.template sketch | Low — the `try { Import-Module BurntToast } catch { ... }` block in the template explicitly swallows the missing-module error. |

**Note:** No `[ASSUMED]` claims are load-bearing for the install-schedule design — they're all rationale-flavor or low-stakes implementation details. The core cmdlet incantation, the wrapper substitution pattern, the post-install assertion logic, and the uninstall idempotency check are all `[VERIFIED]` against v1 production code (`scripts/install.ps1` lines 158-246, `scripts/uninstall.ps1`).

## Open Questions

1. **Whether to keep the v1 rendered files at `scripts/run-daily.ps1` and `scripts/run-heartbeat.ps1` in-repo**
   - What we know: D-D4 deletes `scripts/install.ps1` + `scripts/uninstall.ps1`; CONTEXT says rendered wrappers are "low value either way" — leaving them is harmless, deleting them is cleaner.
   - What's unclear: Mihir's preference.
   - Recommendation: Planner deletes them as part of the same task that deletes `install.ps1`/`uninstall.ps1` (single hygiene wave) unless the user objects. Total LoC removed is trivial; cognitive clarity gain for future teammates is non-trivial.

2. **Whether the post-install assertion lives inside `install-tasks.ps1` (per-invocation; runs twice but only succeeds after the second invocation has completed) or in a separate `assert-tasks.ps1` invoked once by Python after both registrations**
   - What we know: D-D3 mandates the assertion exists; doesn't specify location.
   - What's unclear: Cleanest factoring.
   - Recommendation: Separate `assert-tasks.ps1` invoked once after the two `install-tasks.ps1` calls. Reasons: (a) the assertion can't succeed after only the first task is registered (count != 2 would fail mid-pipeline); (b) keeps each PS script single-purpose; (c) makes integration tests easier (you can mock or skip the assertion separately).

3. **Whether `cli/__init__.py` should add `install-schedule` / `uninstall-schedule` to `INTERACTIVE_SUBCOMMANDS`**
   - What we know: CONTEXT says "they're scriptable" → likely no.
   - What's unclear: Whether the Phase 9 `onboard.ps1` orchestrator needs TTY behavior (e.g., interactive prompts on assertion failure).
   - Recommendation: Do NOT add to `INTERACTIVE_SUBCOMMANDS`. Phase 9 orchestrator handles its own UX; install-schedule itself should be silent-on-success, structured-error-on-failure.

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| `powershell.exe` (Windows PowerShell 5.1) | All PS shell-outs | ✓ (Windows 11 ships it) | 5.1.x | PowerShell 7 (`pwsh.exe`) works too if user has it; cmdlet API is identical for this module |
| `ScheduledTasks` PowerShell module | `New-ScheduledTask*`, `Register-ScheduledTask`, `Get-ScheduledTask`, `Unregister-ScheduledTask` | ✓ (built-in since Win8) | n/a | None — module is required; if missing, environment is fundamentally broken |
| `work-journal.exe` (pipx-installed shim) | D-B2 abs path resolution; D-D2 pre-flight | Depends on whether teammate has run `pipx install ./wheel` | n/a | Pre-flight raises `WorkJournalError` with `pipx install ./wheel` remediation |
| `copilot.exe` (GitHub Copilot CLI) | D-B3 `{{COPILOT_DIR}}` PATH augmentation; D-D2 pre-flight | Depends on whether teammate has run `winget install GitHub.cli` + extension | n/a | Pre-flight raises `WorkJournalError` with `winget install GitHub.cli` remediation; Phase 9 `onboard.ps1` covers this |
| `BurntToast` PowerShell module | Heartbeat wrapper rc==3 toast | Not required for install-schedule itself | n/a | Phase 9 `onboard.ps1` installs; runtime missing is non-fatal (template swallows ImportModule error) |
| `winget` | NOT needed by install-schedule (D-D1 narrow scope) | n/a | n/a | n/a |
| `az` CLI | NOT needed by install-schedule (D-D1 narrow scope) | n/a | n/a | n/a |
| Network connectivity | NOT needed by install-schedule (purely local Task Scheduler ops) | n/a | n/a | n/a |
| Admin elevation | NOT needed (`-RunLevel Limited` per v1; user-scope tasks under `\WorkJournal\`) | n/a | n/a | n/a |

**Missing dependencies with no fallback:** None for install-schedule itself; everything bails cleanly via `WorkJournalError`.

**Missing dependencies with fallback:** BurntToast (runtime-only, heartbeat-only, non-fatal).

## Validation Architecture

### Test Framework
| Property | Value |
|----------|-------|
| Framework | `pytest` (project-locked) |
| Config file | `pyproject.toml` `[tool.pytest.ini_options]` (existing) |
| Quick run command | `pytest tests/test_install_schedule.py tests/test_uninstall_schedule.py -x` |
| Full suite command | `pytest -x` |

### Phase Requirements → Test Map

| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|-------------|
| CWD-04 | Wrapper script's `-WorkingDirectory` is the abs path of `scripts_dir`; `work-journal.exe` invocation uses the abs path from `shutil.which` | unit (mock `shutil.which`, `subprocess.run`, assert args passed to `install-tasks.ps1` include `-WorkingDirectory <abs>` and `-WrapperPath` points at the rendered abs path) | `pytest tests/test_install_schedule.py::test_cwd_04_absolute_paths_passed_to_ps -x` | ❌ Wave 0 |
| SCHED-01 | `install-schedule` invokes `install-tasks.ps1` with `-TriggerType Daily -At <config.schedule.daily_time>` | unit (mock subprocess; assert call args) | `pytest tests/test_install_schedule.py::test_sched_01_daily_task_registered -x` | ❌ Wave 0 |
| SCHED-02 | install-tasks.ps1 invocation includes the abs `work-journal.exe` baked into rendered wrapper; rendered wrapper sets `StartWhenAvailable`/`WakeToRun`/`Interactive` via the PS script (verified by inspecting the PS script body has correct cmdlet args, since we can't actually register in CI) | unit (open `install-tasks.ps1` resource, regex-assert `StartWhenAvailable`, `WakeToRun`, `LogonType Interactive`; unit test renders wrapper and asserts content contains the abs `work-journal.exe` path) | `pytest tests/test_install_schedule.py::test_sched_02_settings_and_principal -x` | ❌ Wave 0 |
| SCHED-03 | `install-schedule` invokes `install-tasks.ps1` a SECOND time with `-TriggerType Weekly -DayOfWeek Thursday -At <same daily_time>` | unit (mock subprocess; assert TWO calls with expected param sets) | `pytest tests/test_install_schedule.py::test_sched_03_heartbeat_weekly_thursday -x` | ❌ Wave 0 |
| SCHED-04 | `uninstall-schedule` invokes `uninstall-tasks.ps1`; the PS script's per-task `Get-ScheduledTask -ErrorAction SilentlyContinue` branch handles both-present, one-present, both-absent without raising | unit on Python side (mock subprocess returning each scenario's stdout/rc); regex-inspect `uninstall-tasks.ps1` to verify `-ErrorAction SilentlyContinue` is present on every `Get-ScheduledTask` call and `Unregister-ScheduledTask` is conditional | `pytest tests/test_uninstall_schedule.py::test_sched_04_safe_when_absent -x` | ❌ Wave 0 |
| SCHED-05 | install-tasks.ps1 uses `Register-ScheduledTask -Force` (idempotent in-place replace) | unit (regex `install-tasks.ps1` for `Register-ScheduledTask.*-Force`) | `pytest tests/test_install_schedule.py::test_sched_05_idempotent_register_force -x` | ❌ Wave 0 |

**Manual-only checks (require real Windows Task Scheduler):**
- End-to-end registration on Mihir's laptop: run `work-journal install-schedule`, then verify in `taskschd.msc` that both `\WorkJournal\Daily` and `\WorkJournal\Heartbeat` exist with correct triggers, principal, and settings. (CONTEXT SC #1.)
- End-to-end uninstall: run `work-journal uninstall-schedule`, verify `\WorkJournal\` folder is empty/removed.
- Cutover from v1 tasks: confirm `-Force` replaces v1 `\WorkJournal\Daily` + `\WorkJournal\Heartbeat` in-place without producing duplicates.

Justification for manual-only: PyTest cannot register real Scheduled Tasks in CI without admin context and Windows-only runner; the unit tests above cover the Python-PS boundary and the PS script content; the manual smoke test confirms the integration actually works on the target environment.

### Sampling Rate
- **Per task commit:** `pytest tests/test_install_schedule.py tests/test_uninstall_schedule.py -x` (< 5 seconds, no subprocess actually runs — all mocked)
- **Per wave merge:** `pytest -x` (full suite)
- **Phase gate:** Full suite green + manual smoke (`work-journal install-schedule` on Mihir's laptop, verify `taskschd.msc`, then `work-journal uninstall-schedule`, verify removal) before `/gsd-verify-work`

### Wave 0 Gaps
- [ ] `tests/test_install_schedule.py` — covers CWD-04, SCHED-01, SCHED-02, SCHED-03, SCHED-05
- [ ] `tests/test_uninstall_schedule.py` — covers SCHED-04
- [ ] `tests/conftest.py` — add shared fixture for mocking `subprocess.run` returning structured `CompletedProcess` with configurable stdout/rc (likely already exists from earlier phases; verify)
- [ ] Test resource access: tests need to read the actual `install-tasks.ps1` / `uninstall-tasks.ps1` content via `importlib.resources` to regex-assert cmdlet usage; no new fixture needed — `importlib.resources.files("work_journal.resources.scripts").read_text(...)` works in tests
- Framework install: none (pytest already in dev deps)

## Security Domain

### Applicable ASVS Categories

| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V2 Authentication | no | install-schedule does not authenticate; no user credentials handled |
| V3 Session Management | no | No sessions |
| V4 Access Control | yes (low) | `-LogonType Interactive -RunLevel Limited` ensures tasks run as the invoking user with non-elevated privileges; matches v1 |
| V5 Input Validation | yes | `schedule.daily_time` validated by pydantic + `_SCHEDULE_TIME_RE` (HH:MM zero-padded 24h) in Phase 7; `shutil.which` returns either a real path or None (no injection vector); task names are hardcoded literals (`Daily`, `Heartbeat`) — not user-derived |
| V6 Cryptography | no | No crypto operations |
| V10 Malicious Code | yes | Packaged PS scripts ship inside the wheel and are read via `importlib.resources` from the install — not downloaded at runtime, not user-supplied; tamper surface is the wheel itself (out of scope for this phase) |
| V12 File / Resources | yes | Atomic write pattern prevents partial-write corruption; `%LOCALAPPDATA%` is user-scoped — no cross-user file leak |

### Known Threat Patterns for Python-shells-out-to-PowerShell on Windows

| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| Command injection via `subprocess` | Tampering | List-form args, `shell=False` (Python default); never `shell=True`; never interpolate user-derived strings into the command list. All inputs to `_ps_invoke` are either project literals or pydantic-validated config values. |
| PowerShell execution policy bypass abuse | Elevation of Privilege | `-ExecutionPolicy Bypass -File <path>` is scoped to ONE invocation; doesn't change machine policy. The script being invoked ships in the wheel (signed by whatever the distribution channel signs, out of scope for Phase 8). |
| Path traversal in template substitution | Tampering | `{{WORK_JOURNAL_EXE}}` and `{{COPILOT_DIR}}` come from `shutil.which` which returns absolute, resolved paths — no `..` injection possible. |
| Scheduled Task running as SYSTEM unintentionally | Elevation of Privilege | Explicit `-LogonType Interactive -RunLevel Limited`; refuses to register as SYSTEM. Verified by D-D3 assertion. |
| Symlink attack on `%LOCALAPPDATA%/work-journal/scripts/` | Tampering | `%LOCALAPPDATA%` is user-scope; only the same user can write there. Atomic `Path.replace` is symlink-aware. |
| Race between render and subprocess (TOCTOU on wrapper file) | Tampering | The wrapper path is absolute and stable across the entire install-schedule run; no time window where another writer could replace it before `Register-ScheduledTask` reads it (the action stores the path string, not the file content — file content is read at task run time). |

**No high-severity threats identified for this phase.** All ASVS controls reduce to "follow project conventions already established in earlier phases."

## Sources

### Primary (HIGH confidence)
- `scripts/install.ps1` lines 158-246 (v1 production-validated installer; source of D-A1, D-A3, D-D3 incantations)
- `scripts/uninstall.ps1` (v1; source of D-A4 idempotency pattern)
- `src/work_journal/state/store.py` (project atomic-write pattern)
- `src/work_journal/cli/init.py` (project subcommand + `importlib.resources` pattern)
- `src/work_journal/config.py` (`Config.load()` entry; pydantic v2 schema)
- `src/work_journal/exceptions.py` (`WorkJournalError`, `ConfigMissing`, `ConfigInvalid`)
- Microsoft Learn `ScheduledTasks` PowerShell module: cmdlet reference for `New-ScheduledTaskAction`, `New-ScheduledTaskTrigger`, `New-ScheduledTaskSettingsSet`, `New-ScheduledTaskPrincipal`, `Register-ScheduledTask`, `Get-ScheduledTask`, `Unregister-ScheduledTask` — confirms `-Force` does in-place replace; `-WorkingDirectory` on action sets cwd; `-LogonType Interactive` is the documented user-session value
- `.planning/REQUIREMENTS.md` (CWD-04, SCHED-01..05 verbatim text)
- `.planning/phases/08-scheduler-registration-subcommand/08-CONTEXT.md` (all decisions D-A1..D-D4)
- `.planning/phases/06-wheel-portable-config-foundation/06-CONTEXT.md` (Phase 6 D-07 template relocation; D-13 `schedule.daily_time` field)
- `.planning/phases/07-init-wizard/07-CONTEXT.md` (Phase 7 `_SCHEDULE_TIME_RE` validation)

### Secondary (MEDIUM confidence)
- `.planning/milestones/v1.0/phases/05-deployment-polish/05-CONTEXT.md` (v1 Phase 5 decisions: D-03 wrapper rationale, D-04 \WorkJournal\ folder, D-08 BurntToast rc==3, D-09 Thursday, D-11 uninstall minimalism)
- `.planning/milestones/v1.0/phases/05-deployment-polish/05-RESEARCH.md` §8 (validated 11-step install sequence; PSGallery/oneget pitfalls)
- PEP 643 / `importlib.resources` docs (`as_file()` bridge for on-disk path access)

### Tertiary (LOW confidence)
- None — every claim in this research traces to either project code, project docs, locked CONTEXT decisions, or Microsoft Learn cmdlet reference.

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH — every component is stdlib or already locked in `pyproject.toml`; no new deps.
- Architecture: HIGH — directly mirrors validated v1 implementation; integration boundaries are existing project seams.
- Pitfalls: HIGH — pitfalls 1-3 are documented in v1 production code; pitfalls 4-7 are well-known PowerShell/Python integration gotchas.
- PowerShell cmdlets: HIGH — verified against Microsoft Learn `ScheduledTasks` module reference.
- v1→v2 cutover safety: HIGH — same task path, same task names, `-Force` semantics guarantee in-place replace.
- Test strategy: MEDIUM-HIGH — unit tests cover the Python-PS boundary; real Task Scheduler integration is intentionally manual (CI cannot register real tasks).

**Research date:** 2026-05-19
**Valid until:** 2026-06-19 (30 days — stack is mature/stable; `ScheduledTasks` cmdlets unchanged since Win8; project conventions established in earlier phases)
