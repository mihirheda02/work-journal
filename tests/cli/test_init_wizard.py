"""Wizard tests for Phase 07 Plan 02: INIT-01..05 + D-15 + D-16.

Covers:
  - INIT-01: 9-prompt sequence in order, happy-path round-trip
  - INIT-02: claude.enabled=false omits sessions_path
  - INIT-03: re-prompt on bad timezone / missing journal dir / ADO probe failure
  - INIT-04: atomic write contract (temp+replace; validation-failure unlinks tmp)
  - INIT-05: --write-default emits template verbatim; refuses to overwrite
  - INIT-06: no-clobber default for `init` without --reconfigure (partial — Plan 03 extends)
  - D-15: KeyboardInterrupt -> "Aborted, no config written" + exit 1
  - D-16: stale `.tmp.*` siblings unlinked at wizard start
  - T-07-04 mitigation: _prompt_ado_org rejects slash and whitespace
"""
from __future__ import annotations

import importlib.resources
import os
import tomllib
from dataclasses import dataclass
from datetime import UTC
from pathlib import Path
from typing import Any

import pytest

import work_journal.cli.init as init_mod
from work_journal.cli.init import (
    MAX_ADO_PROBE_RETRIES,
    WizardAborted,
    _prompt_ado_org,
    cmd_init,
)
from work_journal.config import Config, default_config_path
from work_journal.exceptions import ConfigInvalid

# ---------------------------------------------------------------------------
# Test harness: FakeQuestionary with scripted answers
# ---------------------------------------------------------------------------


@dataclass
class _ScriptedPrompt:
    answer: Any

    def unsafe_ask(self) -> Any:
        return self.answer


class _KeyboardInterruptPrompt:
    def unsafe_ask(self) -> Any:
        raise KeyboardInterrupt()


class FakeQuestionary:
    """Pop the next pre-scripted answer for each text/select/confirm call."""

    def __init__(self, answers: list[Any]) -> None:
        self._answers = list(answers)
        self._idx = 0

    def _next(self) -> Any:
        if self._idx >= len(self._answers):
            raise AssertionError(
                f"FakeQuestionary ran out of scripted answers at index {self._idx}; "
                f"answers provided: {self._answers}"
            )
        ans = self._answers[self._idx]
        self._idx += 1
        return ans

    def text(self, *_a: Any, **_kw: Any) -> _ScriptedPrompt:
        nxt = self._next()
        if isinstance(nxt, _KeyboardInterruptPrompt):
            return nxt  # type: ignore[return-value]
        return _ScriptedPrompt(nxt)

    def select(self, *_a: Any, **_kw: Any) -> _ScriptedPrompt:
        nxt = self._next()
        if isinstance(nxt, _KeyboardInterruptPrompt):
            return nxt  # type: ignore[return-value]
        return _ScriptedPrompt(nxt)

    def confirm(self, *_a: Any, **_kw: Any) -> _ScriptedPrompt:
        nxt = self._next()
        if isinstance(nxt, _KeyboardInterruptPrompt):
            return nxt  # type: ignore[return-value]
        return _ScriptedPrompt(nxt)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def mock_ado_probe(monkeypatch: pytest.MonkeyPatch) -> None:
    """No-op the ADO probe so happy-path tests do not hit the network/az."""
    monkeypatch.setattr(init_mod, "_probe_ado", lambda org: None)


def _make_default_paths(tmp_path: Path) -> tuple[Path, Path]:
    """Create canonical claude + copilot session dirs so existence validators pass."""
    claude = tmp_path / "claude_sessions"
    copilot = tmp_path / "copilot_sessions"
    claude.mkdir(parents=True, exist_ok=True)
    copilot.mkdir(parents=True, exist_ok=True)
    return claude, copilot


