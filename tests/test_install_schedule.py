"""Phase 8 Plan 01 (Wave 0 RED): contract tests for `work-journal install-schedule`.

Covers per 08-VALIDATION.md §"Wave 0 Requirements":
- CWD-04   absolute paths (no `cd`) passed to powershell.exe via -WrapperPath / -WorkingDirectory
- SCHED-01 Daily task registration argv shape (Daily / -TriggerType Daily / -At HH:MM)
- SCHED-02 -StartWhenAvailable + -WakeToRun + -LogonType Interactive + -RunLevel Limited
           in install-tasks.ps1 source AND abs work-journal.exe path baked into rendered run-daily.ps1
- SCHED-03 Heartbeat task registration argv shape (Weekly / Thursday / same -At)
- SCHED-05 Idempotent re-register via `Register-ScheduledTask -Force`

These tests are RED at Plan 01 time:
- SCHED-02 / SCHED-05 fail because `install-tasks.ps1` does not yet exist
  under `work_journal.resources.scripts` (lands in Plan 02).
- CWD-04 / SCHED-01 / SCHED-03 fail because `work_journal.cli.install_schedule`
  is unimplemented (lands in Plan 03).

Per the project grep-gate hygiene rule, PowerShell comment lines (matching
the regex r"^\\s*#") are stripped before counting code-token occurrences.
"""
from __future__ import annotations

import re
from pathlib import Path
from unittest.mock import MagicMock

import pytest


# ---- helpers ----------------------------------------------------------------


def _read_install_tasks_ps1_code_only() -> str:
    """Return install-tasks.ps1 with comment lines (matching r"^\\s*#") stripped.

    Stripping comments before code-token assertions enforces the grep-gate
    hygiene rule (a `# -Force` in a comment must NOT satisfy a `-Force`
    requirement).
    """
    import importlib.resources

    text = (
        importlib.resources.files("work_journal.resources.scripts")
        .joinpath("install-tasks.ps1")
        .read_text(encoding="utf-8")
    )
    non_comment_lines = [
        line for line in text.splitlines() if not line.lstrip().startswith("#")
    ]
    return "\n".join(non_comment_lines)


def _read_run_daily_template() -> str:
    """Return rendered run-daily.ps1 contents after install-schedule has
    written it under platformdirs.user_data_dir/scripts. Helper used by
    SCHED-02 to assert the abs work-journal.exe path is baked in."""
    import platformdirs

    scripts_dir = Path(
        platformdirs.user_data_dir("work-journal", appauthor=False)
    ) / "scripts"
    return (scripts_dir / "run-daily.ps1").read_text(encoding="utf-8")


