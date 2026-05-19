"""`work-journal install-schedule`: pre-flight → render → register Daily → register Heartbeat → assert.

Composition layer over the Wave-1 PowerShell resources (Plan 08-02):
  - install-tasks.ps1  : parameterized Register-ScheduledTask -Force
  - assert-tasks.ps1   : post-install \\WorkJournal\\ folder assertion
  - run-daily.ps1.template / run-heartbeat.ps1.template : wrapper templates

Pipeline (per 08-03-PLAN.md):
  1. Pre-flight (D-D2): Config.load() + shutil.which("work-journal") + shutil.which("copilot");
     each missing-binary case raises WorkJournalError with named remediation.
  2. Render (D-B3/D-B4): substitute {{WORK_JOURNAL_EXE}} / {{COPILOT_DIR}} into the two
     templates; atomic temp+os.replace write under platformdirs.user_data_dir/scripts.
  3. Register Daily (D-A1/D-A2): shell install-tasks.ps1 with the Daily argv shape.
  4. Register Heartbeat (D-C1): shell install-tasks.ps1 again with the Heartbeat argv shape
     (Weekly / Thursday / same -At as the Daily task).
  5. Assert (D-D3): shell assert-tasks.ps1 once; print its stdout verbatim so a humans
     sees the "Tasks registered:" summary on success.

Failure handling: any non-zero PS exit (or PS process exception) raises WorkJournalError
which the cli/__init__.py top-level handler routes through the failure-notify ladder
(Phase 1 pattern). Same module-level `subprocess`/`shutil`/`platformdirs` imports so
tests can monkeypatch them at `work_journal.cli.install_schedule.<name>` paths.
"""
from __future__ import annotations

import importlib.resources
import os
import shutil
import subprocess
from pathlib import Path

import platformdirs

from work_journal.config import Config
from work_journal.exceptions import WorkJournalError
from work_journal.obs import get_logger

# ---------------------------------------------------------------------------
# Module-level constants (test seam: monkeypatch the module attributes, not
# the underlying packages — same convention as init.py / bootstrap.py).
# ---------------------------------------------------------------------------

_SCRIPTS_PKG = "work_journal.resources.scripts"

# Task descriptions per RESEARCH §Runtime State Inventory A3.
_DAILY_DESCRIPTION = "Work Journal v2 — daily ingest + summarize + write"
_HEARTBEAT_DESCRIPTION = (
    "Work Journal v2 — weekly heartbeat (last_successful_run staleness check)"
)


# ---------------------------------------------------------------------------
# Helpers (module-level so tests can monkeypatch on the module attribute path)
# ---------------------------------------------------------------------------


def _scripts_dir() -> Path:
    """Return %LOCALAPPDATA%/work-journal/scripts (de-doubled per state/store.py).

    `appauthor=False` is load-bearing — without it platformdirs doubles the
    appname on Windows (`work-journal/work-journal/scripts`). Tests assert the
    de-doubled path via `Path(platformdirs.user_data_dir("work-journal", appauthor=False)) / "scripts"`.
    """
    return Path(platformdirs.user_data_dir("work-journal", appauthor=False)) / "scripts"


def _render_template(template_name: str, dest: Path, subs: dict[str, str]) -> None:
    """Read a packaged .ps1.template, substitute {{TOKEN}} placeholders, write atomically.

    Read via `importlib.resources.files(_SCRIPTS_PKG).joinpath(...).read_text` (no
    `as_file` needed for read-only template body access). Write via the standard
    project temp+fsync+os.replace pattern mirrored from state/store.py:78-88.
    """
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


