"""Shared pytest fixtures for work-journal tests."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import pytest


@pytest.fixture
def tmp_state_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Redirect platformdirs.user_data_dir + user_log_dir + user_config_dir to tmp_path.

    Use this in any test that touches state.json, log files, or config.toml
    so we never write into the real %LOCALAPPDATA%/work-journal/ or
    %APPDATA%/work-journal/ during tests.
    """
    data_dir = tmp_path / "appdata"
    log_dir = tmp_path / "logs"
    config_dir = tmp_path / "config"
    data_dir.mkdir(parents=True, exist_ok=True)
    log_dir.mkdir(parents=True, exist_ok=True)
    config_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("platformdirs.user_data_dir", lambda *a, **kw: str(data_dir))
    monkeypatch.setattr("platformdirs.user_log_dir", lambda *a, **kw: str(log_dir))
    monkeypatch.setattr("platformdirs.user_config_dir", lambda *a, **kw: str(config_dir))
    return tmp_path


_MIN_CONFIG_TOML = """\
schema_version = 1

[ado]
org = "myorg"
project = "MyProject"
user_email = "test@example.com"

[claude]
enabled = false

[copilot]
enabled = false

[journal]
output_dir = "{output_dir}"
timezone = "UTC"

[schedule]
daily_time = "17:30"

[catchup]
window_days = 7
"""


@pytest.fixture
def seed_config(tmp_state_dir: Path) -> Path:
    """Write a minimal valid config.toml under the monkeypatched user_config_dir.

    Phase 6 Plan 04: CLI subcommands now call `Config.load()` (Plan 06-02) which
    requires a config.toml on disk. Pre-Phase-6 tests set `WORK_JOURNAL_ADO_ORG`
    to make `Config.from_env` succeed; that contract is gone. Use this fixture
    instead — depends on `tmp_state_dir` so platformdirs.user_config_dir already
    points at a tmp path.

    Returns the Path to the written config.toml.
    """
    output_dir = tmp_state_dir / "OneDrive_Commercial" / "work-journal"
    output_dir.mkdir(parents=True, exist_ok=True)
    config_path = tmp_state_dir / "config" / "config.toml"
    # `{output_dir}` is the only template token; format manually so Windows
    # backslashes don't confuse str.format.
    config_path.write_text(
        _MIN_CONFIG_TOML.replace("{output_dir}", str(output_dir).replace("\\", "/")),
        encoding="utf-8",
    )
    return config_path


@pytest.fixture
def frozen_clock() -> Callable[[], datetime]:
    """Returns a callable that always returns 2026-05-07T17:30:00+00:00."""
    fixed = datetime(2026, 5, 7, 17, 30, 0, tzinfo=timezone.utc)
    return lambda: fixed


@pytest.fixture
def fake_onedrive(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Set %OneDriveCommercial% to a tmp dir; return that dir."""
    od = tmp_path / "OneDrive_Commercial"
    od.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("OneDriveCommercial", str(od))
    return od
