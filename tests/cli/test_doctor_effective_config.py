"""Tests for Plan 06-05: doctor effective-config block + per-field validations.

Per D-13: doctor prints a TOML-shaped block of the resolved effective config
(no redaction — config has no secrets) and validates each path independently.
"""
from __future__ import annotations

import io
from contextlib import redirect_stdout
from pathlib import Path
from typing import Callable

import pytest

import work_journal.cli.doctor as doctor_mod
from work_journal.cli.doctor import (
    _format_effective_config,
    _check_journal_output_dir,
    _check_claude_sessions_path,
    _check_copilot_sessions_path,
    _check_ado_probe,
    cmd_doctor,
)
from work_journal.config import Config


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

_FULL_CONFIG_TEMPLATE = """\
schema_version = 1

[ado]
org = "myorg"
project = "MyProject"
user_email = "test@example.com"

[claude]
enabled = {claude_enabled}
{claude_path_line}

[copilot]
enabled = {copilot_enabled}
{copilot_path_line}

[journal]
output_dir = "{output_dir}"
timezone = "UTC"

[schedule]
daily_time = "17:30"

[catchup]
window_days = 7
"""


def _write_config(
    tmp_state_dir: Path,
    *,
    output_dir: Path | None = None,
    claude_enabled: bool = False,
    claude_path: Path | None = None,
    copilot_enabled: bool = False,
    copilot_path: Path | None = None,
) -> Path:
    """Write a config.toml under monkeypatched user_config_dir."""
    if output_dir is None:
        output_dir = tmp_state_dir / "OneDrive_Commercial" / "work-journal"
        output_dir.mkdir(parents=True, exist_ok=True)

    def _path_line(field: str, p: Path | None) -> str:
        if p is None:
            return ""
        return f'sessions_path = "{str(p).replace(chr(92), "/")}"'

    config_path = tmp_state_dir / "config" / "config.toml"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    text = _FULL_CONFIG_TEMPLATE.format(
        claude_enabled=str(claude_enabled).lower(),
        claude_path_line=_path_line("claude", claude_path),
        copilot_enabled=str(copilot_enabled).lower(),
        copilot_path_line=_path_line("copilot", copilot_path),
        output_dir=str(output_dir).replace("\\", "/"),
    )
    config_path.write_text(text, encoding="utf-8")
    return config_path


@pytest.fixture
def stub_probes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Stub external probes so cmd_doctor doesn't hit network / az / state."""
    import work_journal.auth as auth_mod
    import work_journal.state as state_mod
    from datetime import datetime, timezone as _tz
    from work_journal.state.models import WorkJournalState

    monkeypatch.setattr(auth_mod, "get_token", lambda resource: "fake-token")

    def _fake_state_load() -> WorkJournalState:
        return WorkJournalState(
            schema_version=1,
            last_successful_run_utc=datetime(2026, 5, 17, 12, 0, tzinfo=_tz.utc),
        )

    monkeypatch.setattr(state_mod, "load", _fake_state_load)
    monkeypatch.setattr(doctor_mod.state, "load", _fake_state_load)
    monkeypatch.setattr(doctor_mod, "_check_copilot_cli", lambda: "copilot: stubbed")
    monkeypatch.setattr(doctor_mod, "_check_onedrive", lambda: "onedrive: stubbed")

    # ADO probe — stub httpx.get inside doctor module
    class _OkResp:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"authenticatedUser": {"providerDisplayName": "ok"}}

    monkeypatch.setattr(doctor_mod.httpx, "get", lambda *a, **kw: _OkResp())


# ---------------------------------------------------------------------------
# Effective-config formatting
# ---------------------------------------------------------------------------


def test_format_effective_config_contains_section_headers(tmp_state_dir: Path) -> None:
    _write_config(tmp_state_dir, claude_enabled=False, copilot_enabled=False)
    cfg = Config.load()
    block = _format_effective_config(cfg)
    assert "schema_version = 1" in block
    assert "[ado]" in block
    assert "[claude]" in block
    assert "[copilot]" in block
    assert "[journal]" in block
    assert "[schedule]" in block
    assert "[catchup]" in block


def test_format_effective_config_no_redaction(tmp_state_dir: Path) -> None:
    """D-13: no secrets, no redaction markers."""
    _write_config(tmp_state_dir)
    cfg = Config.load()
    block = _format_effective_config(cfg)
    assert "***" not in block
    assert "redacted" not in block.lower()
    # user_email is surfaced (not hidden) per D-13
    assert "test@example.com" in block


def test_format_effective_config_emits_lowercase_bools(tmp_state_dir: Path) -> None:
    _write_config(tmp_state_dir, claude_enabled=True, claude_path=tmp_state_dir)
    cfg = Config.load()
    block = _format_effective_config(cfg)
    # TOML bools are lowercase — never `True`/`False`
    assert "enabled = true" in block
    assert "enabled = false" in block
    assert "= True" not in block
    assert "= False" not in block


# ---------------------------------------------------------------------------
# Per-path validation helpers
# ---------------------------------------------------------------------------


def test_check_journal_output_dir_ok(tmp_state_dir: Path) -> None:
    _write_config(tmp_state_dir)
    cfg = Config.load()
    result = _check_journal_output_dir(cfg)
    assert "writable" in result.lower()
    assert str(cfg.journal_output_dir_resolved) in result


