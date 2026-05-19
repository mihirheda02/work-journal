"""Phase 8 Plan 01 (Wave 0 RED): packaging tests for the 5 PS resources.

Asserts the 5 packaged PowerShell resources are reachable via
`importlib.resources.files("work_journal.resources.scripts")` from any cwd
(D-08 rule) AND that `importlib.resources.as_file(...)` yields a real
on-disk path (RESEARCH Pitfall 7 — required because the install_schedule
module will pass `powershell.exe -File <path>` and `-File` cannot accept
a Traversable).

These tests are RED at Plan 01 time: 3 of the 5 resources do not yet
exist (`install-tasks.ps1`, `uninstall-tasks.ps1`, `assert-tasks.ps1`).
The two `*.template` resources exist but still contain the v1 token
`{{REPO_ROOT}}` which Plan 02 removes in favor of `{{WORK_JOURNAL_EXE}}`
per D-B3 — those tests will be RED until Plan 02 ships the rewrite.

No skip-if-not-found: hard failure with a clear message is the contract.
"""
from __future__ import annotations

import importlib.resources
from pathlib import Path

import pytest


_PS_RESOURCES = [
    "install-tasks.ps1",
    "uninstall-tasks.ps1",
    "assert-tasks.ps1",
    "run-daily.ps1.template",
    "run-heartbeat.ps1.template",
]


@pytest.mark.parametrize("name", _PS_RESOURCES)
def test_ps_resource_loads_via_importlib_resources(name: str):
    """Resource is reachable via importlib.resources.files(...).joinpath(name)
    and read_text(encoding='utf-8') returns non-empty text."""
    text = (
        importlib.resources.files("work_journal.resources.scripts")
        .joinpath(name)
        .read_text(encoding="utf-8")
    )
    assert len(text) > 0, f"{name} is empty"


@pytest.mark.parametrize("name", _PS_RESOURCES)
def test_ps_resource_as_file_yields_real_path(name: str):
    """RESEARCH Pitfall 7: `importlib.resources.as_file(...)` MUST yield
    a real on-disk Path so `powershell.exe -File <path>` works inside the
    pipx-installed wheel (where resources may be Traversable)."""
    res = importlib.resources.files("work_journal.resources.scripts").joinpath(
        name
    )
    with importlib.resources.as_file(res) as on_disk:
        assert isinstance(on_disk, Path), (
            f"as_file({name}) yielded non-Path: {type(on_disk)!r}"
        )
        assert on_disk.exists(), f"as_file({name}) path does not exist: {on_disk}"
        assert on_disk.is_file(), f"as_file({name}) is not a file: {on_disk}"


# ---- token-presence assertion (D-B3 rewrite) -------------------------------


@pytest.mark.parametrize(
    "name", ["run-daily.ps1.template", "run-heartbeat.ps1.template"]
)
def test_template_uses_v2_tokens_not_repo_root(name: str):
    """D-B3: the v2 templates substitute `{{WORK_JOURNAL_EXE}}` (the abs
    pipx-installed binary path) and keep `{{COPILOT_DIR}}`. The v1 token
    `{{REPO_ROOT}}` MUST be gone (no fall-back to `cd $repoRoot` per CWD-04).
    """
    text = (
        importlib.resources.files("work_journal.resources.scripts")
        .joinpath(name)
        .read_text(encoding="utf-8")
    )
    assert "{{WORK_JOURNAL_EXE}}" in text, (
        f"{name}: missing v2 token {{{{WORK_JOURNAL_EXE}}}} (per D-B3)"
    )
    assert "{{COPILOT_DIR}}" in text, (
        f"{name}: missing token {{{{COPILOT_DIR}}}} (retained from v1)"
    )
    assert "{{REPO_ROOT}}" not in text, (
        f"{name}: v1 token {{{{REPO_ROOT}}}} must be removed per D-B3 / CWD-04"
    )