def _happy_answers(
    *,
    claude_dir: Path,
    copilot_dir: Path,
    journal_template: str = "${OneDriveCommercial}/work-journal",
) -> list[Any]:
    """Happy-path scripted answers — NO conditional confirm slot (revision-2)."""
    return [
        "myorg",                         # ado_org
        "MyProject",                     # ado_project
        "test@example.com",              # ado_user_email
        "Yes",                           # claude_enabled select
        str(claude_dir),                 # claude_sessions_path
        "Yes",                           # copilot_enabled select
        str(copilot_dir),                # copilot_sessions_path
        journal_template,                # journal_output_dir
        "UTC",                           # journal_timezone
        "17:30",                         # schedule_daily_time
        "7",                             # catchup_window_days
    ]


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_wizard_happy_path_writes_expected_toml(
    tmp_state_dir: Path,
    fake_onedrive: Path,
    mock_ado_probe: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """INIT-01 + INIT-04: 9 prompts in order; written config round-trips."""
    # Pre-create the OneDrive journal subdir so D-06 confirm prompt is NOT triggered.
    (fake_onedrive / "work-journal").mkdir(parents=True, exist_ok=True)
    claude_dir, copilot_dir = _make_default_paths(tmp_state_dir)

    fake = FakeQuestionary(_happy_answers(claude_dir=claude_dir, copilot_dir=copilot_dir))
    monkeypatch.setattr(init_mod, "questionary", fake)

    rc = cmd_init("run", write_default=False, reconfigure=False)
    assert rc == 0

    target = default_config_path()
    assert target.exists(), "config.toml should be written"

    # Round-trip: tomllib parse + Config.load
    raw = tomllib.loads(target.read_text(encoding="utf-8"))
    assert raw["schema_version"] == 1
    assert raw["ado"]["org"] == "myorg"
    assert raw["ado"]["project"] == "MyProject"
    assert raw["ado"]["user_email"] == "test@example.com"
    assert raw["claude"]["enabled"] is True
    assert "sessions_path" in raw["claude"]
    assert raw["copilot"]["enabled"] is True
    assert raw["journal"]["output_dir"] == "${OneDriveCommercial}/work-journal"
    assert raw["journal"]["timezone"] == "UTC"
    assert raw["schedule"]["daily_time"] == "17:30"
    assert raw["catchup"]["window_days"] == 7

    # Revision-2 explicit timezone assertion (checker warning 3).
    text = target.read_text(encoding="utf-8")
    assert 'timezone = "UTC"' in text
    assert 'timezone = ""' not in text

    # No stale tmp siblings.
    assert list(target.parent.glob(f"{target.name}.tmp.*")) == []

    # Config.load happy-round-trip.
    cfg = Config.load()
    assert cfg.ado.org == "myorg"
    assert cfg.claude.enabled is True


def test_claude_disabled_omits_sessions_path(
    tmp_state_dir: Path,
    fake_onedrive: Path,
    mock_ado_probe: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """INIT-02 + D-07: enabled=false renders without sessions_path key."""
    (fake_onedrive / "work-journal").mkdir(parents=True, exist_ok=True)
    _claude_dir, copilot_dir = _make_default_paths(tmp_state_dir)

    answers = [
        "myorg", "MyProject", "test@example.com",
        "No",                            # claude_enabled = False
        # NO claude_sessions_path slot (wizard skips when disabled)
        "Yes", str(copilot_dir),
        "${OneDriveCommercial}/work-journal",
        "UTC", "17:30", "7",
    ]
    fake = FakeQuestionary(answers)
    monkeypatch.setattr(init_mod, "questionary", fake)

    rc = cmd_init("run")
    assert rc == 0

    raw = tomllib.loads(default_config_path().read_text(encoding="utf-8"))
    assert raw["claude"]["enabled"] is False
    assert "sessions_path" not in raw["claude"]
    assert raw["copilot"]["enabled"] is True
    assert "sessions_path" in raw["copilot"]

    cfg = Config.load()
    assert cfg.claude.enabled is False
    assert cfg.claude.sessions_path is None


def test_ado_probe_failure_reprompts_then_aborts(
    tmp_state_dir: Path,
    fake_onedrive: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """INIT-03 + D-04: probe raises every attempt -> WizardAborted after 3 retries."""
    import httpx

    call_count = {"n": 0}

    def _always_fail(_org: str) -> None:
        call_count["n"] += 1
        raise httpx.HTTPError("simulated 401")

    monkeypatch.setattr(init_mod, "_probe_ado", _always_fail)

    # 3 cycles of (org, project, email).
    answers: list[Any] = []
    for _ in range(MAX_ADO_PROBE_RETRIES):
        answers.extend(["myorg", "MyProject", "test@example.com"])
    fake = FakeQuestionary(answers)
    monkeypatch.setattr(init_mod, "questionary", fake)

    with pytest.raises(WizardAborted):
        cmd_init("run")

    assert call_count["n"] == MAX_ADO_PROBE_RETRIES
    assert not default_config_path().exists()


def test_bad_timezone_reprompts(
    tmp_state_dir: Path,
    fake_onedrive: Path,
    mock_ado_probe: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """INIT-03 + D-08: unparseable IANA -> re-prompt; no fuzzy match.

    questionary's text() builds a Question via validate callable BEFORE
    returning the answer. Our FakeQuestionary ignores validate (doesn't run
    it), so to prove the re-prompt path we feed two answers and rely on the
    validator-bypass behaviour of the fake. Instead, we drive the validator
    directly by introspecting the prompt helper.
    """
    # Direct unit test of _prompt_timezone — fake the prompt to return invalid
    # first, then valid; assert that the helper enforces validation. Since
    # FakeQuestionary bypasses validate=, we instead verify the validator is
    # wired correctly by calling it through a controlled path.
    from work_journal.cli.init import _prompt_timezone

    # Drive validator via a fake that exposes the call. Capture validate kwarg.
    captured: dict[str, Any] = {}

    class _CaptureFake:
        def text(self, label: str, default: str = "", validate: Any = None) -> Any:
            captured["validate"] = validate
            captured["label"] = label
            return _ScriptedPrompt("UTC")

        def select(self, *a: Any, **kw: Any) -> Any:
            raise AssertionError("not used")

        def confirm(self, *a: Any, **kw: Any) -> Any:
            raise AssertionError("not used")

    monkeypatch.setattr(init_mod, "questionary", _CaptureFake())
    result = _prompt_timezone()
    assert result == "UTC"

    validate = captured["validate"]
    assert callable(validate)
    bad = validate("Not/A/Real_Zone")
    assert bad is not True, "Bad IANA must not pass validation"
    assert isinstance(bad, str)  # error message returned to questionary
    good = validate("UTC")
    assert good is True


def test_journal_output_dir_rejects_relative_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CR-01 / INIT-03: relative path at journal-output-dir prompt -> re-prompt.

    Direct unit test of `_prompt_journal_output_dir`. The relative input
    `relative/dir` must be rejected (is_absolute()=False) and the loop must
    re-prompt; the second iteration receives an absolute existing path and
    returns. Proves: the guard prints "absolute" + echoes the raw input,
    consumes exactly 2 text prompts, returns the absolute string.
    """
    valid = tmp_path / "journal"
    valid.mkdir()
    fake = FakeQuestionary(["relative/dir", str(valid)])
    monkeypatch.setattr(init_mod, "questionary", fake)

    result = init_mod._prompt_journal_output_dir(current=None)

    assert result == str(valid), "absolute path on 2nd iteration should be returned"
    assert fake._idx == 2, "exactly one re-prompt should have occurred"
    err = capsys.readouterr().err
    assert "absolute" in err.lower(), "guard message must include the word 'absolute'"
    assert "relative/dir" in err, "guard message must echo the rejected raw input"


def test_journal_dir_missing_create_yes(
    tmp_state_dir: Path,
    fake_onedrive: Path,
    mock_ado_probe: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """INIT-03 + D-06: missing journal dir -> confirm Y -> mkdir; literal template kept."""
    target_subdir = fake_onedrive / "work-journal-new"
    assert not target_subdir.exists()

    claude_dir, copilot_dir = _make_default_paths(tmp_state_dir)

    answers = [
        "myorg", "MyProject", "test@example.com",
        "Yes", str(claude_dir),
        "Yes", str(copilot_dir),
        "${OneDriveCommercial}/work-journal-new",  # journal_output_dir (missing)
        True,                                       # Create [path]? (Y/n) -> Yes
        "UTC", "17:30", "7",
    ]
    fake = FakeQuestionary(answers)
    monkeypatch.setattr(init_mod, "questionary", fake)

    rc = cmd_init("run")
    assert rc == 0
    assert target_subdir.exists() and target_subdir.is_dir()

    raw = tomllib.loads(default_config_path().read_text(encoding="utf-8"))
    # Literal template stays unresolved in the file (Pitfall 4).
    assert raw["journal"]["output_dir"] == "${OneDriveCommercial}/work-journal-new"


def test_journal_dir_missing_create_no_reprompts(
    tmp_state_dir: Path,
    fake_onedrive: Path,
    mock_ado_probe: None,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """D-06: confirm N -> re-prompt; second answer is an existing path."""
    missing = fake_onedrive / "ghost-journal"
    existing = tmp_path / "existing-journal"
    existing.mkdir(parents=True, exist_ok=True)

    claude_dir, copilot_dir = _make_default_paths(tmp_state_dir)

    answers = [
        "myorg", "MyProject", "test@example.com",
        "Yes", str(claude_dir),
        "Yes", str(copilot_dir),
        "${OneDriveCommercial}/ghost-journal",  # first journal dir attempt (missing)
        False,                                      # Create? -> No
        str(existing),                              # second answer (exists already)
        "UTC", "17:30", "7",
    ]
    fake = FakeQuestionary(answers)
    monkeypatch.setattr(init_mod, "questionary", fake)

    rc = cmd_init("run")
    assert rc == 0
    # First-attempted path NOT created.
    assert not missing.exists()

    raw = tomllib.loads(default_config_path().read_text(encoding="utf-8"))
    # Second answer was written verbatim (Pitfall 4 — literal preserved).
    assert raw["journal"]["output_dir"] == str(existing).replace("\\", "/")


def test_atomic_write_temp_then_replace(
    tmp_state_dir: Path,
    fake_onedrive: Path,
    mock_ado_probe: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """INIT-04 + D-14: os.replace called exactly once with (tmp, target)."""
    (fake_onedrive / "work-journal").mkdir(parents=True, exist_ok=True)
    claude_dir, copilot_dir = _make_default_paths(tmp_state_dir)

    fake = FakeQuestionary(_happy_answers(claude_dir=claude_dir, copilot_dir=copilot_dir))
    monkeypatch.setattr(init_mod, "questionary", fake)

    calls: list[tuple[str, str]] = []
    real_replace = os.replace

    def _spy_replace(src: str | os.PathLike, dst: str | os.PathLike) -> None:
        calls.append((str(src), str(dst)))
        real_replace(src, dst)

    monkeypatch.setattr(init_mod.os, "replace", _spy_replace)
    rc = cmd_init("run")
    assert rc == 0

    target = default_config_path()
    assert len(calls) == 1
    src, dst = calls[0]
    assert dst == str(target)
    assert src.startswith(str(target) + ".tmp.")
    # Sibling, not in TEMP.
    assert os.path.dirname(src) == os.path.dirname(str(target))


def test_atomic_write_validation_failure_unlinks_tmp_no_replace(
    tmp_state_dir: Path,
    fake_onedrive: Path,
    mock_ado_probe: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """INIT-04 final-gate: Config.load(tmp) raises -> tmp unlinked, no os.replace."""
    (fake_onedrive / "work-journal").mkdir(parents=True, exist_ok=True)
    claude_dir, copilot_dir = _make_default_paths(tmp_state_dir)

    fake = FakeQuestionary(_happy_answers(claude_dir=claude_dir, copilot_dir=copilot_dir))
    monkeypatch.setattr(init_mod, "questionary", fake)

    # Force the final-gate Config.load to fail. We patch it on the module
    # attribute that _write_config_atomic looks up.
    def _boom(path: Any = None) -> Any:
        raise ConfigInvalid("simulated invalid config")

    monkeypatch.setattr(init_mod.Config, "load", staticmethod(_boom))

    replace_called = {"n": 0}

    def _spy(src: Any, dst: Any) -> None:
        replace_called["n"] += 1

    monkeypatch.setattr(init_mod.os, "replace", _spy)

    with pytest.raises(ConfigInvalid):
        cmd_init("run")

    assert replace_called["n"] == 0
    target = default_config_path()
    # No tmp siblings; no real config either.
    assert list(target.parent.glob(f"{target.name}.tmp.*")) == []
    assert not target.exists()


def test_wizard_output_loads_cleanly(
    tmp_state_dir: Path,
    fake_onedrive: Path,
    mock_ado_probe: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """INIT-04 round-trip: written file passes Config.load with right values."""
    (fake_onedrive / "work-journal").mkdir(parents=True, exist_ok=True)
    claude_dir, copilot_dir = _make_default_paths(tmp_state_dir)

    fake = FakeQuestionary(_happy_answers(claude_dir=claude_dir, copilot_dir=copilot_dir))
    monkeypatch.setattr(init_mod, "questionary", fake)

    assert cmd_init("run") == 0
    cfg = Config.load()
    assert cfg.ado.org == "myorg"
    assert cfg.ado.project == "MyProject"
    assert cfg.schedule.daily_time == "17:30"
    assert cfg.catchup.window_days == 7
    assert cfg.claude.enabled is True
    assert cfg.copilot.enabled is True


def test_write_default_emits_template(tmp_state_dir: Path) -> None:
    """INIT-05: --write-default copies the shipped template verbatim."""
    rc = cmd_init("run", write_default=True)
    assert rc == 0

    target = default_config_path()
    assert target.exists()

    expected = (
        importlib.resources.files("work_journal.resources.config")
        .joinpath("default.toml.template")
        .read_text(encoding="utf-8")
    )
    actual = target.read_text(encoding="utf-8")
    assert actual.replace("\r\n", "\n") == expected.replace("\r\n", "\n")
    assert list(target.parent.glob(f"{target.name}.tmp.*")) == []


def test_write_default_refuses_existing_config(
    tmp_state_dir: Path, capsys: pytest.CaptureFixture
) -> None:
    """Research Open Q 3: --write-default does NOT overwrite an existing config."""
    target = default_config_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    original = "schema_version = 1\n# my hand-edited file\n"
    target.write_text(original, encoding="utf-8")

    rc = cmd_init("run", write_default=True)
    assert rc == 0
    assert target.read_text(encoding="utf-8") == original
    err = capsys.readouterr().err
    assert "config exists" in err


def test_existing_config_without_reconfigure_is_noop(
    tmp_state_dir: Path,
    capsys: pytest.CaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """INIT-06 partial: bare `init` against an existing config prints hint, exits 0."""
    target = default_config_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    original = "schema_version = 1\n# pre-existing\n"
    target.write_text(original, encoding="utf-8")

    # Should not consume any prompt — wire an empty fake to prove it.
    monkeypatch.setattr(init_mod, "questionary", FakeQuestionary([]))

    rc = cmd_init("run")
    assert rc == 0
    assert target.read_text(encoding="utf-8") == original
    err = capsys.readouterr().err
    assert "init --reconfigure" in err


def test_ctrl_c_aborts_cleanly(
    tmp_state_dir: Path,
    fake_onedrive: Path,
    mock_ado_probe: None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
) -> None:
    """D-15: KeyboardInterrupt mid-wizard -> stderr message + exit 1; no draft file."""
    # Two ADO answers complete, then 3rd answer (email) raises KeyboardInterrupt.
    answers: list[Any] = ["myorg", "MyProject", _KeyboardInterruptPrompt()]
    fake = FakeQuestionary(answers)
    monkeypatch.setattr(init_mod, "questionary", fake)

    rc = cmd_init("run")
    assert rc == 1
    err = capsys.readouterr().err
    assert "Aborted, no config written" in err
    target = default_config_path()
    assert not target.exists()
    assert list(target.parent.glob(f"{target.name}.tmp.*")) == []


def test_stale_tmp_unlinked_at_start(
    tmp_state_dir: Path,
    fake_onedrive: Path,
    mock_ado_probe: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """D-16: pre-existing `<config>.tmp.*` sibling unlinked before wizard writes."""
    (fake_onedrive / "work-journal").mkdir(parents=True, exist_ok=True)
    target = default_config_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    stale = target.with_name(f"{target.name}.tmp.99999")
    stale.write_text("# stale leftover\n", encoding="utf-8")
    assert stale.exists()

    claude_dir, copilot_dir = _make_default_paths(tmp_state_dir)
    fake = FakeQuestionary(_happy_answers(claude_dir=claude_dir, copilot_dir=copilot_dir))
    monkeypatch.setattr(init_mod, "questionary", fake)

    assert cmd_init("run") == 0
    assert not stale.exists()
    assert target.exists()


def test_ado_prompts_default_to_msazure_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Wizard UX item 1: hardcoded defaults for ADO org/project, not for email.

    - _prompt_ado_org(current=None) passes default="msazure" to questionary.text
    - _prompt_ado_project(current=None) passes default="One"
    - _prompt_ado_user_email(current=None) still passes default="" (no default)
    - When `current` IS provided, it WINS over the hardcoded default (D-09).
    """
    from work_journal.cli.init import (
        _prompt_ado_org,
        _prompt_ado_project,
        _prompt_ado_user_email,
    )

    captured: dict[str, Any] = {}

    class _CaptureFake:
        def text(self, label: str = "", default: str = "", validate: Any = None) -> Any:
            # Record the default kwarg, and return the default verbatim so the
            # helper's return value reflects what would happen at a real
            # "hit Enter" interaction.
            captured["default"] = default
            captured["label"] = label
            return _ScriptedPrompt(default)

        def select(self, *a: Any, **kw: Any) -> Any:
            raise AssertionError("not used")

        def confirm(self, *a: Any, **kw: Any) -> Any:
            raise AssertionError("not used")

    monkeypatch.setattr(init_mod, "questionary", _CaptureFake())

    # _prompt_ado_org() with no current -> default "msazure", returns "msazure".
    result = _prompt_ado_org()
    assert captured["default"] == "msazure", (
        f"expected default='msazure', got {captured['default']!r}"
    )
    assert result == "msazure"

    # _prompt_ado_project() with no current -> default "One", returns "One".
    result = _prompt_ado_project()
    assert captured["default"] == "One", (
        f"expected default='One', got {captured['default']!r}"
    )
    assert result == "One"

    # _prompt_ado_user_email() with no current -> default "" (no default).
    result = _prompt_ado_user_email()
    assert captured["default"] == "", (
        f"expected default='' for email (no hardcoded default), "
        f"got {captured['default']!r}"
    )
    assert result == ""

    # `current` wins over the hardcoded default (D-09 preserves reconfigure semantics).
    _prompt_ado_org(current="acme")
    assert captured["default"] == "acme", (
        f"expected current='acme' to win over hardcoded default, "
        f"got {captured['default']!r}"
    )
    _prompt_ado_project(current="MyOtherProject")
    assert captured["default"] == "MyOtherProject"


def test_ado_org_rejects_slash_and_whitespace(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """T-07-04 mitigation: _prompt_ado_org validator rejects `/` and whitespace.

    Drives the validator directly (FakeQuestionary doesn't invoke validate=).
    """
    captured: dict[str, Any] = {}

    class _CaptureFake:
        def text(self, label: str, default: str = "", validate: Any = None) -> Any:
            captured["validate"] = validate
            return _ScriptedPrompt("myorg")

        def select(self, *a: Any, **kw: Any) -> Any:
            raise AssertionError("not used")

        def confirm(self, *a: Any, **kw: Any) -> Any:
            raise AssertionError("not used")

    monkeypatch.setattr(init_mod, "questionary", _CaptureFake())
    _prompt_ado_org()
    validate = captured["validate"]

    assert validate("") != True  # noqa: E712 — checking truthy validator return
    assert isinstance(validate(""), str)
    assert isinstance(validate("evil/org"), str)
    assert isinstance(validate("has space"), str)
    assert validate("myorg") is True


# ---------------------------------------------------------------------------
# Plan 03: reconfigure / D-09 / D-10 / D-11 + SC #1 init->doctor E2E
# ---------------------------------------------------------------------------


class _RecordingFakeQuestionary:
    """Wraps the scripted-answer protocol of FakeQuestionary but also records
    each prompt's (label, default) tuple — so reconfigure tests can assert
    the `[current: X]` annotation + `default=` pre-fill (D-09)."""

    def __init__(self, answers: list[Any]) -> None:
        self._inner = FakeQuestionary(answers)
        self.recorded: list[tuple[str, Any]] = []

    def text(
        self,
        label: str = "",
        default: Any = "",
        validate: Any = None,
        *_a: Any,
        **_kw: Any,
    ) -> Any:
        self.recorded.append((label, default))
        return self._inner.text(label, default=default, validate=validate)

    def select(
        self,
        label: str = "",
        choices: Any = None,
        default: Any = "",
        *_a: Any,
        **_kw: Any,
    ) -> Any:
        self.recorded.append((label, default))
        return self._inner.select(label, choices=choices, default=default)

    def confirm(
        self,
        label: str = "",
        default: Any = True,
        *_a: Any,
        **_kw: Any,
    ) -> Any:
        self.recorded.append((label, default))
        return self._inner.confirm(label, default=default)


def _write_seed_config(
    tmp_state_dir: Path,
    *,
    claude_enabled: bool = True,
    claude_sessions_path: Path | None = None,
    copilot_enabled: bool = True,
    copilot_sessions_path: Path | None = None,
    journal_output_dir: str = "${OneDriveCommercial}/work-journal",
    timezone: str = "UTC",
) -> Path:
    """Write a seed config.toml at default_config_path() for reconfigure tests."""
    target = default_config_path()
    target.parent.mkdir(parents=True, exist_ok=True)

    def _path_line(p: Path | None) -> str:
        if p is None:
            return ""
        return f'sessions_path = "{str(p).replace(chr(92), "/")}"'

    text = (
        "schema_version = 1\n\n"
        "[ado]\n"
        'org = "myorg"\n'
        'project = "MyProject"\n'
        'user_email = "test@example.com"\n\n'
        f"[claude]\n"
        f"enabled = {str(claude_enabled).lower()}\n"
        f"{_path_line(claude_sessions_path)}\n\n"
        f"[copilot]\n"
        f"enabled = {str(copilot_enabled).lower()}\n"
        f"{_path_line(copilot_sessions_path)}\n\n"
        "[journal]\n"
        f'output_dir = "{journal_output_dir}"\n'
        f'timezone = "{timezone}"\n\n'
        "[schedule]\n"
        'daily_time = "17:30"\n\n'
        "[catchup]\n"
        "window_days = 7\n"
    )
    target.write_text(text, encoding="utf-8")
    return target


def test_reconfigure_threads_bool_as_yes_no(
    tmp_state_dir: Path,
    fake_onedrive: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REVISION-2 / checker warning 2: cross-plan coercion contract.

    `_load_current_for_reconfigure` MUST coerce pydantic-native types into
    the questionary-native shapes the prompt helpers expect — bool to
    'Yes'/'No' for select prompts, int to str for the text catchup prompt.
    Proves the coercion happens caller-side (not in helpers).
    """
    (fake_onedrive / "work-journal").mkdir(parents=True, exist_ok=True)
    _write_seed_config(
        tmp_state_dir,
        claude_enabled=False,
        copilot_enabled=False,
        journal_output_dir=str(fake_onedrive / "work-journal").replace("\\", "/"),
    )

    from work_journal.cli.init import _load_current_for_reconfigure, _prompt_claude_enabled

    current = _load_current_for_reconfigure()
    # bool -> "No" (NOT False)
    assert current["claude_enabled"] == "No"
    assert current["copilot_enabled"] == "No"
    # int -> "7" (NOT 7)
    assert current["catchup_window_days"] == "7"
    assert isinstance(current["catchup_window_days"], str)

    # Now prove the helper accepts the coerced shape and threads it as
    # questionary's default= kwarg.
    captured: dict[str, Any] = {}

    class _CaptureFake:
        def select(self, label: str, choices: Any = None, default: Any = "") -> Any:
            captured["default"] = default
            captured["label"] = label
            return _ScriptedPrompt("No")

        def text(self, *a: Any, **kw: Any) -> Any:
            raise AssertionError("not used")

        def confirm(self, *a: Any, **kw: Any) -> Any:
            raise AssertionError("not used")

    monkeypatch.setattr(init_mod, "questionary", _CaptureFake())
    result = _prompt_claude_enabled(current="No")
    assert result is False  # helper returns bool
    # default= was passed as the questionary-native string "No" (not bool False)
    assert captured["default"] == "No"
    assert isinstance(captured["default"], str)


def test_reconfigure_pre_fills_current_values(
    tmp_state_dir: Path,
    fake_onedrive: Path,
    mock_ado_probe: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """INIT-06 + D-09: every prompt label contains `[current: X]`; default= is
    the current value; hit-enter round-trip changes nothing meaningful."""
    (fake_onedrive / "work-journal").mkdir(parents=True, exist_ok=True)
    claude_dir, copilot_dir = _make_default_paths(tmp_state_dir)
    _write_seed_config(
        tmp_state_dir,
        claude_enabled=True,
        claude_sessions_path=claude_dir,
        copilot_enabled=True,
        copilot_sessions_path=copilot_dir,
        journal_output_dir="${OneDriveCommercial}/work-journal",
        timezone="UTC",
    )

    # Hit-enter on every prompt = answer with the CURRENT value.
    answers = _happy_answers(claude_dir=claude_dir, copilot_dir=copilot_dir)
    recording = _RecordingFakeQuestionary(answers)
    monkeypatch.setattr(init_mod, "questionary", recording)

    rc = cmd_init("t", reconfigure=True)
    assert rc == 0

    # At least 5 prompts must have non-empty default= matching the current value.
    nonempty = [(lbl, dflt) for (lbl, dflt) in recording.recorded if dflt not in ("", None)]
    assert len(nonempty) >= 5, f"expected >=5 default= values, got {nonempty}"

    # At least 5 labels must include the `[current: ` annotation (D-09).
    annotated = [lbl for (lbl, _) in recording.recorded if "[current: " in lbl]
    assert len(annotated) >= 5, (
        f"expected >=5 labels with [current: annotation, got "
        f"{[lbl for lbl, _ in recording.recorded]}"
    )

    # Round-trip: hit-enter changed nothing visible — written config still parses.
    cfg = Config.load()
    assert cfg.ado.org == "myorg"
    assert cfg.claude.enabled is True
    assert cfg.copilot.enabled is True
    assert cfg.catchup.window_days == 7


def test_reconfigure_flip_claude_enabled_preserves_inert_sessions_path(
    tmp_state_dir: Path,
    fake_onedrive: Path,
    mock_ado_probe: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """D-10: flipping claude.enabled true->false preserves the prior
    sessions_path in the rendered TOML as an inert value."""
    (fake_onedrive / "work-journal").mkdir(parents=True, exist_ok=True)
    claude_dir, copilot_dir = _make_default_paths(tmp_state_dir)
    _write_seed_config(
        tmp_state_dir,
        claude_enabled=True,
        claude_sessions_path=claude_dir,
        copilot_enabled=True,
        copilot_sessions_path=copilot_dir,
        journal_output_dir="${OneDriveCommercial}/work-journal",
    )

    # Scripted answers: keep ADO triple, flip claude -> "No" (skip claude path
    # prompt entirely since enabled=false), keep copilot, keep journal, keep tz/schedule/catchup.
    answers = [
        "myorg", "MyProject", "test@example.com",
        "No",                            # claude_enabled flip
        # NO claude_sessions_path slot — wizard skips it when disabled.
        "Yes", str(copilot_dir),
        "${OneDriveCommercial}/work-journal",
        "UTC", "17:30", "7",
    ]
    fake = FakeQuestionary(answers)
    monkeypatch.setattr(init_mod, "questionary", fake)

    rc = cmd_init("t", reconfigure=True)
    assert rc == 0

    raw_text = default_config_path().read_text(encoding="utf-8")
    expected_inert = str(claude_dir).replace("\\", "/")
    assert "[claude]" in raw_text
    assert "enabled = false" in raw_text
    # Inert path preserved in the rendered TOML.
    assert f'sessions_path = "{expected_inert}"' in raw_text, (
        f"expected inert claude sessions_path in rendered TOML; got:\n{raw_text}"
    )

    # Pydantic accepts a sessions_path under enabled=false (model_validator
    # only enforces the inverse direction).
    cfg = Config.load()
    assert cfg.claude.enabled is False
    assert cfg.claude.sessions_path == Path(expected_inert)


def test_reconfigure_always_validates_kept_values(
    tmp_state_dir: Path,
    fake_onedrive: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """D-11: every field is re-validated on every reconfigure run, even when
    the user hits Enter to keep the current value. Proven for ADO via the
    probe firing unconditionally; for tz via ZoneInfo() re-parse."""
    import zoneinfo as _zoneinfo

    (fake_onedrive / "work-journal").mkdir(parents=True, exist_ok=True)
    claude_dir, copilot_dir = _make_default_paths(tmp_state_dir)
    _write_seed_config(
        tmp_state_dir,
        claude_enabled=True,
        claude_sessions_path=claude_dir,
        copilot_enabled=True,
        copilot_sessions_path=copilot_dir,
        journal_output_dir="${OneDriveCommercial}/work-journal",
        timezone="UTC",
    )

    from unittest.mock import MagicMock
    probe_mock = MagicMock(return_value=None)
    monkeypatch.setattr(init_mod, "_probe_ado", probe_mock)

    answers = _happy_answers(claude_dir=claude_dir, copilot_dir=copilot_dir)
    monkeypatch.setattr(init_mod, "questionary", FakeQuestionary(answers))

    rc = cmd_init("t", reconfigure=True)
    assert rc == 0

    # D-11: probe MUST have fired even though the org is unchanged from current.
    assert probe_mock.call_count >= 1, (
        f"_probe_ado should re-run on reconfigure (D-11); call_count={probe_mock.call_count}"
    )

    # Timezone validator runs: the returned value must round-trip through ZoneInfo.
    cfg = Config.load()
    _zoneinfo.ZoneInfo(cfg.local_tz.key)  # raises if invalid; proves the value is real


def test_init_then_doctor_green(
    tmp_state_dir: Path,
    fake_onedrive: Path,
    mock_ado_probe: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ROADMAP SC #1 (E2E): fresh `cmd_init` happy-path -> `cmd_doctor` exits 0.

    Mocks every external dependency at its boundary:
      - ADO connectionData probe (httpx.get in doctor module) -> 200 OK
      - az token (auth.get_token) -> fake string
      - Copilot CLI (shutil.which) -> fake path
      - OneDrive (via fake_onedrive fixture + pre-created subdir)
      - state.load -> RunState with recent successful run
    """
    from datetime import datetime

    import work_journal.auth as auth_mod
    import work_journal.cli.doctor as doctor_mod
    import work_journal.state as state_mod
    from work_journal.cli.doctor import cmd_doctor
    from work_journal.state.models import RunState

    # OneDrive output dir pre-created so the wizard's D-06 prompt is bypassed.
    (fake_onedrive / "work-journal").mkdir(parents=True, exist_ok=True)
    claude_dir, copilot_dir = _make_default_paths(tmp_state_dir)

    # Stage 1: cmd_init happy-path.
    fake = FakeQuestionary(_happy_answers(claude_dir=claude_dir, copilot_dir=copilot_dir))
    monkeypatch.setattr(init_mod, "questionary", fake)
    assert cmd_init("r1", write_default=False, reconfigure=False) == 0
    assert default_config_path().exists()

    # Stage 2: mock every external dep that cmd_doctor reaches.
    monkeypatch.setattr(auth_mod, "get_token", lambda resource: "fake-token")

    def _fake_state_load() -> RunState:
        return RunState(
            schema_version=1,
            last_successful_run_utc=datetime(2026, 5, 18, 12, 0, tzinfo=UTC),
        )

    monkeypatch.setattr(state_mod, "load", _fake_state_load)
    monkeypatch.setattr(doctor_mod.state, "load", _fake_state_load)

    # shutil.which("copilot") -> a real-looking string so the CLI check passes.
    import shutil as _shutil
    monkeypatch.setattr(_shutil, "which", lambda name: f"/fake/bin/{name}")
    # doctor imports shutil at module level; the above monkeypatch hits the
    # module attribute directly.
    monkeypatch.setattr(doctor_mod, "shutil", _shutil)

    # ADO connectionData probe via httpx.get in the doctor module.
    class _OkResp:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"authenticatedUser": {"providerDisplayName": "test"}}

    monkeypatch.setattr(doctor_mod.httpx, "get", lambda *a, **kw: _OkResp())

    # Stage 3: cmd_doctor exits 0 (SC #1 — fresh wizard produces a doctor-green config).
    rc = cmd_doctor("r2", test_notify=False, as_json=True)
    assert rc == 0, "cmd_doctor must exit 0 immediately after a fresh wizard run (SC #1)"


# ---------------------------------------------------------------------------
# Quick task 260519-g8e: wizard UX polish (3 items)
# ---------------------------------------------------------------------------


def test_journal_dir_label_shows_resolved_path_when_var_set(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Item 2a: when ${OneDriveCommercial} resolves, the prompt label includes
    `[resolves to: <absolute path>]`. The RETURN value is still the literal
    template string (Pitfall 4 — never the resolved form)."""
    monkeypatch.setenv("OneDriveCommercial", "C:/Users/test/OneDrive - Acme")

    captured: dict[str, Any] = {}

    class _CaptureFake:
        def text(self, label: str = "", default: str = "", validate: Any = None) -> Any:
            captured.setdefault("label", label)
            captured.setdefault("default", default)
            # Return the default verbatim (simulates hit-Enter).
            return _ScriptedPrompt(default)

        def select(self, *a: Any, **kw: Any) -> Any:
            raise AssertionError("not used")

        def confirm(self, *a: Any, **kw: Any) -> Any:
            # Should not be needed: resolved path exists in tmp_path setup below.
            return _ScriptedPrompt(True)

    # Pre-create the resolved dir so the existence check passes without confirm.
    resolved_dir = Path("C:/Users/test/OneDrive - Acme/work-journal")
    # We can't create C:/Users/test on this machine generally; instead point env
    # at a writable tmp_path subtree.
    onedrive = tmp_path / "OneDrive - Acme"
    onedrive.mkdir(parents=True, exist_ok=True)
    (onedrive / "work-journal").mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("OneDriveCommercial", str(onedrive).replace("\\", "/"))

    monkeypatch.setattr(init_mod, "questionary", _CaptureFake())
    result = init_mod._prompt_journal_output_dir(current=None)

    # Return value is the LITERAL template — Pitfall 4 unchanged.
    assert result == "${OneDriveCommercial}/work-journal", (
        f"expected literal template returned, got {result!r}"
    )

    # Label contains the resolved-path hint.
    label = captured["label"]
    expected_hint = f"[resolves to: {str(onedrive).replace(chr(92), '/')}/work-journal]"
    assert expected_hint in label, (
        f"expected label to contain {expected_hint!r}, got {label!r}"
    )


def test_journal_dir_label_shows_unset_marker_when_var_unset(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Item 2b: when ${OneDriveCommercial} is unset, label shows
    `[resolves to: <unset>]`. Existing unset-var guard re-prompts; second
    answer (absolute existing path) is returned verbatim."""
    monkeypatch.delenv("OneDriveCommercial", raising=False)

    captured_labels: list[str] = []
    captured_defaults: list[str] = []
    call_count = {"n": 0}

    existing = tmp_path / "existing"
    existing.mkdir(parents=True, exist_ok=True)

    class _CaptureFake:
        def text(self, label: str = "", default: str = "", validate: Any = None) -> Any:
            captured_labels.append(label)
            captured_defaults.append(default)
            call_count["n"] += 1
            if call_count["n"] == 1:
                # First call: the helper offers the literal template default;
                # we return it as-is to trigger the unset-var re-prompt path.
                return _ScriptedPrompt("${OneDriveCommercial}/work-journal")
            # Second call: existing absolute path.
            return _ScriptedPrompt(str(existing))

        def select(self, *a: Any, **kw: Any) -> Any:
            raise AssertionError("not used")

        def confirm(self, *a: Any, **kw: Any) -> Any:
            raise AssertionError("not used")

    monkeypatch.setattr(init_mod, "questionary", _CaptureFake())
    result = init_mod._prompt_journal_output_dir(current=None)

    assert result == str(existing), (
        f"expected literal absolute path returned, got {result!r}"
    )

    # The FIRST label must contain the unset marker.
    first_label = captured_labels[0]
    assert "[resolves to: <unset>]" in first_label, (
        f"expected first label to contain '[resolves to: <unset>]', "
        f"got {first_label!r}"
    )


def test_journal_dir_label_omits_hint_when_no_var_reference(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Item 2c: when default has no ${VAR} reference (e.g. current is an
    absolute path), no `[resolves to: ...]` suffix is appended."""
    existing = tmp_path / "already-absolute"
    existing.mkdir(parents=True, exist_ok=True)

    captured: dict[str, Any] = {}

    class _CaptureFake:
        def text(self, label: str = "", default: str = "", validate: Any = None) -> Any:
            captured["label"] = label
            captured["default"] = default
            return _ScriptedPrompt(str(existing))

        def select(self, *a: Any, **kw: Any) -> Any:
            raise AssertionError("not used")

        def confirm(self, *a: Any, **kw: Any) -> Any:
            raise AssertionError("not used")

    monkeypatch.setattr(init_mod, "questionary", _CaptureFake())
    result = init_mod._prompt_journal_output_dir(current=str(existing))

    assert result == str(existing)
    assert "[resolves to:" not in captured["label"], (
        f"label should have NO resolves-to hint for absolute default, "
        f"got {captured['label']!r}"
    )


# ---------------------------------------------------------------------------
# Item 3: ADO probe progress indicator (stderr bracketing _probe_ado)
# ---------------------------------------------------------------------------


def test_ado_probe_progress_success(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    mock_ado_probe: None,
) -> None:
    """Item 3a: success path prints `Probing Azure DevOps (myorg/MyProject)...`
    + `✓ reachable` to stderr (flushed)."""
    answers: list[Any] = ["myorg", "MyProject", "test@example.com"]
    fake = FakeQuestionary(answers)
    monkeypatch.setattr(init_mod, "questionary", fake)

    result = init_mod._prompt_ado_with_probe(current=None)
    assert result == {
        "ado_org": "myorg",
        "ado_project": "MyProject",
        "ado_user_email": "test@example.com",
    }

    err = capsys.readouterr().err
    assert "Probing Azure DevOps (myorg/MyProject)..." in err, (
        f"expected probing message in stderr, got {err!r}"
    )
    assert "✓ reachable" in err, (
        f"expected '✓ reachable' in stderr, got {err!r}"
    )


def test_ado_probe_progress_failure_then_success(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Item 3b: failure path prints `✗ <error>`; subsequent success prints
    `✓ reachable`. Existing retry/abort logic unchanged."""
    import httpx

    call_count = {"n": 0}

    def _fail_then_succeed(_org: str) -> None:
        call_count["n"] += 1
        if call_count["n"] == 1:
            raise httpx.HTTPError("simulated 502")
        return None

    monkeypatch.setattr(init_mod, "_probe_ado", _fail_then_succeed)

    # TWO cycles of (org, project, email).
    answers: list[Any] = [
        "myorg", "MyProject", "test@example.com",
        "myorg", "MyProject", "test@example.com",
    ]
    fake = FakeQuestionary(answers)
    monkeypatch.setattr(init_mod, "questionary", fake)

    result = init_mod._prompt_ado_with_probe(current=None)
    assert result["ado_org"] == "myorg"
    assert call_count["n"] == 2

    err = capsys.readouterr().err
    assert "✗ simulated 502" in err, (
        f"expected '✗ simulated 502' in stderr, got {err!r}"
    )
    assert "✓ reachable" in err, (
        f"expected '✓ reachable' in stderr after recovery, got {err!r}"
    )

