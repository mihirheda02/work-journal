"""Wave 0 xfail stubs for migration log-line completeness + one-per-process (MIG-05)."""
from __future__ import annotations

from pathlib import Path

import pytest


@pytest.mark.xfail(
    reason="Wave 0 stub — implemented in Plan 02/03 (full happy-path log)",
    strict=False,
    raises=(ImportError, AssertionError, ModuleNotFoundError),
)
def test_migrate_log_line_field_completeness(
    tmp_state_dir: Path,
    fake_v1_state_json: Path,
    fake_home: Path,
    fake_subprocess: dict,
    fake_v1_env_ado_org: str,
    fake_onedrive: Path,
) -> None:
    """MIG-05: the `migrate.completed` record carries every documented field."""
    from structlog.testing import capture_logs

    from work_journal.config import default_config_path
    from work_journal.migrate import migrate_v1_if_needed

    (fake_home / ".env").write_text("WORK_JOURNAL_ADO_PROJECT=OS\n", encoding="utf-8")

    with capture_logs() as logs:
        migrate_v1_if_needed(default_config_path())

    completed = [r for r in logs if r.get("event") == "migrate.completed"]
    assert len(completed) == 1, f"Expected exactly one migrate.completed; got {logs}"
    rec = completed[0]
    for field in (
        "config_path",
        "inferred_from",
        "ado_org",
        "ado_project",
        "ado_user_email",
        "claude_enabled",
        "copilot_enabled",
        "journal_output_dir",
        "schedule_time",
    ):
        assert field in rec, f"missing field {field} in {rec}"


@pytest.mark.xfail(
    reason="Wave 0 stub — implemented in Plan 02 (_MIGRATION_ATTEMPTED guard)",
    strict=False,
    raises=(ImportError, AssertionError, ModuleNotFoundError),
)
def test_migrate_one_log_per_process(
    tmp_state_dir: Path,
    fake_v1_state_json: Path,
    fake_home: Path,
    fake_subprocess: dict,
    fake_v1_env_ado_org: str,
    fake_onedrive: Path,
) -> None:
    """MIG-05 idempotency-within-process: two successive `migrate_v1_if_needed`
    calls produce exactly one `migrate.completed` record — the
    `_MIGRATION_ATTEMPTED` module-level flag short-circuits the second."""
    from structlog.testing import capture_logs

    from work_journal.config import default_config_path
    from work_journal.migrate import migrate_v1_if_needed

    (fake_home / ".env").write_text("WORK_JOURNAL_ADO_PROJECT=OS\n", encoding="utf-8")

    target = default_config_path()
    with capture_logs() as logs:
        migrate_v1_if_needed(target)
        migrate_v1_if_needed(target)

    completed = [r for r in logs if r.get("event") == "migrate.completed"]
    assert len(completed) == 1, (
        f"Expected exactly one migrate.completed across two calls; got {len(completed)}: {logs}"
    )
