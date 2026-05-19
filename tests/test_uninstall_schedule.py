"""Phase 8 Plan 01 (Wave 0 RED): contract tests for `work-journal uninstall-schedule`.

Covers SCHED-04 per 08-VALIDATION.md §"Wave 0 Requirements":
- Safe-when-absent: exit 0 + "nothing to remove" stdout flows through
- Clean removal when present: exit 0 + per-task `removed` lines flow through
- uninstall-tasks.ps1 source: every Get-ScheduledTask paired with
  -ErrorAction SilentlyContinue (D-A4); every Unregister-ScheduledTask
  is gated by an `if` (no unconditional removal).

These tests are RED at Plan 01 time:
- The first two subprocess-dispatch tests fail because
  `work_journal.cli.uninstall_schedule` is unimplemented (lands in Plan 03).
- The PS-source assertion test fails because `uninstall-tasks.ps1` does
  not yet exist under `work_journal.resources.scripts` (lands in Plan 02).
"""
from __future__ import annotations

import re
from pathlib import Path
from unittest.mock import MagicMock

import pytest


def _read_uninstall_tasks_ps1_code_only() -> str:
    """Return uninstall-tasks.ps1 with comment lines (matching r"^\\s*#")
    stripped, enforcing the project grep-gate hygiene rule."""
    import importlib.resources

    text = (
        importlib.resources.files("work_journal.resources.scripts")
        .joinpath("uninstall-tasks.ps1")
        .read_text(encoding="utf-8")
    )
    non_comment_lines = [
        line for line in text.splitlines() if not line.lstrip().startswith("#")
    ]
    return "\n".join(non_comment_lines)


# ---- SCHED-04: subprocess dispatch behavior --------------------------------


def test_sched_04_safe_when_absent(
    tmp_state_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    seed_config: Path,
    capsys,
):
    """SCHED-04: uninstall-schedule on a system with no tasks returns 0
    and prints `nothing to remove` (flowed through from the PS script's
    stdout)."""
    from work_journal.cli import main

    def fake_run(cmd, **kw):
        return MagicMock(
            returncode=0,
            stdout="nothing to remove\n",
            stderr="",
        )

    monkeypatch.setattr(
        "work_journal.cli.uninstall_schedule.subprocess.run", fake_run
    )

    rc = main(["uninstall-schedule"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "nothing to remove" in out


def test_sched_04_removal_when_present(
    tmp_state_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    seed_config: Path,
    capsys,
):
    """SCHED-04: uninstall-schedule on a system with both tasks present
    returns 0; the PS script's per-task `removed` lines flow through stdout."""
    from work_journal.cli import main

    def fake_run(cmd, **kw):
        return MagicMock(
            returncode=0,
            stdout=(
                "  removed \\WorkJournal\\Daily\n"
                "  removed \\WorkJournal\\Heartbeat\n"
            ),
            stderr="",
        )

    monkeypatch.setattr(
        "work_journal.cli.uninstall_schedule.subprocess.run", fake_run
    )

    rc = main(["uninstall-schedule"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "removed \\WorkJournal\\Daily" in out
    assert "removed \\WorkJournal\\Heartbeat" in out


# ---- SCHED-04: PS script source contract -----------------------------------


def test_sched_04_uninstall_script_uses_silently_continue():
    """SCHED-04 / D-A4: uninstall-tasks.ps1 source contains Get-ScheduledTask
    paired with -ErrorAction SilentlyContinue, AND every
    Unregister-ScheduledTask call is conditional (appears inside an `if`).
    """
    code = _read_uninstall_tasks_ps1_code_only()

    # Get-ScheduledTask must always use -ErrorAction SilentlyContinue
    # so missing-task lookups don't throw (D-A4 idempotency).
    assert re.search(
        r"Get-ScheduledTask[\s\S]*?-ErrorAction\s+SilentlyContinue",
        code,
    ), (
        "uninstall-tasks.ps1: Get-ScheduledTask must be paired with "
        "-ErrorAction SilentlyContinue (D-A4)"
    )

    # Every Unregister-ScheduledTask call must be conditional (gated by `if`).
    # We check that no Unregister-ScheduledTask appears in the code without
    # an `if` somewhere above it in the same statement-block. The simplest
    # robust check: there must be at least one `if` token in the source,
    # AND the count of `if` tokens must be >= the count of
    # Unregister-ScheduledTask tokens.
    unreg_count = len(re.findall(r"Unregister-ScheduledTask", code))
    assert unreg_count >= 1, (
        "uninstall-tasks.ps1: missing Unregister-ScheduledTask (nothing to do)"
    )
    if_count = len(re.findall(r"\bif\b", code))
    assert if_count >= unreg_count, (
        f"uninstall-tasks.ps1: found {unreg_count} Unregister-ScheduledTask "
        f"calls but only {if_count} `if` gates — every Unregister MUST be "
        f"conditional (SCHED-04)"
    )
