"""Migration write-path tests (MIG-01, MIG-03).

`test_migrate_writes_loadable_config` exercises the round-trip property:
migration-written TOML must be `Config.load`-able. When OneDrive is detected,
journal.output_dir is the resolved absolute path (no volatile env-var template).

`test_migrate_does_not_touch_state_json` enforces MIG-03: state.json
bytes + mtime_ns are bit-identical pre/post migration.
"""
from __future__ import annotations

import tomllib
from pathlib import Path

import platformdirs


def test_migrate_writes_loadable_config(
    tmp_state_dir: Path,
    fake_v1_state_json: Path,
    fake_home: Path,
    fake_subprocess: dict,
    fake_v1_env_ado_org: str,
    fake_onedrive: Path,
) -> None:
    """MIG-01 + MIG-02: written `config.toml` parses and satisfies the pydantic
    schema. When OneDrive is detected, journal.output_dir is the resolved
    absolute path (not a volatile env-var template)."""
    from work_journal.config import Config, default_config_path
    from work_journal.migrate import migrate_v1_if_needed

    # `.env` lives where `_probe_dotenv` searches — LOCALAPPDATA path.
    env_dir = Path(platformdirs.user_data_dir("work-journal", appauthor=False))
    env_dir.mkdir(parents=True, exist_ok=True)
    (env_dir / ".env").write_text("WORK_JOURNAL_ADO_PROJECT=OS\n", encoding="utf-8")

    target = default_config_path()
    migrate_v1_if_needed(target)

    raw = tomllib.loads(target.read_text(encoding="utf-8"))
    assert raw["schema_version"] == 1
    assert raw["ado"]["org"] == "msazure"
    expected_output_dir = str(fake_onedrive / "work-journal").replace("\\", "/")
    assert (
        raw["journal"]["output_dir"] == expected_output_dir
    ), "MIG: journal.output_dir must be the resolved OneDrive path when detected"
    cfg = Config.load(path=target)
    assert cfg is not None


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

    env_dir = Path(platformdirs.user_data_dir("work-journal", appauthor=False))
    env_dir.mkdir(parents=True, exist_ok=True)
    (env_dir / ".env").write_text("WORK_JOURNAL_ADO_PROJECT=OS\n", encoding="utf-8")

    from work_journal.config import default_config_path
    from work_journal.migrate import migrate_v1_if_needed

    migrate_v1_if_needed(default_config_path())

    after_bytes = fake_v1_state_json.read_bytes()
    after_mtime_ns = fake_v1_state_json.stat().st_mtime_ns
    assert after_bytes == before_bytes, "state.json content changed — MIG-03 violation"
    assert after_mtime_ns == before_mtime_ns, "state.json mtime_ns changed — MIG-03 violation"
