"""`work-journal uninstall-schedule`: single PS shell-out to uninstall-tasks.ps1.

Minimalist counterpart to install_schedule.py:
  - No Config.load() pre-flight (D-A4 — uninstall must succeed even when config
    is broken; the PS script handles missing-task lookups safely).
  - No shutil.which() — uninstall does not invoke work-journal.exe or copilot.exe.
  - Just shell uninstall-tasks.ps1 once; print its stdout verbatim so the user
    sees per-task `removed \\WorkJournal\\Daily` lines (or `nothing to remove`).

The PS script (Plan 02 / uninstall-tasks.ps1) pairs every Get-ScheduledTask with
-ErrorAction SilentlyContinue and gates every Unregister-ScheduledTask behind an
`if`, so the safe-when-absent path returns rc=0 + "nothing to remove" stdout.

Per plan §Task 2 action: we define a LOCAL `_ps_invoke` here (small duplication
vs. cross-importing from install_schedule) so the test's monkeypatch target
`work_journal.cli.uninstall_schedule.subprocess.run` hits the actual call site.
"""
from __future__ import annotations

import importlib.resources
import subprocess
from pathlib import Path

from work_journal.exceptions import WorkJournalError
from work_journal.obs import get_logger

_SCRIPTS_PKG = "work_journal.resources.scripts"


def _ps_invoke(script_path: Path, args: list[str]) -> str:
    """Local copy of install_schedule._ps_invoke to keep the test seam at this module.

    Tests monkeypatch `work_journal.cli.uninstall_schedule.subprocess.run`; that
    name only resolves to a real call site if subprocess.run is invoked from
    this module's namespace. Cross-importing _ps_invoke from install_schedule
    would route the actual subprocess.run call through install_schedule's
    module namespace, defeating the monkeypatch.

    Same conventions as install_schedule._ps_invoke: list-form argv,
    shell=False, encoding=utf-8, check=False with manual non-zero handling
    that surfaces stderr in the WorkJournalError message.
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
        err = (proc.stderr or "").strip() or (proc.stdout or "").strip()
        raise WorkJournalError(
            f"PowerShell script {script_path.name} exited {proc.returncode}: {err}"
        )
    return proc.stdout or ""


def cmd_uninstall_schedule(run_id: str) -> int:
    """Implement uninstall-schedule subcommand. Returns 0 on success.

    No pre-flight (D-A4 minimalism). Just shell uninstall-tasks.ps1 once,
    log whether anything was removed, print stdout verbatim, return 0.
    """
    log = get_logger(__name__).bind(run_id=run_id, subcommand="uninstall-schedule")
    log.info("uninstall_schedule.invoked")

    scripts_pkg = importlib.resources.files(_SCRIPTS_PKG)
    with importlib.resources.as_file(scripts_pkg / "uninstall-tasks.ps1") as ps:
        stdout = _ps_invoke(ps, [])

    if "nothing to remove" in stdout:
        log.info("uninstall_schedule.no_tasks")
    else:
        log.info("uninstall_schedule.tasks_removed")

    print(stdout, end="")
    return 0
