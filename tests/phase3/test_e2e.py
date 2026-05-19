"""End-to-end: harvest (stub) -> filter -> summarize (mocked Copilot) -> render -> stdout."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from datetime import timezone

from work_journal.sources.base import ActivityItem, FetchResult, FetchStats


@dataclass
class _StubSource:
    name: str
    result: FetchResult

    def fetch(self, window):
        return self.result


def _set_min_env(monkeypatch, tmp_path):
    # Phase 6 Plan 04: Config is loaded from a config.toml under user_config_dir.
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


def _make_pr_authored() -> ActivityItem:
    return ActivityItem(
        kind="pr_authored",
        source="ado",
        occurred_at=dt.datetime(2026, 5, 8, 12, 0, tzinfo=timezone.utc),
        payload={"pr_id": 12345, "title": "fix retry logic", "url": "https://x/12345"},
    )


def _result_with(items, name="ado"):
    return FetchResult(
        items=items,
        stats=FetchStats(
            source_name=name, raw_count=len(items), kept_count=len(items),
            dropped_breakdown={}, fetch_status="ok", error=None,
        ),
    )


def test_e2e_kept_bullet_renders_to_stdout(tmp_path, monkeypatch, capsys):
    """Full pipeline: PR-authored item -> rendered bullet with citation on stdout."""
    from work_journal.cli import dry_run as dry_mod
    from work_journal.cli import main

    _set_min_env(monkeypatch, tmp_path)

    def _build(name, cfg):
        if name == "ado":
            return _StubSource(name="ado", result=_result_with([_make_pr_authored()], "ado"))
        return _StubSource(name=name, result=_result_with([], name))

    monkeypatch.setattr(dry_mod, "build_source", _build)

    # Mock Copilot to return a fenced JSON bullet citing PR 12345 (which IS in digest).
    canned = (
        "Some banner text\n"
        "```json\n"
        '{"prompt_version":"daily_v1","bullets":['
        '{"text":"Merged retry-logic fix","citation":"[PR 12345]","source_kind":"pr_authored"}'
        "]}\n"
        "```\n"
    )
    monkeypatch.setattr(dry_mod, "run_copilot", lambda prompt, **kw: canned)

    rc = main(["dry-run", "--date", "2026-05-08"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "## 2026-05-08" in out
    assert "Merged retry-logic fix [PR 12345]" in out
    assert "ADO:" in out  # status header


def test_e2e_hallucinated_citation_dropped(tmp_path, monkeypatch, capsys):
    """Bullet with citation not in digest is dropped by post-validator (D-11)."""
    from work_journal.cli import dry_run as dry_mod
    from work_journal.cli import main

    _set_min_env(monkeypatch, tmp_path)

    def _build(name, cfg):
        if name == "ado":
            return _StubSource(name="ado", result=_result_with([_make_pr_authored()], "ado"))
        return _StubSource(name=name, result=_result_with([], name))

    monkeypatch.setattr(dry_mod, "build_source", _build)

    # PR 99999 is NOT in the digest (digest only has PR 12345).
    canned = (
        "```json\n"
        '{"prompt_version":"daily_v1","bullets":['
        '{"text":"hallucinated bullet","citation":"[PR 99999]","source_kind":"pr_authored"}'
        "]}\n"
        "```\n"
    )
    monkeypatch.setattr(dry_mod, "run_copilot", lambda prompt, **kw: canned)

    rc = main(["dry-run", "--date", "2026-05-08"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "hallucinated bullet" not in out
    # Non-empty filter_report but validation drops everything -> post-validation marker
    assert "no substantive activity" in out


def test_e2e_summarizer_failure_exits_one(tmp_path, monkeypatch, capsys):
    """SummarizerUnavailable -> exit 1, error to stderr, no notify ladder."""
    from work_journal.cli import dry_run as dry_mod
    from work_journal.cli import main
    from work_journal.exceptions import SummarizerUnavailable

    _set_min_env(monkeypatch, tmp_path)

    def _build(name, cfg):
        if name == "ado":
            return _StubSource(name="ado", result=_result_with([_make_pr_authored()], "ado"))
        return _StubSource(name=name, result=_result_with([], name))

    monkeypatch.setattr(dry_mod, "build_source", _build)

    def _fail(*a, **kw):
        raise SummarizerUnavailable("copilot rc=127: not found")

    monkeypatch.setattr(dry_mod, "run_copilot", _fail)

    rc = main(["dry-run", "--date", "2026-05-08"])
    assert rc == 1
    err = capsys.readouterr().err
    assert "summarizer unavailable" in err.lower() or "copilot" in err.lower()
