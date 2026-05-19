"""Wave 0 xfail stubs for migration write paths (MIG-01, MIG-03).

`test_migrate_writes_loadable_config` exercises the round-trip property:
migration-written TOML must be `Config.load`-able and preserve the
literal `${OneDriveCommercial}` template (RESEARCH Pitfall 4).

`test_migrate_does_not_touch_state_json` enforces MIG-03: state.json
bytes + mtime_ns are bit-identical pre/post migration.
"""
from __future__ import annotations

import tomllib
from pathlib import Path

import pytest


@pytest.mark.xfail(
    reason="Wave 0 stub — implemented in Plan 03 (emit)",
    strict=False,
    raises=(ImportError, AssertionError, ModuleNotFoundError),
)
def test_migrate_writes_loadable_config(
    tmp_state_dir: Path,
    fake_v1_state_json: Path,
    fake_home: Path,
    fake_subprocess: dict,
    fake_v1_env_ado_org: str,
    fake_onedrive: Path,
) -> None:
    """MIG-01 + MIG-02: written `config.toml` parses, satisfies the pydantic
    schema, and preserves the literal `${OneDriveCommercial}` template per
    RESEARCH Pitfall 4 (NOT the env-resolved path)."""
    from work_journal.config import Config, default_config_path
    from work_journal.migrate import migrate_v1_if_needed

    (fake_home / ".env").write_text("WORK_JOURNAL_ADO_PROJECT=OS\n", encoding="utf-8")

    target = default_config_path()
    migrate_v1_if_needed(target)

    raw = tomllib.loads(target.read_text(encoding="utf-8"))
    assert raw["schema_version"] == 1
    assert raw["ado"]["org"] == "msazure"
    assert (
        raw["journal"]["output_dir"] == "${OneDriveCommercial}/work-journal"
    ), "MIG: journal.output_dir must be the LITERAL template, not the resolved path"
    cfg = Config.load(path=target)
    assert cfg is not None


@pytest.mark.xfail(
    reason="Wave 0 stub — implemented in Plan 02/03 (detect + emit)",
    strict=False,
    raises=(ImportError, AssertionError, ModuleNotFoundError),
)
def test_migrate_does_not_touch_state_json(
    tmp_state_dir: Path,
    fake_v1_state_json: Path,
    fake_home: Path,
    fake_subprocess: dict,
    fake_v1_env_ado_org: str,
    fake_onedrive: Path,
) -> None:
    """MIG-03: state.json is preserved bit-identical (bytes + mtime_ns) across
    a successful migration run. Uses a sentinel to detect any re-serialization."""
    # Overwrite the fixture's state.json with a sentinel payload so any rewrite
    # (even one that preserves logical fields) flips bytes.
    sentinel = b'{"schema_version":1,"sentinel":"DO-NOT-MODIFY"}'
    fake_v1_state_json.write_bytes(sentinel)
    before_bytes = fake_v1_state_json.read_bytes()
    before_mtime_ns = fake_v1_state_json.stat().st_mtime_ns

    (fake_home / ".env").write_text("WORK_JOURNAL_ADO_PROJECT=OS\n", encoding="utf-8")

    from work_journal.config import default_config_path
    from work_journal.migrate import migrate_v1_if_needed

    migrate_v1_if_needed(default_config_path())

    after_bytes = fake_v1_state_json.read_bytes()
    after_mtime_ns = fake_v1_state_json.stat().st_mtime_ns
    assert after_bytes == before_bytes, "state.json content changed — MIG-03 violation"
    assert after_mtime_ns == before_mtime_ns, "state.json mtime_ns changed — MIG-03 violation"
