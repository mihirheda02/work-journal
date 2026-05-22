"""CLI integration: `work-journal show [YYYY-MM]` (CLI-05).

Mirrors tests/phase3/test_dry_run_cli.py shape: `_set_min_env`, `main([...])`,
`capsys`, `monkeypatch.setattr` patterns. Per 05-PATTERNS.md.
"""
from __future__ import annotations

import subprocess

import pytest


def _set_min_env(monkeypatch, tmp_path):
    # Phase 6 Plan 04: Config is loaded from %APPDATA%/work-journal/config.toml
    # via Config.load() — the old WORK_JOURNAL_ADO_ORG env var contract is gone.
    # Redirect user_config_dir under tmp_path and seed a minimal valid config.toml.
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
        '[journal]\noutput_dir = "%s/work-journal"\ntimezone = "UTC"\n'
        % (str(tmp_path).replace("\\", "/")),
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)  # cwd-independence smoke: subcommand still works


def _seed_journal(tmp_path, year: int, month: int, body: str) -> "object":
    """Create <tmp>/work-journal/YYYY/MM.md with the given body and return its Path."""
    journal = tmp_path / "work-journal" / f"{year:04d}" / f"{month:02d}.md"
    journal.parent.mkdir(parents=True, exist_ok=True)
    journal.write_text(body, encoding="utf-8")
    return journal


def test_show_help_prints(capsys):
    """`work-journal show --help` exits 0 and documents the positional `month` arg."""
    from work_journal.cli import main

    with pytest.raises(SystemExit) as excinfo:
        main(["show", "--help"])
    assert excinfo.value.code == 0
    out = capsys.readouterr().out
    assert "month" in out.lower()


def test_show_missing_month_friendly_stderr_exit_zero(tmp_path, monkeypatch, capsys):
    """D-07: missing month -> friendly stderr message + exit 0."""
    from work_journal.cli import main

    _set_min_env(monkeypatch, tmp_path)
    monkeypatch.setenv("OneDriveCommercial", str(tmp_path))
    # tmp_path/work-journal/2026/01.md does not exist
    rc = main(["show", "2026-01"])
    assert rc == 0
    err = capsys.readouterr().err
    assert "No journal for 2026-01" in err


def test_show_specific_month_prints_raw_when_no_renderer(tmp_path, monkeypatch, capsys):
    """File exists + shutil.which returns None -> raw markdown to stdout, exit 0."""
    from work_journal.cli import main
    from work_journal.cli import show as show_mod

    _set_min_env(monkeypatch, tmp_path)
    monkeypatch.setenv("OneDriveCommercial", str(tmp_path))
    body = "# May 2026\n\n## 2026-05-08\n\n- did a thing\n"
    _seed_journal(tmp_path, 2026, 5, body)

    # Force no renderer
    monkeypatch.setattr(show_mod.shutil, "which", lambda name: None)

    rc = main(["show", "2026-05"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "did a thing" in out
    assert "# May 2026" in out


def test_show_current_month_default(tmp_path, monkeypatch, capsys):
    """No positional arg -> derives year/month from cfg.local_tz now()."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from work_journal.cli import main
    from work_journal.cli import show as show_mod

    _set_min_env(monkeypatch, tmp_path)
    monkeypatch.setenv("OneDriveCommercial", str(tmp_path))
    # Pin tzlocal so cfg.local_tz is deterministic
    monkeypatch.setattr("tzlocal.get_localzone", lambda: ZoneInfo("America/Los_Angeles"))

    now_local = datetime.now(ZoneInfo("America/Los_Angeles"))
    year, month = now_local.year, now_local.month

    body = f"# Current month {year:04d}-{month:02d}\n\n- default-month sentinel\n"
    _seed_journal(tmp_path, year, month, body)

    monkeypatch.setattr(show_mod.shutil, "which", lambda name: None)

    rc = main(["show"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "default-month sentinel" in out


def test_show_renderer_invocation_glow_then_bat(tmp_path, monkeypatch, capsys):
    """Renderer detection order glow -> bat; subprocess.run called with correct argv."""
    from work_journal.cli import main
    from work_journal.cli import show as show_mod

    _set_min_env(monkeypatch, tmp_path)
    monkeypatch.setenv("OneDriveCommercial", str(tmp_path))
    body = "# May 2026\n\n## 2026-05-08\n\n- entry\n"
    _seed_journal(tmp_path, 2026, 5, body)

    # ---- glow path: shutil.which("glow") returns a fake path; run is spied ----
    captured: dict = {}

    def _spy(cmd, **kwargs):
        captured["cmd"] = cmd
        captured["input"] = kwargs.get("input")
        captured["text"] = kwargs.get("text")
        captured["encoding"] = kwargs.get("encoding")
        # Ensure no capture_output / stdout PIPE so glow/bat see TTY (RESEARCH §4)
        assert "capture_output" not in kwargs or kwargs.get("capture_output") in (None, False)
        assert kwargs.get("stdout") in (None,) or kwargs.get("stdout") is not subprocess.PIPE
        return subprocess.CompletedProcess(args=cmd, returncode=0)

    glow_path = "C:\\fake\\glow.exe"
    monkeypatch.setattr(show_mod.shutil, "which", lambda name: glow_path if name == "glow" else None)
    monkeypatch.setattr(show_mod.subprocess, "run", _spy)

    rc = main(["show", "2026-05"])
    assert rc == 0
    assert captured["cmd"] == [glow_path, "-"]
    assert captured["input"] == body
    assert captured["text"] is True
    assert captured["encoding"] == "utf-8"

    # ---- bat-only path: shutil.which("glow")==None, shutil.which("bat")==path ----
    captured.clear()
    bat_path = "C:\\fake\\bat.exe"

    def _which_bat(name):
        if name == "glow":
            return None
        if name == "bat":
            return bat_path
        return None

    monkeypatch.setattr(show_mod.shutil, "which", _which_bat)
    # spy still bound from above; re-bind to the fresh closure to keep things clean
    monkeypatch.setattr(show_mod.subprocess, "run", _spy)

    rc = main(["show", "2026-05"])
    assert rc == 0
    assert captured["cmd"] == [bat_path, "-l", "md", "-"]
    assert captured["input"] == body


def test_show_invalid_month_format(tmp_path, monkeypatch, capsys):
    """`work-journal show 2026/05` -> rc==1, stderr explains expected YYYY-MM."""
    from work_journal.cli import main

    _set_min_env(monkeypatch, tmp_path)
    monkeypatch.setenv("OneDriveCommercial", str(tmp_path))
    rc = main(["show", "2026/05"])
    assert rc == 1
    err = capsys.readouterr().err
    assert "expected YYYY-MM" in err
