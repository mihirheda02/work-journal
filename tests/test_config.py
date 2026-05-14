"""Config tests (Phase 4 Plan 01): local_tz resolution via tzlocal."""
from __future__ import annotations

from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pytest

from work_journal.config import Config, ConfigError


def test_from_env_resolves_local_tz_via_tzlocal(monkeypatch):
    """D-05: Config.from_env populates cfg.local_tz with a ZoneInfo instance."""
    fake_tz = ZoneInfo("America/Los_Angeles")
    monkeypatch.setattr("tzlocal.get_localzone", lambda: fake_tz)

    cfg = Config.from_env(env={"WORK_JOURNAL_ADO_ORG": "msazure"})
    assert isinstance(cfg.local_tz, ZoneInfo)
    assert str(cfg.local_tz) == "America/Los_Angeles"
    assert cfg.ado_org == "msazure"


def test_from_env_wraps_tzlocal_failure_as_config_error(monkeypatch):
    """D-06: tzlocal lookup failure surfaces as ConfigError with actionable remediation."""

    def boom():
        raise ZoneInfoNotFoundError("No such tz")

    monkeypatch.setattr("tzlocal.get_localzone", boom)

    with pytest.raises(ConfigError) as exc:
        Config.from_env(env={"WORK_JOURNAL_ADO_ORG": "msazure"})

    msg = str(exc.value)
    assert "tzlocal" in msg
    assert "tzdata" in msg


def test_from_env_missing_ado_org_still_raises(monkeypatch):
    """Regression: WORK_JOURNAL_ADO_ORG missing raises ConfigError referencing the env var."""
    # tzlocal should not even be called when ado_org is missing, but stub it
    # defensively so the test fails for the right reason if ordering changes.
    monkeypatch.setattr(
        "tzlocal.get_localzone", lambda: ZoneInfo("UTC")
    )

    with pytest.raises(ConfigError) as exc:
        Config.from_env(env={})

    assert "WORK_JOURNAL_ADO_ORG" in str(exc.value)
