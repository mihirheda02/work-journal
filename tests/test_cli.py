"""CLI-01 (bootstrap), CLI-02 (doctor), NOTIF-03/D-07 (heartbeat) tests."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from work_journal import __version__
from work_journal.cli import (
    EXIT_AUTH_EXPIRED,
    EXIT_HEARTBEAT_STALE,
    EXIT_OK,
    build_parser,
    main,
    new_run_id,
)
from work_journal.exceptions import AuthExpired
from work_journal.state import RunState


# ---- argparse plumbing ----


def test_version_prints_and_exits(tmp_state_dir: Path, capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    captured = capsys.readouterr()
    assert __version__ in captured.out


def test_no_subcommand_exits_nonzero(tmp_state_dir: Path):
    with pytest.raises(SystemExit) as exc:
        main([])
    # argparse exits 2 on missing required subcommand
    assert exc.value.code != 0


def test_parser_has_three_subcommands():
    """W3: public-API test — parse each subcommand and verify ns.cmd."""
    parser = build_parser()
    for cmd in ("bootstrap", "doctor", "heartbeat"):
        ns = parser.parse_args([cmd])
        assert ns.cmd == cmd


def test_doctor_has_test_notify_and_json_flags():
    parser = build_parser()
    ns = parser.parse_args(["doctor", "--test-notify", "--json"])
    assert ns.cmd == "doctor"
    assert ns.test_notify is True
    assert ns.json is True


# ---- run_id format ----


def test_run_id_format():
    rid = new_run_id()
    # YYYYMMDDTHHMMSSZ-xxxxxxxx
    parts = rid.split("-")
    assert len(parts) == 2
    ts, suf = parts
    assert ts.endswith("Z")
    assert len(suf) == 8


# ---- Bootstrap dispatch (mock all I/O) ----


def test_bootstrap_command_dispatch(tmp_state_dir: Path, monkeypatch):
    """CLI-01: `work-journal bootstrap` calls cmd_bootstrap which exercises auth + probes + chatId cache."""
    monkeypatch.setenv("WORK_JOURNAL_TENANT_ID", "tenant-uuid")
    monkeypatch.setenv("WORK_JOURNAL_CLIENT_ID", "client-uuid")
    monkeypatch.setenv("WORK_JOURNAL_ADO_ORG", "myorg")

    mock_pca = MagicMock()
    monkeypatch.setattr(
        "work_journal.cli.bootstrap.auth.build_pca", lambda *a, **kw: mock_pca
    )
    monkeypatch.setattr(
        "work_journal.cli.bootstrap.auth.acquire_device_code",
        lambda pca, scopes: {"access_token": "graph-tok"},
    )
    monkeypatch.setattr(
        "work_journal.cli.bootstrap.auth.acquire_silent",
        lambda pca, scopes: "ado-tok",
    )

    def fake_get(url, headers=None, timeout=None):
        r = MagicMock(status_code=200, raise_for_status=MagicMock())
        if "graph.microsoft.com" in url:
            r.json.return_value = {"userPrincipalName": "alice@contoso.com"}
        else:
            r.json.return_value = {
                "authenticatedUser": {"providerDisplayName": "Alice"}
            }
        return r

    monkeypatch.setattr("work_journal.cli.bootstrap.httpx.get", fake_get)
    monkeypatch.setattr(
        "work_journal.cli.bootstrap.resolve_notes_to_self_chat_id",
        lambda *a, **kw: "self-chat-id-12345",
    )

    rc = main(["bootstrap"])
    assert rc == 0

    from work_journal.state import load

    s = load()
    assert s.notes_to_self_chat_id == "self-chat-id-12345"


def test_bootstrap_auth_expired_returns_2(tmp_state_dir: Path, monkeypatch):
    monkeypatch.setenv("WORK_JOURNAL_TENANT_ID", "t")
    monkeypatch.setenv("WORK_JOURNAL_CLIENT_ID", "c")
    monkeypatch.setenv("WORK_JOURNAL_ADO_ORG", "o")

    def boom(*a, **kw):
        raise AuthExpired("device flow rejected")

    monkeypatch.setattr(
        "work_journal.cli.bootstrap.auth.build_pca", lambda *a, **kw: MagicMock()
    )
    monkeypatch.setattr(
        "work_journal.cli.bootstrap.auth.acquire_device_code", boom
    )
    # Stub _safe_notify so it doesn't try real network
    monkeypatch.setattr("work_journal.cli._safe_notify", lambda e, r: None)

    rc = main(["bootstrap"])
    assert rc == EXIT_AUTH_EXPIRED == 2


# ---- Doctor health report (CLI-02) ----


def test_doctor_health_report_exit_codes(
    tmp_state_dir: Path, fake_onedrive: Path, monkeypatch, capsys
):
    """CLI-02: doctor returns 0 when all checks healthy."""
    monkeypatch.setenv("WORK_JOURNAL_TENANT_ID", "t")
    monkeypatch.setenv("WORK_JOURNAL_CLIENT_ID", "c")
    monkeypatch.setenv("WORK_JOURNAL_ADO_ORG", "o")
    monkeypatch.setattr(
        "work_journal.cli.doctor.auth.build_pca", lambda *a, **kw: MagicMock()
    )
    monkeypatch.setattr(
        "work_journal.cli.doctor.auth.acquire_silent", lambda pca, scopes: "tok"
    )
    monkeypatch.setattr(
        "work_journal.cli.doctor.shutil.which",
        lambda name: "C:\\path\\to\\copilot.exe",
    )

    rc = main(["doctor"])
    out = capsys.readouterr().out
    assert "✓ token_cache" in out
    assert "✓ onedrive" in out
    assert "✓ copilot_cli" in out
    assert "✓ state" in out
    assert "✓ last_run_age" in out
    assert "HEALTHY" in out
    assert rc == 0


def test_doctor_failed_check_returns_1(tmp_state_dir: Path, monkeypatch, capsys):
    monkeypatch.setenv("WORK_JOURNAL_TENANT_ID", "t")
    monkeypatch.setenv("WORK_JOURNAL_CLIENT_ID", "c")
    monkeypatch.setenv("WORK_JOURNAL_ADO_ORG", "o")
    monkeypatch.delenv("OneDriveCommercial", raising=False)
    monkeypatch.setattr(
        "work_journal.cli.doctor.auth.build_pca", lambda *a, **kw: MagicMock()
    )
    monkeypatch.setattr(
        "work_journal.cli.doctor.auth.acquire_silent", lambda pca, scopes: "tok"
    )
    monkeypatch.setattr(
        "work_journal.cli.doctor.shutil.which", lambda name: "/copilot"
    )

    rc = main(["doctor"])
    out = capsys.readouterr().out
    assert "✗ onedrive" in out
    assert "UNHEALTHY" in out
    assert rc == 1


def test_doctor_json_output(
    tmp_state_dir: Path, fake_onedrive: Path, monkeypatch, capsys
):
    monkeypatch.setenv("WORK_JOURNAL_TENANT_ID", "t")
    monkeypatch.setenv("WORK_JOURNAL_CLIENT_ID", "c")
    monkeypatch.setenv("WORK_JOURNAL_ADO_ORG", "o")
    monkeypatch.setattr(
        "work_journal.cli.doctor.auth.build_pca", lambda *a, **kw: MagicMock()
    )
    monkeypatch.setattr(
        "work_journal.cli.doctor.auth.acquire_silent", lambda pca, scopes: "tok"
    )
    monkeypatch.setattr(
        "work_journal.cli.doctor.shutil.which", lambda name: "/copilot"
    )

    rc = main(["doctor", "--json"])
    out = capsys.readouterr().out
    start = out.find("{")
    payload = json.loads(out[start:])
    assert payload["healthy"] is True
    assert any(c["check"] == "token_cache" for c in payload["checks"])
    assert rc == 0


def test_doctor_d06_distinction_in_human_output(
    tmp_state_dir: Path, fake_onedrive: Path, monkeypatch, capsys
):
    """D-06: doctor output distinguishes operational logs (14d) from journal content (forever)."""
    monkeypatch.setenv("WORK_JOURNAL_TENANT_ID", "t")
    monkeypatch.setenv("WORK_JOURNAL_CLIENT_ID", "c")
    monkeypatch.setenv("WORK_JOURNAL_ADO_ORG", "o")
    monkeypatch.setattr(
        "work_journal.cli.doctor.auth.build_pca", lambda *a, **kw: MagicMock()
    )
    monkeypatch.setattr(
        "work_journal.cli.doctor.auth.acquire_silent", lambda pca, scopes: "tok"
    )
    monkeypatch.setattr(
        "work_journal.cli.doctor.shutil.which", lambda name: "/c"
    )

    main(["doctor"])
    out = capsys.readouterr().out
    assert "operational logs" in out.lower()
    assert "14 days" in out or "14-day" in out
    assert "forever" in out.lower()


# ---- Heartbeat (NOTIF-03 / D-07) ----


def test_heartbeat_fresh_returns_0(tmp_state_dir: Path, monkeypatch):
    from work_journal import state as state_mod

    s = RunState(
        last_successful_run_utc=datetime.now(timezone.utc) - timedelta(days=1)
    )
    state_mod.save(s)

    monkeypatch.setattr(
        "work_journal.notify.ladder._default_eventlog", lambda e, r: None
    )

    rc = main(["heartbeat"])
    assert rc == EXIT_OK == 0


def test_heartbeat_stale_returns_3(tmp_state_dir: Path, monkeypatch):
    from work_journal import state as state_mod

    s = RunState(
        last_successful_run_utc=datetime.now(timezone.utc) - timedelta(days=10)
    )
    state_mod.save(s)

    monkeypatch.setattr(
        "work_journal.notify.ladder._default_eventlog", lambda e, r: None
    )

    rc = main(["heartbeat"])
    assert rc == EXIT_HEARTBEAT_STALE == 3
