"""Wave 0 xfail stub for idempotent re-run when v2 config already present (MIG-02)."""
from __future__ import annotations

from pathlib import Path

import pytest

_VALID_TOML_TEMPLATE = """\
schema_version = 1

[ado]
org = "msazure"
project = "OS"
user_email = "foo@microsoft.com"

[claude]
enabled = false

[copilot]
enabled = false

[journal]
output_dir = "${OneDriveCommercial}/work-journal"
timezone = "UTC"

[schedule]
daily_time = "17:30"

[catchup]
window_days = 7
"""


@pytest.mark.xfail(
    reason="Wave 0 stub — implemented in Plan 02 (detect short-circuit)",
    strict=False,
    raises=(ImportError, AssertionError, ModuleNotFoundError),
)
def test_migrate_already_v2_is_noop(
    tmp_state_dir: Path,
    fake_home: Path,
    fake_subprocess: dict,
    fake_onedrive: Path,
) -> None:
    """MIG-02: re-running migration with a valid v2 `config.toml` already at
    `default_config_path()` is a no-op — config bytes unchanged, exactly one
    `migrate.already_v2` log record."""
    from structlog.testing import capture_logs

    from work_journal.config import default_config_path
    from work_journal.migrate import migrate_v1_if_needed

    target = default_config_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(_VALID_TOML_TEMPLATE, encoding="utf-8")
    before = target.read_bytes()

    with capture_logs() as logs:
        migrate_v1_if_needed(target)

    after = target.read_bytes()
    assert after == before, "config.toml mutated on re-run — MIG-02 violation"
    already = [r for r in logs if r.get("event") == "migrate.already_v2"]
    assert len(already) == 1, f"Expected one migrate.already_v2; got {logs}"
    assert "config_path" in already[0], f"missing config_path in {already[0]}"
