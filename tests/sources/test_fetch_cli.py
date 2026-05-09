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
    """Provide the minimum env for Config.from_env() to succeed."""
    monkeypatch.setenv("WORK_JOURNAL_ADO_ORG", "myorg")
    monkeypatch.chdir(tmp_path)  # avoid picking up a stray .env from the repo root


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
