"""CLI integration: `work-journal dry-run` (CLI-04).

Mirrors tests/sources/test_fetch_cli.py -- stub all v1 sources via
monkeypatching registry.build_source so the test is hermetic.
"""
from __future__ import annotations

from dataclasses import dataclass

import pytest

from work_journal.sources.base import FetchResult, FetchStats


@dataclass
class _StubSource:
    name: str
    result: FetchResult

    def fetch(self, window):
        return self.result


def _set_min_env(monkeypatch, tmp_path):
    # Phase 6 Plan 04: Config is loaded from a config.toml under user_config_dir.
    # Redirect platformdirs and seed a minimal valid config.toml.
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


def _empty_result(name: str) -> FetchResult:
    return FetchResult(
        items=[],
        stats=FetchStats(
            source_name=name, raw_count=0, kept_count=0,
            dropped_breakdown={}, fetch_status="ok", error=None,
        ),
    )


def test_dry_run_empty_day_prints_marker_and_skips_copilot(tmp_path, monkeypatch, capsys):
    """Empty-day path (FILT-05) prints '_(no substantive activity)_' and never invokes Copilot."""
    from work_journal.cli import dry_run as dry_mod
    from work_journal.cli import main

    _set_min_env(monkeypatch, tmp_path)
    monkeypatch.setattr(
        dry_mod, "build_source",
        lambda name, cfg: _StubSource(name=name, result=_empty_result(name)),
    )

    # Sentinel: if Copilot subprocess is invoked, fail. Patch on cli.dry_run
    # module because cli/dry_run.py uses `from ... import run_copilot` (bound
    # local name); patching summarize.copilot.run_copilot would not catch it.
    from work_journal.cli import dry_run as dry_mod_cp

    def _no_copilot(*a, **kw):
        raise AssertionError("Copilot was invoked on an empty day -- FILT-05 violation")

    monkeypatch.setattr(dry_mod_cp, "run_copilot", _no_copilot)

    rc = main(["dry-run", "--date", "2026-05-08"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "## 2026-05-08" in out
    assert "_(no substantive activity)_" in out


def test_dry_run_invalid_tz_exits_one(tmp_path, monkeypatch, capsys):
    from work_journal.cli import main
    _set_min_env(monkeypatch, tmp_path)
    rc = main(["dry-run", "--date", "2026-05-08", "--tz", "Not/AReal/Zone"])
    assert rc == 1
    err = capsys.readouterr().err
    assert "invalid --tz" in err.lower() or "tz" in err.lower()


def test_dry_run_invalid_date_exits_one(tmp_path, monkeypatch, capsys):
    from work_journal.cli import main
    _set_min_env(monkeypatch, tmp_path)
    rc = main(["dry-run", "--date", "not-a-date"])
    assert rc == 1


def test_dry_run_help_includes_date_and_tz(capsys):
    from work_journal.cli import main
    with pytest.raises(SystemExit) as excinfo:
        main(["dry-run", "--help"])
    assert excinfo.value.code == 0
    out = capsys.readouterr().out
    assert "--date" in out
    assert "--tz" in out


def test_dry_run_missing_date_argparse_error(capsys):
    from work_journal.cli import main
    with pytest.raises(SystemExit) as excinfo:
        main(["dry-run"])
    assert excinfo.value.code != 0


# --- D-07: --tz omitted => cfg.local_tz wins (Phase 4 Plan 02) ---------------


def test_dry_run_no_tz_flag_uses_cfg_local_tz(tmp_path, monkeypatch, caplog):
    """D-07: When --tz is omitted, cfg.local_tz is the source of truth (no UTC fallback)."""
    from zoneinfo import ZoneInfo

    from work_journal.cli import dry_run as dry_mod
    from work_journal.cli import main

    _set_min_env(monkeypatch, tmp_path)
    # Force tzlocal to return PDT so Config.load() populates cfg.local_tz with it.
    # Rewrite the seeded config.toml WITHOUT a [journal].timezone field so the
    # loader is forced to call tzlocal.get_localzone (which we monkeypatch).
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
        dry_mod, "build_source",
        lambda name, cfg: _StubSource(name=name, result=_empty_result(name)),
    )

    # Capture the local_tz that _parse_date_window receives.
    captured: dict = {}
    real_pdw = dry_mod._parse_date_window

    def _spy(date_str, local_tz):
        captured["local_tz"] = local_tz
        return real_pdw(date_str, local_tz)

    monkeypatch.setattr(dry_mod, "_parse_date_window", _spy)

    rc = main(["dry-run", "--date", "2026-03-15"])
    assert rc == 0
    assert captured["local_tz"] == ZoneInfo("America/Los_Angeles")
    # 2026-03-15 in PDT (UTC-7) => local midnight is 07:00 UTC.
    window = real_pdw("2026-03-15", captured["local_tz"])
    assert window[0].isoformat() == "2026-03-15T07:00:00+00:00"
    assert window[1].isoformat() == "2026-03-16T07:00:00+00:00"


def test_dry_run_explicit_tz_overrides_cfg_local_tz(tmp_path, monkeypatch):
    """Precedence preserved: --tz UTC wins even when cfg.local_tz is PDT."""
    from zoneinfo import ZoneInfo

    from work_journal.cli import dry_run as dry_mod
    from work_journal.cli import main

    _set_min_env(monkeypatch, tmp_path)
    monkeypatch.setattr("tzlocal.get_localzone", lambda: ZoneInfo("America/Los_Angeles"))

    monkeypatch.setattr(
        dry_mod, "build_source",
        lambda name, cfg: _StubSource(name=name, result=_empty_result(name)),
    )

    captured: dict = {}
    real_pdw = dry_mod._parse_date_window

    def _spy(date_str, local_tz):
        captured["local_tz"] = local_tz
        return real_pdw(date_str, local_tz)

    monkeypatch.setattr(dry_mod, "_parse_date_window", _spy)

    rc = main(["dry-run", "--date", "2026-03-15", "--tz", "UTC"])
    assert rc == 0
    assert captured["local_tz"] == ZoneInfo("UTC")
