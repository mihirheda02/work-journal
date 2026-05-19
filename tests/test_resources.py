"""Phase 6-03 / D-07, D-08: importlib.resources lookup for prompt + PS templates.

These tests verify the runtime resource-loading mechanism that makes the
pipx-installed wheel work from a deleted source checkout. They MUST pass
when run from any cwd (Path(__file__).parent is forbidden by D-08).
"""
from __future__ import annotations

import importlib.resources
from pathlib import Path

import pytest


# ---- _load_template via importlib.resources ----


def test_load_template_returns_full_prompt_text():
    from work_journal.summarize.prompt import _load_template

    text = _load_template()
    # `prompt_version: daily_v1` is the first line of daily_v1.txt and is a
    # stable substring that downstream validators rely on.
    assert "prompt_version: daily_v1" in text
    assert len(text) > 100  # not an empty / stub file


def test_load_template_cwd_independent(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """D-08: loader must not depend on cwd (Path(__file__).parent is forbidden)."""
    from work_journal.summarize.prompt import _load_template

    monkeypatch.chdir(tmp_path)
    text = _load_template()
    assert "prompt_version: daily_v1" in text


def test_prompt_module_has_no_path_file_parent_lookup():
    """D-08 grep gate: prompt.py must not contain Path(__file__).parent."""
    import work_journal.summarize.prompt as mod

    src = Path(mod.__file__).read_text(encoding="utf-8")
    # Strip comment lines so a documentation reference would not trip the gate.
    non_comment = "\n".join(
        line for line in src.splitlines() if not line.lstrip().startswith("#")
    )
    assert "Path(__file__).parent" not in non_comment


# ---- PS templates via importlib.resources ----


@pytest.mark.parametrize(
    "name", ["run-daily.ps1.template", "run-heartbeat.ps1.template"]
)
def test_ps_template_loads_via_importlib_resources(name: str):
    text = (
        importlib.resources.files("work_journal.resources.scripts")
        .joinpath(name)
        .read_text(encoding="utf-8")
    )
    assert len(text) > 0
    # Phase 8 D-B3 rewrote these templates: {{REPO_ROOT}} is removed; the
    # absolute pipx-installed work-journal.exe path is now baked at install
    # time via {{WORK_JOURNAL_EXE}}.
    assert "{{WORK_JOURNAL_EXE}}" in text
    assert "{{COPILOT_DIR}}" in text
    # Regression guard: old token must stay removed.
    assert "{{REPO_ROOT}}" not in text


def test_ps_templates_cwd_independent(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """Loader for PS templates must also be cwd-independent."""
    monkeypatch.chdir(tmp_path)
    for name in ("run-daily.ps1.template", "run-heartbeat.ps1.template"):
        text = (
            importlib.resources.files("work_journal.resources.scripts")
            .joinpath(name)
            .read_text(encoding="utf-8")
        )
        assert "{{WORK_JOURNAL_EXE}}" in text
        # Regression guard: old token must stay removed.
        assert "{{REPO_ROOT}}" not in text
