"""Config loader tests (Phase 6 Plan 02): pydantic v2 schema + TOML + env-var expansion.

Coverage of D-01 (no env fallback), D-03 (config path under Roaming AppData),
D-04 (${VAR} expansion + MissingEnvVar), D-05 (enabled-bool gates sessions_path),
D-06 (schema_version=1 hard-required). Mirrors the shape of tests/test_state.py.
"""
from __future__ import annotations

from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from work_journal.config import (
    SCHEMA_VERSION,
    Config,
    ConfigAdo,
    ConfigCatchup,
    ConfigClaude,
    ConfigCopilot,
    ConfigJournal,
    ConfigSchedule,
    default_config_path,
    load,
)
from work_journal.exceptions import ConfigInvalid, ConfigMissing, MissingEnvVar


# ---- minimal valid TOML helper -------------------------------------------------

_VALID_TOML_TEMPLATE = """\
schema_version = 1

[ado]
org = "msazure"
project = "One"
user_email = "mihirheda@microsoft.com"

[claude]
enabled = true
sessions_path = "C:/Users/test/.claude/projects"

[copilot]
enabled = true
sessions_path = "C:/Users/test/.copilot/session-state"

[journal]
output_dir = "C:/Users/test/OneDrive/work-journal"
timezone = "America/Los_Angeles"

[schedule]
daily_time = "17:30"

[catchup]
window_days = 7
"""


