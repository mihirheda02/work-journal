"""Migration detection-path tests (MIG-01, MIG-02, MIG-04).

Each test lazy-imports `work_journal.migrate.migrate_v1_if_needed` inside
the test body to keep the import surface in one place per test.
"""
from __future__ import annotations

import shutil
from pathlib import Path

import platformdirs
import pytest


def test_migrate_no_v1_signals_is_noop(
    tmp_state_dir: Path,
    fake_home: Path,
    fake_subprocess: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """MIG-04: clean teammate install — no v1 signals, no config written, one
    `migrate.no_v1_signals` log record."""
    from structlog.testing import capture_logs

    from work_journal.config import default_config_path
    from work_journal.migrate import migrate_v1_if_needed

    monkeypatch.delenv("WORK_JOURNAL_ADO_ORG", raising=False)
    monkeypatch.delenv("OneDriveCommercial", raising=False)
    # Strip filesystem signals.
    shutil.rmtree(fake_home / ".claude", ignore_errors=True)
    shutil.rmtree(fake_home / ".copilot", ignore_errors=True)
    # Strip subprocess-driven signals — the `fake_subprocess` dispatcher
    # returns canned success for both `az` and `Get-ScheduledTask`, so even
    # in a "no v1 signals" scenario those would fire. Override both probes
    # to None so probe_v1_signals returns a fully-empty MigrationSources.
    monkeypatch.setattr(
        "work_journal.migrate.detect._probe_az_user_email", lambda: None
    )
    monkeypatch.setattr(
        "work_journal.migrate.detect._probe_scheduled_task_time", lambda: None
    )

    target = default_config_path()
    with capture_logs() as logs:
        result = migrate_v1_if_needed(target)

    assert result is None
    assert target.exists() is False
    no_signal = [r for r in logs if r.get("event") == "migrate.no_v1_signals"]
    assert len(no_signal) == 1, f"Expected exactly one migrate.no_v1_signals; got {logs}"


def test_migrate_completed_all_signals(
    tmp_state_dir: Path,
    fake_v1_state_json: Path,
    fake_home: Path,
    fake_subprocess: dict,
    fake_v1_env_ado_org: str,
    fake_onedrive: Path,
) -> None:
    """MIG-01 + MIG-02: every v1 signal present → completed write + log line
    with `inferred_from` listing every probe that fired."""
    from structlog.testing import capture_logs

    from work_journal.config import Config, default_config_path
    from work_journal.migrate import migrate_v1_if_needed

    # `.env` lives where `_probe_dotenv` searches — the LOCALAPPDATA path
    # (which `tmp_state_dir` redirects to tmp_path/appdata). The probe order
    # is `cwd/.env` → `LOCALAPPDATA/work-journal/.env` → `cwd/../.env`.
    env_dir = Path(platformdirs.user_data_dir("work-journal", appauthor=False))
    env_dir.mkdir(parents=True, exist_ok=True)
    (env_dir / ".env").write_text("WORK_JOURNAL_ADO_PROJECT=OS\n", encoding="utf-8")

    target = default_config_path()
    with capture_logs() as logs:
        migrate_v1_if_needed(target)

    assert target.exists(), f"Expected config written to {target}"
    cfg = Config.load(path=target)
    assert cfg is not None

    completed = [r for r in logs if r.get("event") == "migrate.completed"]
    assert len(completed) == 1, f"Expected one migrate.completed; got {logs}"
    inferred = completed[0].get("inferred_from", [])
    expected_signals = {
        "WORK_JOURNAL_ADO_ORG",
        "az_account_show",
        "task_scheduler:Daily",
        "OneDriveCommercial",
        "fs:~/.claude/projects",
        "fs:~/.copilot/session-state",
        "dotenv",
    }
    missing = expected_signals - set(inferred)
    assert not missing, f"Missing inferred_from entries: {missing}; got {inferred}"


def test_migrate_partial_missing_ado_project(
    tmp_state_dir: Path,
    fake_v1_state_json: Path,
    fake_home: Path,
    fake_subprocess: dict,
    fake_v1_env_ado_org: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """MIG-04 partial path: WORK_JOURNAL_ADO_ORG set but no `.env` anywhere →
    no file written, `migrate.partial` log lists `ado.project` as missing."""
    from structlog.testing import capture_logs

    from work_journal.config import default_config_path
    from work_journal.migrate import migrate_v1_if_needed

    # Ensure no .env present in any of the probe's three candidate locations.
    for env_dir in (
        Path.cwd(),
        Path(platformdirs.user_data_dir("work-journal", appauthor=False)),
        Path.cwd().parent,
    ):
        env_path = env_dir / ".env"
        if env_path.exists():
            env_path.unlink()

    target = default_config_path()
    with capture_logs() as logs:
        migrate_v1_if_needed(target)

    assert target.exists() is False, "No config should be written on partial inference"
    partial = [r for r in logs if r.get("event") == "migrate.partial"]
    assert len(partial) == 1, f"Expected one migrate.partial; got {logs}"
    rec = partial[0]
    assert "ado.project" in rec.get("missing_fields", []), f"got {rec}"
    assert rec.get("remediation") == "work-journal init"
