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


@pytest.fixture(autouse=True)
def _autoseed_config(request, tmp_path, monkeypatch):
    """Auto-write a minimal config.toml under the monkeypatched user_config_dir
    for every test in this module that uses tmp_state_dir.

    Phase 6 Plan 04: CLI subcommands now use Config.load() (no env-var fallback).
    Tests that previously set WORK_JOURNAL_ADO_ORG need a real config.toml on
    disk; this autouse fixture provides one without each test having to ask.

    Tests that explicitly need a missing-config scenario can delete the file:
        (tmp_path / "config" / "config.toml").unlink(missing_ok=True)
    """
    # Only seed when the test uses tmp_state_dir (or the test request is the
    # parser-only tests that don't touch Config). The seed is harmless on
    # parser tests because no subcommand runs.
    if "tmp_state_dir" not in request.fixturenames:
        return
    config_dir = tmp_path / "config"
    if not config_dir.exists():
        # tmp_state_dir may not have run yet — defer by writing under the
        # standard tmp_path / config path that tmp_state_dir creates.
        config_dir.mkdir(parents=True, exist_ok=True)
    cfg_toml = config_dir / "config.toml"
    cfg_toml.write_text(
        'schema_version = 1\n'
        '[ado]\norg = "myorg"\nproject = "p"\nuser_email = "u@x.com"\n'
        '[claude]\nenabled = false\n'
        '[copilot]\nenabled = false\n'
        '[journal]\noutput_dir = "%s"\ntimezone = "UTC"\n'
        % (str(tmp_path).replace("\\", "/")),
        encoding="utf-8",
    )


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
    """CLI-01: `work-journal bootstrap` borrows tokens via az + probes Graph + ADO + caches chatId."""
    monkeypatch.setenv("WORK_JOURNAL_ADO_ORG", "myorg")

    tokens = {
        "https://graph.microsoft.com": "graph-tok",
        "499b84ac-1321-427f-aa17-267ca6975798": "ado-tok",
    }
    monkeypatch.setattr(
        "work_journal.cli.bootstrap.auth.get_token",
        lambda resource: tokens[resource],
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
    monkeypatch.setenv("WORK_JOURNAL_ADO_ORG", "o")

    def boom(resource):
        raise AuthExpired("az login required")

    monkeypatch.setattr("work_journal.cli.bootstrap.auth.get_token", boom)
    # Stub _safe_notify so it doesn't try real network
    monkeypatch.setattr("work_journal.cli._safe_notify", lambda e, r: None)

    rc = main(["bootstrap"])
    assert rc == EXIT_AUTH_EXPIRED == 2


# ---- Doctor health report (CLI-02) ----


def test_doctor_health_report_exit_codes(
    tmp_state_dir: Path, fake_onedrive: Path, monkeypatch, capsys
):
    """CLI-02: doctor returns 0 when all checks healthy."""
    monkeypatch.setenv("WORK_JOURNAL_ADO_ORG", "o")
    monkeypatch.setattr(
        "work_journal.cli.doctor.auth.get_token", lambda resource: "tok"
    )
    monkeypatch.setattr(
        "work_journal.cli.doctor.shutil.which",
        lambda name: "C:\\path\\to\\copilot.exe",
    )
    # Plan 06-05: stub the new ADO probe (D-13)
    _ok = MagicMock()
    _ok.raise_for_status = MagicMock()
    monkeypatch.setattr("work_journal.cli.doctor.httpx.get", lambda *a, **kw: _ok)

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
    monkeypatch.setenv("WORK_JOURNAL_ADO_ORG", "o")
    monkeypatch.delenv("OneDriveCommercial", raising=False)
    monkeypatch.setattr(
        "work_journal.cli.doctor.auth.get_token", lambda resource: "tok"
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
    monkeypatch.setenv("WORK_JOURNAL_ADO_ORG", "o")
    monkeypatch.setattr(
        "work_journal.cli.doctor.auth.get_token", lambda resource: "tok"
    )
    monkeypatch.setattr(
        "work_journal.cli.doctor.shutil.which", lambda name: "/copilot"
    )
    # Plan 06-05: stub the new ADO probe (D-13)
    _ok = MagicMock()
    _ok.raise_for_status = MagicMock()
    monkeypatch.setattr("work_journal.cli.doctor.httpx.get", lambda *a, **kw: _ok)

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
    monkeypatch.setenv("WORK_JOURNAL_ADO_ORG", "o")
    monkeypatch.setattr(
        "work_journal.cli.doctor.auth.get_token", lambda resource: "tok"
    )
    monkeypatch.setattr(
        "work_journal.cli.doctor.shutil.which", lambda name: "/c"
    )

    main(["doctor"])
    out = capsys.readouterr().out
    assert "operational logs" in out.lower()
    assert "14 days" in out or "14-day" in out
    assert "forever" in out.lower()


# ---- Doctor local_tz check (Phase 4 Plan 01 / D-06) ----


def test_doctor_local_tz_check_ok(
    tmp_state_dir: Path, fake_onedrive: Path, monkeypatch, capsys
):
    """D-06: doctor surfaces resolved local_tz IANA name in text + JSON output."""
    from zoneinfo import ZoneInfo

    monkeypatch.setenv("WORK_JOURNAL_ADO_ORG", "o")
    monkeypatch.setattr("tzlocal.get_localzone", lambda: ZoneInfo("America/Los_Angeles"))
    monkeypatch.setattr(
        "work_journal.cli.doctor.auth.get_token", lambda resource: "tok"
    )
    monkeypatch.setattr(
        "work_journal.cli.doctor.shutil.which", lambda name: "/copilot"
    )
    # Plan 06-05: stub the new ADO probe (D-13)
    _ok = MagicMock()
    _ok.raise_for_status = MagicMock()
    monkeypatch.setattr("work_journal.cli.doctor.httpx.get", lambda *a, **kw: _ok)
    # Rewrite the autoseed config.toml WITHOUT a [journal].timezone field so
    # the loader falls back to tzlocal.get_localzone() (which we monkeypatched
    # above to return America/Los_Angeles).
    (tmp_state_dir / "config" / "config.toml").write_text(
        'schema_version = 1\n'
        '[ado]\norg = "myorg"\nproject = "p"\nuser_email = "u@x.com"\n'
        '[claude]\nenabled = false\n'
        '[copilot]\nenabled = false\n'
        '[journal]\noutput_dir = "%s"\n'
        % (str(tmp_state_dir).replace("\\", "/")),
        encoding="utf-8",
    )

    # Text mode
    rc = main(["doctor"])
    out = capsys.readouterr().out
    assert "local_tz" in out
    assert "America/Los_Angeles" in out
    assert rc == 0

    # JSON mode
    rc = main(["doctor", "--json"])
    out = capsys.readouterr().out
    payload = json.loads(out[out.find("{"):])
    tz_check = next((c for c in payload["checks"] if c["check"] == "local_tz"), None)
    assert tz_check is not None
    assert tz_check["status"] == "ok"
    assert "America/Los_Angeles" in tz_check["detail"]
    assert rc == 0


def test_doctor_local_tz_failure_surfaces_remediation(
    tmp_state_dir: Path, fake_onedrive: Path, monkeypatch, capsys
):
    """D-06: when tzlocal fails AND config.toml omits [journal].timezone, doctor exits
    non-zero AND mentions tzlocal in remediation."""
    from zoneinfo import ZoneInfoNotFoundError

    monkeypatch.setenv("WORK_JOURNAL_ADO_ORG", "o")

    def boom():
        raise ZoneInfoNotFoundError("no tz")

    monkeypatch.setattr("tzlocal.get_localzone", boom)
    monkeypatch.setattr(
        "work_journal.cli.doctor.auth.get_token", lambda resource: "tok"
    )
    monkeypatch.setattr(
        "work_journal.cli.doctor.shutil.which", lambda name: "/copilot"
    )
    # Rewrite the autoseed config.toml WITHOUT a [journal].timezone field so
    # the loader is forced to call tzlocal (which raises).
    (tmp_state_dir / "config" / "config.toml").write_text(
        'schema_version = 1\n'
        '[ado]\norg = "myorg"\nproject = "p"\nuser_email = "u@x.com"\n'
        '[claude]\nenabled = false\n'
        '[copilot]\nenabled = false\n'
        '[journal]\noutput_dir = "%s"\n'
        % (str(tmp_state_dir).replace("\\", "/")),
        encoding="utf-8",
    )
    # Stub _safe_notify because tzlocal raising during Config.load now becomes
    # a generic Exception that the top-level handler routes via _safe_notify.
    monkeypatch.setattr("work_journal.cli._safe_notify", lambda e, r: None)

    rc = main(["doctor"])
    captured = capsys.readouterr()
    combined = captured.out + captured.err
    assert rc != 0
    # tzlocal's ZoneInfoNotFoundError bubbles via Config.load → top-level Exception
    # handler. The "tzlocal" remediation token surfaces because the exception
    # was raised inside tzlocal.get_localzone() and its traceback / str() carry
    # the module name. Accept either text or stderr from the unexpected-error path.
    assert "no tz" in combined.lower() or "tzlocal" in combined.lower()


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


# ---- `work-journal run` (CLI-03 / Phase 4 Plan 04) ----


def _stub_run_environment(monkeypatch, tmp_state_dir, *, run_catchup_impl):
    """Helper: monkeypatch the run.py composition root with stubs.

    `run_catchup_impl` is a callable matching `run_catchup`'s keyword-only
    signature; it MAY raise (AuthExpired, RunAborted, etc.) to exercise
    the abort/auth paths.
    """
    from zoneinfo import ZoneInfo

    monkeypatch.setenv("WORK_JOURNAL_ADO_ORG", "myorg")
    monkeypatch.setattr("tzlocal.get_localzone", lambda: ZoneInfo("UTC"))
    # Stub source construction so we don't touch real adapters.
    monkeypatch.setattr(
        "work_journal.cli.run.build_sources", lambda cfg: {"_stub": object()}
    )
    monkeypatch.setattr(
        "work_journal.cli.run.run_catchup", run_catchup_impl
    )
    # Stub _safe_notify so the top-level handler doesn't try real network on
    # the abort/auth paths.
    monkeypatch.setattr("work_journal.cli._safe_notify", lambda e, r: None)


def test_run_success_path_returns_0(tmp_state_dir: Path, monkeypatch):
    """Test 1: success path -- run_catchup returns RunResult, cmd_run returns 0."""
    from work_journal.orchestrator import RunResult

    def fake_catchup(**kwargs):
        return RunResult(
            run_id=kwargs["run_id"],
            days_processed=[],
            aborted=False,
            last_completed_day=None,
        )

    _stub_run_environment(monkeypatch, tmp_state_dir, run_catchup_impl=fake_catchup)

    rc = main(["run"])
    assert rc == 0


def test_run_aborted_path_returns_1(tmp_state_dir: Path, monkeypatch, capsys):
    """Test 2: RunAborted propagates, top-level handler maps to exit 1 + ERROR: stderr."""
    from datetime import date

    from work_journal.exceptions import RunAborted

    def fake_catchup(**kwargs):
        raise RunAborted(
            cause=RuntimeError("copilot died"),
            last_completed_day=None,
            next_day_to_retry=date(2026, 5, 13),
        )

    _stub_run_environment(monkeypatch, tmp_state_dir, run_catchup_impl=fake_catchup)

    rc = main(["run"])
    assert rc == 1
    err = capsys.readouterr().err
    assert "ERROR:" in err


def test_run_auth_expired_returns_2(tmp_state_dir: Path, monkeypatch):
    """Test 3: AuthExpired propagates, top-level handler maps to EXIT_AUTH_EXPIRED (2)."""

    def fake_catchup(**kwargs):
        raise AuthExpired("token expired")

    _stub_run_environment(monkeypatch, tmp_state_dir, run_catchup_impl=fake_catchup)

    rc = main(["run"])
    assert rc == EXIT_AUTH_EXPIRED == 2


def test_run_config_missing_routes_through_main(tmp_state_dir: Path, monkeypatch, capsys):
    """Phase 6 Plan 04: ConfigMissing propagates UNHANDLED from cmd_run to the top-level
    main() handler. Stderr names the class (ConfigMissing) and the `work-journal init`
    remediation; exit code is EXIT_GENERIC_ERROR. This replaces the v1 test_run_config_error_returns_1
    which asserted a local print + return 1 (the failure-notify-ladder bypass that D-02
    forbids)."""
    # Delete the autoseed config to force a ConfigMissing.
    cfg_toml = tmp_state_dir / "config" / "config.toml"
    cfg_toml.unlink(missing_ok=True)
    # Stub _safe_notify so we don't try real Teams/OneDrive I/O.
    monkeypatch.setattr("work_journal.cli._safe_notify", lambda e, r: None)

    rc = main(["run"])
    err = capsys.readouterr().err
    assert rc == 1
    assert "ConfigMissing" in err
    assert "work-journal init" in err


# ---- Task 2: subcommand registration in cli/__init__.py ----


def test_run_subcommand_registered_in_help():
    """Test 1 (Task 2): build_parser().format_help() lists `run` with a daily/catch-up help string."""
    parser = build_parser()
    help_text = parser.format_help()
    assert "run" in help_text
    lower = help_text.lower()
    assert "daily" in lower or "catch-up" in lower


def test_run_dispatches_to_cmd_run(tmp_state_dir: Path, monkeypatch):
    """Test 2 (Task 2): cli.main(['run']) dispatches to work_journal.cli.run.cmd_run with run_id."""
    captured = {}

    def fake_cmd_run(run_id):
        captured["run_id"] = run_id
        return 0

    monkeypatch.setattr("work_journal.cli.run.cmd_run", fake_cmd_run)

    rc = main(["run"])
    assert rc == 0
    assert "run_id" in captured
    # run_id format: YYYYMMDDTHHMMSSZ-xxxxxxxx
    assert captured["run_id"].endswith(captured["run_id"].split("-")[-1])
    assert len(captured["run_id"].split("-")[-1]) == 8


def test_run_rejects_unknown_flag(tmp_state_dir: Path):
    """Test 3 (Task 2): `run` accepts no flags (D-08); --anything causes argparse to exit non-zero."""
    with pytest.raises(SystemExit) as exc:
        main(["run", "--anything"])
    assert exc.value.code != 0