def _write_config(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")


# ---- D-03: path resolution ----------------------------------------------------


def test_config_path_under_appdata_roaming(tmp_state_dir: Path):
    """D-03: default_config_path resolves under the monkeypatched user_config_dir."""
    path = default_config_path()
    assert path.name == "config.toml"
    # tmp_state_dir fixture redirected user_config_dir to tmp_path/config
    assert "config" in str(path)
    assert str(tmp_state_dir) in str(path)


def test_load_raises_ConfigMissing_when_no_file(tmp_state_dir: Path):
    """Per D-01: config.toml is hard-required — absent file raises ConfigMissing."""
    path = default_config_path()
    assert not path.exists()
    with pytest.raises(ConfigMissing):
        load(path=path)


# ---- happy path + D-06 schema_version ---------------------------------------


def test_schema_version_1_loads(tmp_state_dir: Path, monkeypatch):
    monkeypatch.setattr("tzlocal.get_localzone", lambda: ZoneInfo("UTC"))
    path = default_config_path()
    _write_config(path, _VALID_TOML_TEMPLATE)
    cfg = load(path=path)
    assert isinstance(cfg, Config)
    assert cfg.schema_version == SCHEMA_VERSION
    assert cfg.ado.org == "msazure"
    assert cfg.ado.project == "One"
    assert cfg.ado.user_email == "mihirheda@microsoft.com"
    assert cfg.claude.enabled is True
    assert cfg.copilot.enabled is True
    assert cfg.journal.timezone == "America/Los_Angeles"
    assert cfg.schedule.daily_time == "17:30"
    assert cfg.catchup.window_days == 7


def test_unknown_schema_version_raises_ConfigInvalid(tmp_state_dir: Path):
    path = default_config_path()
    _write_config(
        path,
        'schema_version = 999\n\n[ado]\norg="x"\nproject="y"\nuser_email="z"\n'
        '[claude]\nenabled=false\n[copilot]\nenabled=false\n'
        '[journal]\noutput_dir="C:/x"\n',
    )
    with pytest.raises(ConfigInvalid, match="schema_version"):
        load(path=path)


def test_invalid_toml_raises_ConfigInvalid(tmp_state_dir: Path):
    path = default_config_path()
    _write_config(path, "this is = not = valid TOML at all [[[\n")
    with pytest.raises(ConfigInvalid):
        load(path=path)


# ---- D-04: env-var expansion in journal.output_dir --------------------------


def test_output_dir_env_var_expansion(tmp_state_dir: Path, monkeypatch):
    monkeypatch.setattr("tzlocal.get_localzone", lambda: ZoneInfo("UTC"))
    od = tmp_state_dir / "od"
    od.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("OneDriveCommercial", str(od))

    path = default_config_path()
    body = _VALID_TOML_TEMPLATE.replace(
        'output_dir = "C:/Users/test/OneDrive/work-journal"',
        'output_dir = "${OneDriveCommercial}/work-journal"',
    )
    _write_config(path, body)
    cfg = load(path=path)
    assert cfg.journal_output_dir_resolved == Path(f"{od}/work-journal")


def test_output_dir_missing_env_var_raises_MissingEnvVar(tmp_state_dir: Path, monkeypatch):
    monkeypatch.setattr("tzlocal.get_localzone", lambda: ZoneInfo("UTC"))
    monkeypatch.delenv("OneDriveCommercial", raising=False)

    path = default_config_path()
    body = _VALID_TOML_TEMPLATE.replace(
        'output_dir = "C:/Users/test/OneDrive/work-journal"',
        'output_dir = "${OneDriveCommercial}/work-journal"',
    )
    _write_config(path, body)
    with pytest.raises(MissingEnvVar) as exc:
        load(path=path)
    assert exc.value.var_name == "OneDriveCommercial"


def test_output_dir_absolute_path_passes_through(tmp_state_dir: Path, monkeypatch):
    monkeypatch.setattr("tzlocal.get_localzone", lambda: ZoneInfo("UTC"))
    path = default_config_path()
    _write_config(path, _VALID_TOML_TEMPLATE)  # raw absolute path
    cfg = load(path=path)
    assert cfg.journal_output_dir_resolved == Path("C:/Users/test/OneDrive/work-journal")


# ---- D-05: claude/copilot enabled gates sessions_path ----------------------


def test_claude_enabled_true_requires_sessions_path(tmp_state_dir: Path, monkeypatch):
    monkeypatch.setattr("tzlocal.get_localzone", lambda: ZoneInfo("UTC"))
    path = default_config_path()
    body = _VALID_TOML_TEMPLATE.replace(
        '[claude]\nenabled = true\nsessions_path = "C:/Users/test/.claude/projects"',
        "[claude]\nenabled = true",
    )
    _write_config(path, body)
    with pytest.raises(ConfigInvalid):
        load(path=path)


def test_claude_enabled_false_omits_sessions_path(tmp_state_dir: Path, monkeypatch):
    monkeypatch.setattr("tzlocal.get_localzone", lambda: ZoneInfo("UTC"))
    path = default_config_path()
    body = _VALID_TOML_TEMPLATE.replace(
        '[claude]\nenabled = true\nsessions_path = "C:/Users/test/.claude/projects"',
        "[claude]\nenabled = false",
    )
    _write_config(path, body)
    cfg = load(path=path)
    assert cfg.claude.enabled is False
    assert cfg.claude.sessions_path is None


def test_copilot_enabled_true_requires_sessions_path(tmp_state_dir: Path, monkeypatch):
    monkeypatch.setattr("tzlocal.get_localzone", lambda: ZoneInfo("UTC"))
    path = default_config_path()
    body = _VALID_TOML_TEMPLATE.replace(
        '[copilot]\nenabled = true\nsessions_path = "C:/Users/test/.copilot/session-state"',
        "[copilot]\nenabled = true",
    )
    _write_config(path, body)
    with pytest.raises(ConfigInvalid):
        load(path=path)


def test_copilot_enabled_false_omits_sessions_path(tmp_state_dir: Path, monkeypatch):
    monkeypatch.setattr("tzlocal.get_localzone", lambda: ZoneInfo("UTC"))
    path = default_config_path()
    body = _VALID_TOML_TEMPLATE.replace(
        '[copilot]\nenabled = true\nsessions_path = "C:/Users/test/.copilot/session-state"',
        "[copilot]\nenabled = false",
    )
    _write_config(path, body)
    cfg = load(path=path)
    assert cfg.copilot.enabled is False
    assert cfg.copilot.sessions_path is None


# ---- ado required-fields ---------------------------------------------------


def test_ado_org_required(tmp_state_dir: Path, monkeypatch):
    monkeypatch.setattr("tzlocal.get_localzone", lambda: ZoneInfo("UTC"))
    path = default_config_path()
    body = _VALID_TOML_TEMPLATE.replace(
        '[ado]\norg = "msazure"\nproject = "One"\nuser_email = "mihirheda@microsoft.com"',
        '[ado]\nproject = "One"\nuser_email = "mihirheda@microsoft.com"',
    )
    _write_config(path, body)
    with pytest.raises(ConfigInvalid):
        load(path=path)


# ---- timezone resolution ---------------------------------------------------


def test_journal_timezone_loads_as_ZoneInfo(tmp_state_dir: Path, monkeypatch):
    """When journal.timezone is set, loader produces a ZoneInfo of that name."""
    monkeypatch.setattr("tzlocal.get_localzone", lambda: ZoneInfo("UTC"))
    path = default_config_path()
    _write_config(path, _VALID_TOML_TEMPLATE)  # timezone = "America/Los_Angeles"
    cfg = load(path=path)
    assert isinstance(cfg.local_tz, ZoneInfo)
    assert str(cfg.local_tz) == "America/Los_Angeles"


def test_journal_timezone_defaults_via_tzlocal_when_absent(tmp_state_dir: Path, monkeypatch):
    """No journal.timezone → loader calls tzlocal.get_localzone() lazily."""
    monkeypatch.setattr("tzlocal.get_localzone", lambda: ZoneInfo("Europe/Berlin"))
    path = default_config_path()
    body = _VALID_TOML_TEMPLATE.replace('timezone = "America/Los_Angeles"\n', "")
    _write_config(path, body)
    cfg = load(path=path)
    assert isinstance(cfg.local_tz, ZoneInfo)
    assert str(cfg.local_tz) == "Europe/Berlin"


# ---- Config.load() classmethod facade --------------------------------------


def test_Config_load_classmethod_delegates(tmp_state_dir: Path, monkeypatch):
    """Config.load(path=...) is the idiomatic call site (per CONTEXT §Integration Points)."""
    monkeypatch.setattr("tzlocal.get_localzone", lambda: ZoneInfo("UTC"))
    path = default_config_path()
    _write_config(path, _VALID_TOML_TEMPLATE)
    cfg = Config.load(path=path)
    assert isinstance(cfg, Config)
    assert cfg.schema_version == SCHEMA_VERSION


# ---- frozen-model invariant ------------------------------------------------


def test_config_is_frozen(tmp_state_dir: Path, monkeypatch):
    monkeypatch.setattr("tzlocal.get_localzone", lambda: ZoneInfo("UTC"))
    path = default_config_path()
    _write_config(path, _VALID_TOML_TEMPLATE)
    cfg = load(path=path)
    with pytest.raises(Exception):  # pydantic ValidationError on frozen mutation
        cfg.ado = ConfigAdo(org="other", project="x", user_email="y")


# ---- Phase 9 / MIG-02..05: Config.load splice integration ------------------


def test_load_invokes_migration_before_missing_raise(
    tmp_state_dir: Path, monkeypatch
):
    """MIG-02: Config.load() calls migrate_v1_if_needed(target) BEFORE the
    ConfigMissing raise so a teammate with v1 signals gets implicit migration.

    WR-01: the splice only fires on the canonical default path (path=None),
    so this test calls `load()` with no argument and relies on
    `tmp_state_dir`'s monkeypatch of `platformdirs.user_config_dir`.
    """
    # Reset the in-process idempotency flag so a prior test cannot mask this one.
    monkeypatch.setattr(
        "work_journal.migrate.detect._MIGRATION_ATTEMPTED", False, raising=False
    )

    calls: list[Path] = []

    def fake_migrate(p: Path) -> None:
        calls.append(p)

    # Patch the symbol the load() splice imports lazily — the binding lives
    # in the `work_journal.migrate` package namespace post-import.
    monkeypatch.setattr(
        "work_journal.migrate.migrate_v1_if_needed", fake_migrate, raising=True
    )

    path = default_config_path()
    assert not path.exists()
    with pytest.raises(ConfigMissing):
        load()  # WR-01: no explicit path -> splice runs against default_config_path()
    assert calls == [path], (
        f"migrate_v1_if_needed must be called exactly once with the target path; got {calls}"
    )


def test_load_skips_real_migration_when_config_exists(tmp_state_dir: Path, monkeypatch):
    """MIG-02: with a valid v2 config.toml on disk, the real
    migrate_v1_if_needed short-circuits via the target.exists() gate and emits
    exactly one `migrate.already_v2` log record — proving the splice ran the
    real function (not just the in-process flag short-circuit).

    WR-01: the splice only fires on the canonical default path (path=None),
    so this test calls `load()` with no argument.
    """
    import structlog.testing

    # Reset the flag so the orchestrator actually executes its body.
    monkeypatch.setattr(
        "work_journal.migrate.detect._MIGRATION_ATTEMPTED", False, raising=False
    )
    monkeypatch.setattr("tzlocal.get_localzone", lambda: ZoneInfo("UTC"))

    path = default_config_path()
    _write_config(path, _VALID_TOML_TEMPLATE)

    with structlog.testing.capture_logs() as logs:
        cfg = load()  # WR-01: no explicit path -> splice runs against default_config_path()

    assert cfg.schema_version == SCHEMA_VERSION
    already = [r for r in logs if r.get("event") == "migrate.already_v2"]
    assert len(already) == 1, (
        f"Expected exactly one migrate.already_v2 log record; got {logs}"
    )
    assert already[0].get("config_path") == str(path)


def test_load_with_explicit_path_skips_migration_splice(tmp_state_dir: Path, monkeypatch):
    """WR-01: explicit `path` argument (e.g. _write_config_atomic's
    Config.load(path=tmp) validation gate) MUST NOT trigger the v1->v2
    migration splice — otherwise the wizard's .tmp.<pid> file would
    consume the per-process MIG-05 event slot with a misleading
    `migrate.already_v2` against a path that is not the canonical config.
    """
    import structlog.testing

    # Reset the flag so any prior test cannot mask migration activity.
    monkeypatch.setattr(
        "work_journal.migrate.detect._MIGRATION_ATTEMPTED", False, raising=False
    )
    monkeypatch.setattr("tzlocal.get_localzone", lambda: ZoneInfo("UTC"))

    # Patch the splice symbol — if explicit path bypasses it, this fake
    # must not be called.
    calls: list[Path] = []

    def fake_migrate(p: Path) -> None:
        calls.append(p)

    monkeypatch.setattr(
        "work_journal.migrate.migrate_v1_if_needed", fake_migrate, raising=True
    )

    path = default_config_path()
    _write_config(path, _VALID_TOML_TEMPLATE)

    with structlog.testing.capture_logs() as logs:
        cfg = load(path=path)

    assert cfg.schema_version == SCHEMA_VERSION
    assert calls == [], (
        f"migrate_v1_if_needed must NOT be called when load() receives an "
        f"explicit path argument; got {calls}"
    )
    # And no migrate.* log records should fire from the splice path.
    migrate_logs = [r for r in logs if str(r.get("event", "")).startswith("migrate.")]
    assert migrate_logs == [], (
        f"No migrate.* log records expected when load(path=...) is called; got {migrate_logs}"
    )