def _capture_calls(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """Monkeypatch work_journal.cli.install_schedule.subprocess.run to
    capture argv lists and return a successful CompletedProcess shim.

    Returns the live list — append-only as the SUT runs.
    """
    calls: list[list[str]] = []

    def fake_run(cmd, **kw):
        calls.append(list(cmd))
        return MagicMock(
            returncode=0,
            stdout="Tasks registered:\n  \\WorkJournal\\Daily NextRunTime: ...\n",
            stderr="",
        )

    monkeypatch.setattr(
        "work_journal.cli.install_schedule.subprocess.run", fake_run
    )
    return calls


# ---- CWD-04 ----------------------------------------------------------------


def test_cwd_04_absolute_paths_passed_to_ps(
    tmp_state_dir: Path,
    fake_pipx_paths: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    seed_config: Path,
):
    """CWD-04: install-schedule passes an absolute -WrapperPath under
    platformdirs.user_data_dir/scripts AND a -WorkingDirectory equal to that
    scripts dir. Rendered run-daily.ps1 contains the absolute work-journal.exe
    path baked in (no `cd`, no relative paths)."""
    from work_journal.cli import main

    calls = _capture_calls(monkeypatch)
    rc = main(["install-schedule"])
    assert rc == 0

    # Find at least one call with -WrapperPath + -WorkingDirectory
    wrapper_calls = [c for c in calls if "-WrapperPath" in c]
    assert wrapper_calls, f"No -WrapperPath call captured. calls={calls!r}"

    import platformdirs

    expected_scripts_dir = (
        Path(platformdirs.user_data_dir("work-journal", appauthor=False))
        / "scripts"
    )

    for call in wrapper_calls:
        wp_idx = call.index("-WrapperPath") + 1
        wrapper_path = Path(call[wp_idx])
        # Must be absolute
        assert wrapper_path.is_absolute(), f"-WrapperPath not absolute: {wrapper_path}"
        # Must live under platformdirs scripts dir
        assert str(wrapper_path).startswith(str(expected_scripts_dir)), (
            f"-WrapperPath {wrapper_path} not under {expected_scripts_dir}"
        )

        assert "-WorkingDirectory" in call, (
            f"-WorkingDirectory missing from call: {call!r}"
        )
        wd_idx = call.index("-WorkingDirectory") + 1
        working_dir = Path(call[wd_idx])
        assert working_dir == expected_scripts_dir, (
            f"-WorkingDirectory {working_dir} != {expected_scripts_dir}"
        )

    # Rendered run-daily.ps1 must contain the abs work-journal.exe path
    rendered = _read_run_daily_template()
    assert fake_pipx_paths["work-journal"] in rendered, (
        f"Rendered run-daily.ps1 missing baked abs path "
        f"{fake_pipx_paths['work-journal']!r}: {rendered!r}"
    )


# ---- SCHED-01 ---------------------------------------------------------------


def test_sched_01_daily_task_registered(
    tmp_state_dir: Path,
    fake_pipx_paths: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    seed_config: Path,
):
    """SCHED-01: install-schedule invokes install-tasks.ps1 with
    -TaskName Daily -TriggerType Daily -At <config.schedule.daily_time>."""
    from work_journal.cli import main

    calls = _capture_calls(monkeypatch)
    rc = main(["install-schedule"])
    assert rc == 0

    # Find the Daily-task call: must have both -TaskName and Daily AND -TriggerType Daily
    daily_calls = [
        c
        for c in calls
        if "-TaskName" in c
        and "Daily" in c
        and "-TriggerType" in c
        and c[c.index("-TriggerType") + 1] == "Daily"
    ]
    assert daily_calls, (
        f"No Daily-task -TaskName Daily / -TriggerType Daily call captured. "
        f"calls={calls!r}"
    )
    call = daily_calls[0]

    # -TaskName Daily
    tn_idx = call.index("-TaskName") + 1
    assert call[tn_idx] == "Daily", f"-TaskName != 'Daily': {call[tn_idx]!r}"

    # -At 17:30 (from seed_config)
    assert "-At" in call, f"-At missing from Daily call: {call!r}"
    at_idx = call.index("-At") + 1
    assert call[at_idx] == "17:30", f"-At != '17:30': {call[at_idx]!r}"


# ---- SCHED-02 ---------------------------------------------------------------


def test_sched_02_settings_and_principal(
    tmp_state_dir: Path,
    fake_pipx_paths: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    seed_config: Path,
):
    """SCHED-02: install-tasks.ps1 source contains -StartWhenAvailable,
    -WakeToRun, -LogonType Interactive, -RunLevel Limited (comments
    stripped). AND the rendered run-daily.ps1 wrapper body contains the
    abs path from fake_pipx_paths."""
    code = _read_install_tasks_ps1_code_only()
    for token in ("-StartWhenAvailable", "-WakeToRun"):
        assert token in code, f"install-tasks.ps1 missing {token}"
    # -LogonType Interactive and -RunLevel Limited — allow whitespace variants
    assert re.search(r"-LogonType\s+Interactive", code), (
        "install-tasks.ps1 missing -LogonType Interactive"
    )
    assert re.search(r"-RunLevel\s+Limited", code), (
        "install-tasks.ps1 missing -RunLevel Limited"
    )

    # Drive install-schedule to render the wrapper
    from work_journal.cli import main

    _capture_calls(monkeypatch)
    rc = main(["install-schedule"])
    assert rc == 0

    rendered = _read_run_daily_template()
    assert fake_pipx_paths["work-journal"] in rendered, (
        f"run-daily.ps1 missing abs work-journal.exe path "
        f"{fake_pipx_paths['work-journal']!r}: {rendered!r}"
    )


# ---- SCHED-03 ---------------------------------------------------------------


def test_sched_03_heartbeat_weekly_thursday(
    tmp_state_dir: Path,
    fake_pipx_paths: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    seed_config: Path,
):
    """SCHED-03 / D-C1: install-schedule invokes install-tasks.ps1 a SECOND
    time with -TaskName Heartbeat -TriggerType Weekly -DayOfWeek Thursday
    -At <same daily_time>."""
    from work_journal.cli import main

    calls = _capture_calls(monkeypatch)
    rc = main(["install-schedule"])
    assert rc == 0

    heartbeat_calls = [
        c
        for c in calls
        if "-TaskName" in c
        and c[c.index("-TaskName") + 1] == "Heartbeat"
    ]
    assert heartbeat_calls, (
        f"No -TaskName Heartbeat call captured. calls={calls!r}"
    )
    call = heartbeat_calls[0]

    # -TriggerType Weekly
    assert "-TriggerType" in call, f"-TriggerType missing: {call!r}"
    tt_idx = call.index("-TriggerType") + 1
    assert call[tt_idx] == "Weekly", f"-TriggerType != 'Weekly': {call[tt_idx]!r}"

    # -DayOfWeek Thursday
    assert "-DayOfWeek" in call, f"-DayOfWeek missing: {call!r}"
    dow_idx = call.index("-DayOfWeek") + 1
    assert call[dow_idx] == "Thursday", (
        f"-DayOfWeek != 'Thursday': {call[dow_idx]!r}"
    )

    # -At matches the Daily task's -At (17:30 from seed_config)
    assert "-At" in call, f"-At missing from Heartbeat call: {call!r}"
    at_idx = call.index("-At") + 1
    assert call[at_idx] == "17:30", f"-At != '17:30': {call[at_idx]!r}"


# ---- SCHED-05 ---------------------------------------------------------------


def test_sched_05_idempotent_register_force():
    """SCHED-05: install-tasks.ps1 source contains BOTH `Register-ScheduledTask`
    and `-Force` (after stripping comment lines matching r"^\\s*#" — the
    project's grep-gate hygiene rule). Multiline regex acceptable per plan."""
    code = _read_install_tasks_ps1_code_only()
    assert re.search(r"Register-ScheduledTask", code), (
        "install-tasks.ps1 (code-only) missing Register-ScheduledTask"
    )
    assert re.search(r"-Force", code), (
        "install-tasks.ps1 (code-only) missing -Force "
        "(idempotency primitive per SCHED-05)"
    )
    # Belt-and-braces: the two MUST appear in the same logical statement —
    # `Register-ScheduledTask ... -Force` (allow multiline / backtick continuations).
    assert re.search(r"Register-ScheduledTask[\s\S]+?-Force", code), (
        "install-tasks.ps1 (code-only): Register-ScheduledTask and -Force "
        "must appear in the same statement (SCHED-05 contract)"
    )