def test_check_journal_output_dir_missing_raises(tmp_state_dir: Path) -> None:
    nonexistent = tmp_state_dir / "no_such_dir"
    _write_config(tmp_state_dir, output_dir=nonexistent)
    cfg = Config.load()
    with pytest.raises(RuntimeError, match="journal.output_dir"):
        _check_journal_output_dir(cfg)


def test_check_claude_sessions_path_disabled_returns_disabled(tmp_state_dir: Path) -> None:
    _write_config(tmp_state_dir, claude_enabled=False)
    cfg = Config.load()
    assert _check_claude_sessions_path(cfg) == "disabled"


def test_check_claude_sessions_path_enabled_ok(tmp_state_dir: Path) -> None:
    claude_path = tmp_state_dir / "claude_sessions"
    claude_path.mkdir(parents=True)
    _write_config(tmp_state_dir, claude_enabled=True, claude_path=claude_path)
    cfg = Config.load()
    result = _check_claude_sessions_path(cfg)
    assert str(claude_path) in result.replace("\\", "/").replace("//", "/") or "exists" in result.lower()


def test_check_claude_sessions_path_enabled_missing_raises(tmp_state_dir: Path) -> None:
    claude_path = tmp_state_dir / "no_claude_dir"
    _write_config(tmp_state_dir, claude_enabled=True, claude_path=claude_path)
    cfg = Config.load()
    with pytest.raises(RuntimeError, match="claude"):
        _check_claude_sessions_path(cfg)


def test_check_copilot_sessions_path_disabled_returns_disabled(tmp_state_dir: Path) -> None:
    _write_config(tmp_state_dir, copilot_enabled=False)
    cfg = Config.load()
    assert _check_copilot_sessions_path(cfg) == "disabled"


def test_check_copilot_sessions_path_enabled_missing_raises(tmp_state_dir: Path) -> None:
    copilot_path = tmp_state_dir / "no_copilot_dir"
    _write_config(tmp_state_dir, copilot_enabled=True, copilot_path=copilot_path)
    cfg = Config.load()
    with pytest.raises(RuntimeError, match="copilot"):
        _check_copilot_sessions_path(cfg)


def test_check_ado_probe_ok(tmp_state_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write_config(tmp_state_dir)
    cfg = Config.load()
    import work_journal.auth as auth_mod

    monkeypatch.setattr(auth_mod, "get_token", lambda resource: "fake-token")

    class _OkResp:
        def raise_for_status(self) -> None:
            return None

    monkeypatch.setattr(doctor_mod.httpx, "get", lambda *a, **kw: _OkResp())
    result = _check_ado_probe(cfg)
    assert "connectionData" in result or "OK" in result


def test_check_ado_probe_http_error_raises(tmp_state_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write_config(tmp_state_dir)
    cfg = Config.load()
    import work_journal.auth as auth_mod

    monkeypatch.setattr(auth_mod, "get_token", lambda resource: "fake-token")

    def _raise(*a, **kw):
        import httpx as _httpx

        raise _httpx.HTTPError("simulated failure")

    monkeypatch.setattr(doctor_mod.httpx, "get", _raise)
    with pytest.raises(Exception):
        _check_ado_probe(cfg)


# ---------------------------------------------------------------------------
# cmd_doctor end-to-end (uses the stubbed probes fixture)
# ---------------------------------------------------------------------------


def test_doctor_prints_effective_config_block(
    tmp_state_dir: Path, stub_probes: None
) -> None:
    _write_config(tmp_state_dir, claude_enabled=False, copilot_enabled=False)
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = cmd_doctor(run_id="test-run")
    out = buf.getvalue()
    assert "schema_version = 1" in out
    assert "[ado]" in out
    assert "[journal]" in out
    assert rc == 0


def test_doctor_reports_missing_output_dir(
    tmp_state_dir: Path, stub_probes: None
) -> None:
    nonexistent = tmp_state_dir / "absent_journal_dir"
    _write_config(tmp_state_dir, output_dir=nonexistent)
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = cmd_doctor(run_id="test-run")
    out = buf.getvalue()
    # Non-OK check should name the path (or the field name)
    assert "journal.output_dir" in out or str(nonexistent) in out.replace("\\", "/")
    # And doctor should return UNHEALTHY
    assert rc != 0


def test_doctor_skips_disabled_source_path_check(
    tmp_state_dir: Path, stub_probes: None
) -> None:
    _write_config(tmp_state_dir, claude_enabled=False, copilot_enabled=False)
    buf = io.StringIO()
    with redirect_stdout(buf):
        cmd_doctor(run_id="test-run")
    out = buf.getvalue()
    assert "disabled" in out  # both claude + copilot checks emit it


def test_doctor_reports_enabled_source_with_missing_path(
    tmp_state_dir: Path, stub_probes: None
) -> None:
    missing = tmp_state_dir / "ghost_claude"
    _write_config(tmp_state_dir, claude_enabled=True, claude_path=missing)
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = cmd_doctor(run_id="test-run")
    out = buf.getvalue()
    assert "claude" in out.lower()
    # non-OK marker (✗) somewhere in the output
    assert "✗" in out or "fail" in out.lower()
    assert rc != 0