def _ps_invoke(script_path: Path, args: list[str]) -> str:
    """Shell `powershell.exe -NoProfile -ExecutionPolicy Bypass -File <script_path> [args...]`.

    Conventions (RESEARCH Pitfalls 6 + 7):
      - List-form argv, shell=False (Python default) — no quoting/injection vectors.
      - `encoding="utf-8"` — Windows default cp1252 mangles unicode in PS stderr.
      - `check=False` + manual non-zero handling — `check=True` raises a generic
        CalledProcessError that swallows stderr; we want the stderr text in the
        WorkJournalError message so the failure-notify ladder surfaces it.

    Returns: captured stdout (UTF-8 decoded) on success.
    Raises: WorkJournalError on non-zero exit, carrying script name + stderr.
    """
    proc = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script_path),
            *args,
        ],
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    if proc.returncode != 0:
        # Prefer stderr (PS writes errors there); fall back to stdout for scripts
        # that emit Write-Host before crashing.
        err = (proc.stderr or "").strip() or (proc.stdout or "").strip()
        raise WorkJournalError(
            f"PowerShell script {script_path.name} exited {proc.returncode}: {err}"
        )
    return proc.stdout or ""


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def cmd_install_schedule(run_id: str) -> int:
    """Implement install-schedule subcommand. Returns 0 on success.

    Lets WorkJournalError subclasses (ConfigMissing / ConfigInvalid / MissingEnvVar
    from Config.load) propagate to cli/__init__.py:262 so the failure-notify ladder
    fires uniformly. Same shape as cmd_bootstrap(run_id) for symmetric dispatch
    in Plan 04.
    """
    log = get_logger(__name__).bind(run_id=run_id, subcommand="install-schedule")
    log.info("install_schedule.invoked")

    # --- 1. Pre-flight (D-D2) -------------------------------------------------
    # Config.load() raises ConfigMissing / ConfigInvalid / MissingEnvVar — let them
    # propagate to the central handler so the user gets a uniform error surface.
    cfg = Config.load()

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
    log.info(
        "install_schedule.preflight_passed",
        work_journal_exe=wj_exe,
        copilot_dir=copilot_dir,
    )

    # --- 2. Render wrappers (D-B3 / D-B4) ------------------------------------
    scripts_dir = _scripts_dir()
    scripts_dir.mkdir(parents=True, exist_ok=True)
    subs = {"WORK_JOURNAL_EXE": wj_exe, "COPILOT_DIR": copilot_dir}
    daily_wrapper = scripts_dir / "run-daily.ps1"
    heartbeat_wrapper = scripts_dir / "run-heartbeat.ps1"
    _render_template("run-daily.ps1.template", daily_wrapper, subs)
    _render_template("run-heartbeat.ps1.template", heartbeat_wrapper, subs)
    log.info("install_schedule.wrappers_rendered", scripts_dir=str(scripts_dir))

    # --- 3 + 4. Register Daily + Heartbeat (D-A1/D-A2 + D-C1) ----------------
    # Single `as_file` context covers both invocations — install-tasks.ps1 is
    # parameterized so a re-invoke with different argv produces the second task.
    scripts_pkg = importlib.resources.files(_SCRIPTS_PKG)
    with importlib.resources.as_file(scripts_pkg / "install-tasks.ps1") as install_ps:
        # Daily task — SCHED-01 / CWD-04
        _ps_invoke(
            install_ps,
            [
                "-TaskName", "Daily",
                "-TriggerType", "Daily",
                "-At", cfg.schedule.daily_time,
                "-WrapperPath", str(daily_wrapper),
                "-WorkingDirectory", str(scripts_dir),
                "-Description", _DAILY_DESCRIPTION,
            ],
        )
        # Heartbeat task — SCHED-03 / D-C1 (Weekly / Thursday / same -At)
        _ps_invoke(
            install_ps,
            [
                "-TaskName", "Heartbeat",
                "-TriggerType", "Weekly",
                "-DayOfWeek", "Thursday",
                "-At", cfg.schedule.daily_time,
                "-WrapperPath", str(heartbeat_wrapper),
                "-WorkingDirectory", str(scripts_dir),
                "-Description", _HEARTBEAT_DESCRIPTION,
            ],
        )
    log.info("install_schedule.tasks_registered")

    # --- 5. Post-install assertion (D-D3) ------------------------------------
    # Separate script per RESEARCH Open Q 2 — the assertion cannot succeed
    # mid-pipeline when only one of the two tasks is registered. Print stdout
    # verbatim so the user sees the "Tasks registered:" summary on success.
    with importlib.resources.as_file(scripts_pkg / "assert-tasks.ps1") as assert_ps:
        stdout = _ps_invoke(assert_ps, [])
    print(stdout, end="")
    log.info("install_schedule.assertion_passed")

    return 0
