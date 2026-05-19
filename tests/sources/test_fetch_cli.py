"""End-to-end tests for `work-journal fetch <source>`.

Approach: monkeypatch build_source() (re-imported in cli.fetch) to return a
stub that yields a known FetchResult; assert exit codes, JSON output shape,
and rejection of v2-deferred source names.

Per .planning/phases/02-sources/02-CONTEXT.md Pivot 2026-05-08, M365 source
names (outlook, calendar, teams) MUST be rejected at the argparse layer.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone

import pytest

from work_journal.sources.base import ActivityItem, FetchResult, FetchStats


@dataclass
class _StubSource:
    """Minimal Source stub that returns a pre-built FetchResult."""

    name: str
    result: FetchResult

    def fetch(self, window):
        return self.result


def _make_result(source_name="claude", status="ok", items=None, error=None):
    items = items or []
    return FetchResult(
        items=items,
        stats=FetchStats(
            source_name=source_name,
            raw_count=len(items),
            kept_count=len(items),
            dropped_breakdown={},
            fetch_status=status,
            error=error,
        ),
    )


def _set_min_env(monkeypatch, tmp_path):
    """Provide the minimum env for Config.load() to succeed (Phase 6 Plan 04)."""
    config_dir = tmp_path / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    log_dir = tmp_path / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("platformdirs.user_config_dir", lambda *a, **kw: str(config_dir))
    monkeypatch.setattr("platformdirs.user_data_dir", lambda *a, **kw: str(data_dir))
    monkeypatch.setattr("platformdirs.user_log_dir", lambda *a, **kw: str(log_dir))
    (config_dir / "config.toml").write_text(
        'schema_version = 1\n'
        '[ado]\norg = "myorg"\nproject = "p"\nuser_email = "u@x.com"\n'
        '[claude]\nenabled = false\n'
        '[copilot]\nenabled = false\n'
        '[journal]\noutput_dir = "%s"\ntimezone = "UTC"\n'
        % (str(tmp_path).replace("\\", "/")),
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)


def test_fetch_unknown_source_argparse_rejects(tmp_path, monkeypatch, capsys):
    """argparse `choices=` rejects M365 names BEFORE cmd_fetch sees them."""
    from work_journal.cli import main

    _set_min_env(monkeypatch, tmp_path)
    with pytest.raises(SystemExit) as exc:
        main(["fetch", "outlook", "--date", "2026-05-08"])
    # argparse exits 2 on invalid choice
    assert exc.value.code != 0
    err = capsys.readouterr().err
    assert "outlook" in err.lower() or "invalid choice" in err.lower()


def test_fetch_ok_status_exits_zero(tmp_path, monkeypatch):
    from work_journal.cli import main
    from work_journal.cli import fetch as fetch_mod

    _set_min_env(monkeypatch, tmp_path)
    item = ActivityItem(
        kind="coding_session",
        source="claude",
        occurred_at=datetime(2026, 5, 8, 12, tzinfo=timezone.utc),
        payload={
            "tool": "claude",
            "project_path": "/x",
            "session_start_ts": datetime(2026, 5, 8, 11, tzinfo=timezone.utc),
            "session_end_ts": datetime(2026, 5, 8, 12, tzinfo=timezone.utc),
            "intent": "do thing",
            "files_modified": [],
            "commands_run": [],
            "prompt_count": 1,
        },
    )
    monkeypatch.setattr(
        fetch_mod,
        "build_source",
        lambda name, cfg: _StubSource(name=name, result=_make_result("claude", "ok", [item])),
    )
    rc = main(["fetch", "claude", "--date", "2026-05-08"])
    assert rc == 0


def test_fetch_failed_status_exits_nonzero(tmp_path, monkeypatch):
    from work_journal.cli import main
    from work_journal.cli import fetch as fetch_mod

    _set_min_env(monkeypatch, tmp_path)
    monkeypatch.setattr(
        fetch_mod,
        "build_source",
        lambda name, cfg: _StubSource(
            name=name, result=_make_result("ado", "failed", [], error="auth gone")
        ),
    )
    rc = main(["fetch", "ado", "--date", "2026-05-08"])
    assert rc != 0


def test_fetch_zero_items_still_ok(tmp_path, monkeypatch):
    """Light day: kept=0 + status=ok must still exit 0 (ROADMAP SC1)."""
    from work_journal.cli import main
    from work_journal.cli import fetch as fetch_mod

    _set_min_env(monkeypatch, tmp_path)
    monkeypatch.setattr(
        fetch_mod,
        "build_source",
        lambda name, cfg: _StubSource(name=name, result=_make_result("claude", "ok", [])),
    )
    rc = main(["fetch", "claude", "--date", "2026-05-08"])
    assert rc == 0


def test_fetch_json_output_shape(tmp_path, monkeypatch, capsys):
    from work_journal.cli import main
    from work_journal.cli import fetch as fetch_mod

    _set_min_env(monkeypatch, tmp_path)
    item = ActivityItem(
        kind="pr_authored",
        source="ado",
        occurred_at=datetime(2026, 5, 8, 12, tzinfo=timezone.utc),
        payload={"pr_id": 1, "pr_url": "https://x", "pr_title": "t"},
    )
    monkeypatch.setattr(
        fetch_mod,
        "build_source",
        lambda name, cfg: _StubSource(name=name, result=_make_result("ado", "ok", [item])),
    )
    rc = main(["fetch", "ado", "--date", "2026-05-08", "--json"])
    assert rc == 0
    out = capsys.readouterr().out
    # JSON object starts at the first `{` in stdout.
    payload = json.loads(out[out.index("{"):])
    assert payload["source"] == "ado"
    assert payload["stats"]["fetch_status"] == "ok"
    assert payload["items"][0]["kind"] == "pr_authored"
    assert payload["items"][0]["payload"]["pr_id"] == 1
    assert "window" in payload
    assert "start_utc" in payload["window"]


def test_fetch_rejects_v2_deferred_source_names_via_argparse():
    """Argparse `choices=` is the primary defense — verify all three M365 names rejected."""
    from work_journal.cli import build_parser

    p = build_parser()
    for deferred in ("outlook", "calendar", "teams"):
        with pytest.raises(SystemExit):
            p.parse_args(["fetch", deferred, "--date", "2026-05-08"])


def test_fetch_argparse_accepts_v1_sources():
    from work_journal.cli import build_parser

    p = build_parser()
    for name in ("ado", "claude", "copilot"):
        ns = p.parse_args(["fetch", name, "--date", "2026-05-08"])
        assert ns.cmd == "fetch"
        assert ns.source == name
        assert ns.date == "2026-05-08"


# --- --tz flag (260510-hay-fetch-tz-flag) ----------------------------------


def test_fetch_tz_flag_builds_local_day_window(tmp_path, monkeypatch, capsys):
    """--tz America/Los_Angeles + --date 2026-05-08 => UTC start at 07:00Z (PDT)."""
    from work_journal.cli import main
    from work_journal.cli import fetch as fetch_mod

    _set_min_env(monkeypatch, tmp_path)
    monkeypatch.setattr(
        fetch_mod,
        "build_source",
        lambda name, cfg: _StubSource(name=name, result=_make_result("ado", "ok", [])),
    )
    rc = main([
        "fetch", "ado",
        "--date", "2026-05-08",
        "--tz", "America/Los_Angeles",
        "--json",
    ])
    assert rc == 0
    out = capsys.readouterr().out
    payload = json.loads(out[out.index("{"):])
    # 2026-05-08 is in PDT (UTC-7), so local midnight => 07:00 UTC.
    assert payload["window"]["start_utc"] == "2026-05-08T07:00:00+00:00"
    assert payload["window"]["end_utc"] == "2026-05-09T07:00:00+00:00"


def test_fetch_tz_flag_invalid_iana_returns_nonzero(tmp_path, monkeypatch, capsys):
    """Bogus IANA name => non-zero exit with helpful message, no fetch attempt."""
    from work_journal.cli import main
    from work_journal.cli import fetch as fetch_mod

    _set_min_env(monkeypatch, tmp_path)
    called = {"build": False}

    def _stub(name, cfg):
        called["build"] = True
        return _StubSource(name=name, result=_make_result(name, "ok", []))

    monkeypatch.setattr(fetch_mod, "build_source", _stub)
    rc = main(["fetch", "ado", "--date", "2026-05-08", "--tz", "Foo/Bar"])
    assert rc == 1
    assert called["build"] is False  # short-circuited before source build
    out = capsys.readouterr().out
    assert "invalid --tz" in out.lower()


def test_fetch_tz_flag_ignored_with_explicit_start_end(tmp_path, monkeypatch, capsys):
    """--start/--end carry their own offset; --tz is ignored (no error, no override)."""
    from work_journal.cli import main
    from work_journal.cli import fetch as fetch_mod

    _set_min_env(monkeypatch, tmp_path)
    monkeypatch.setattr(
        fetch_mod,
        "build_source",
        lambda name, cfg: _StubSource(name=name, result=_make_result("ado", "ok", [])),
    )
    rc = main([
        "fetch", "ado",
        "--start", "2026-05-08T00:00:00+00:00",
        "--end", "2026-05-09T00:00:00+00:00",
        "--tz", "America/Los_Angeles",  # ignored
        "--json",
    ])
    assert rc == 0
    out = capsys.readouterr().out
    payload = json.loads(out[out.index("{"):])
    # Window comes from --start/--end as-is (UTC), not shifted by --tz.
    assert payload["window"]["start_utc"] == "2026-05-08T00:00:00+00:00"
    assert payload["window"]["end_utc"] == "2026-05-09T00:00:00+00:00"


# --- D-07: --tz omitted => cfg.local_tz wins (Phase 4 Plan 02) ---------------


def test_fetch_no_tz_flag_uses_cfg_local_tz(tmp_path, monkeypatch, capsys):
    """D-07: When --tz is omitted, cfg.local_tz determines the local-day window."""
    from zoneinfo import ZoneInfo

    from work_journal.cli import main
    from work_journal.cli import fetch as fetch_mod

    _set_min_env(monkeypatch, tmp_path)
    # Rewrite the seeded config.toml WITHOUT a [journal].timezone field so the
    # loader falls back to tzlocal.get_localzone (which we monkeypatch below).
    (tmp_path / "config" / "config.toml").write_text(
        'schema_version = 1\n'
        '[ado]\norg = "myorg"\nproject = "p"\nuser_email = "u@x.com"\n'
        '[claude]\nenabled = false\n'
        '[copilot]\nenabled = false\n'
        '[journal]\noutput_dir = "%s"\n'
        % (str(tmp_path).replace("\\", "/")),
        encoding="utf-8",
    )
    monkeypatch.setattr("tzlocal.get_localzone", lambda: ZoneInfo("America/Los_Angeles"))
    monkeypatch.setattr(
        fetch_mod,
        "build_source",
        lambda name, cfg: _StubSource(name=name, result=_make_result("ado", "ok", [])),
    )
    rc = main(["fetch", "ado", "--date", "2026-05-08", "--json"])
    assert rc == 0
    out = capsys.readouterr().out
    payload = json.loads(out[out.index("{"):])
    # 2026-05-08 in PDT (UTC-7) => 07:00Z; identical to the explicit --tz case.
    assert payload["window"]["start_utc"] == "2026-05-08T07:00:00+00:00"
    assert payload["window"]["end_utc"] == "2026-05-09T07:00:00+00:00"
