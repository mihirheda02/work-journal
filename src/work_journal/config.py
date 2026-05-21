"""Load %LOCALAPPDATA%/work-journal/config.toml. Pydantic v2 schema; ${ENV} expansion.

Per D-03 (revised 2026-05-19): config under user_config_dir, which on Windows
resolves to %LOCALAPPDATA% (not Roaming). Original D-03 text said `%APPDATA%`
but `platformdirs.user_config_dir(appauthor=False)` defaults to roaming=False,
so the shipped path is Local. Single-laptop tool; Local matches state/logs/
token-cache which all live under %LOCALAPPDATA% too. Per D-04: env-var
expansion of ${VAR} in journal.output_dir. Per D-05: per-source enabled-bool
contract for claude/copilot. Per D-06: schema_version=1 required.
Per D-01/D-11: no env-var fallback shim, no .env loader — config.toml is
the single source of truth.
"""
from __future__ import annotations

import os
import re
import tomllib
from pathlib import Path
from typing import Mapping
from zoneinfo import ZoneInfo

import platformdirs
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from work_journal.exceptions import ConfigInvalid, ConfigMissing, MissingEnvVar

CONFIG_FILENAME = "config.toml"
SCHEMA_VERSION: int = 1

# D-04: ${VAR} env-template syntax. Bash-style names only (letter or underscore
# leader, then alnum/underscore). Anything else is left literal so a stray "$" or
# legitimately-bracketed text in a path doesn't accidentally trigger expansion.
_ENV_VAR_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


def default_config_path() -> Path:
    """Return %LOCALAPPDATA%/work-journal/config.toml (D-03, revised 2026-05-19).

    `appauthor=False` suppresses platformdirs' Windows default of doubling
    the directory (`<appname>/<appname>`). `roaming` is left at its default
    (False) so the path resolves to %LOCALAPPDATA%, matching state/logs/
    token-cache. See module docstring for the D-03 revision rationale.
    """
    # NOTE: Resolve via the module attribute (not `from platformdirs import user_config_dir`)
    # so test fixtures that monkeypatch `platformdirs.user_config_dir` take effect.
    return Path(platformdirs.user_config_dir("work-journal", appauthor=False)) / CONFIG_FILENAME


class ConfigAdo(BaseModel):
    model_config = ConfigDict(frozen=True)
    org: str = Field(min_length=1)
    project: str = Field(min_length=1)
    user_email: str = Field(min_length=1)


class ConfigClaude(BaseModel):
    model_config = ConfigDict(frozen=True)
    enabled: bool
    sessions_path: Path | None = None

    @model_validator(mode="after")
    def _enabled_requires_sessions_path(self) -> "ConfigClaude":
        # D-05: enabled=true requires sessions_path; enabled=false leaves it free.
        # Uses model_validator (not field_validator) so the rule fires even when
        # sessions_path is omitted entirely from the TOML (field_validator on a
        # field with a default value only runs when the field is present in input).
        if self.enabled and self.sessions_path is None:
            raise ValueError("sessions_path required when enabled=true")
        return self


class ConfigCopilot(BaseModel):
    """Same contract as Claude — enabled + sessions_path with D-05 validator.

    Declared as its own class (not a subclass) so pydantic v2 attaches the
    validator to *this* model's field. Subclass-inheritance of validators
    can be surprising; an explicit duplicate keeps the validation path obvious.
    """

    model_config = ConfigDict(frozen=True)
    enabled: bool
    sessions_path: Path | None = None

    @model_validator(mode="after")
    def _enabled_requires_sessions_path(self) -> "ConfigCopilot":
        # D-05 — see ConfigClaude.
        if self.enabled and self.sessions_path is None:
            raise ValueError("sessions_path required when enabled=true")
        return self


class ConfigJournal(BaseModel):
    model_config = ConfigDict(frozen=True)
    # raw string from TOML; loader expands ${VAR} and writes the resolved
    # absolute path onto the top-level Config.journal_output_dir_resolved.
    output_dir: str = Field(min_length=1)
    timezone: str | None = None  # IANA name; loader defaults via tzlocal if absent


class ConfigSchedule(BaseModel):
    model_config = ConfigDict(frozen=True)
    daily_time: str = "17:30"


class ConfigCatchup(BaseModel):
    model_config = ConfigDict(frozen=True)
    window_days: int = 7


class Config(BaseModel):
    """Top-level frozen config — single source of truth for runtime.

    Two post-load fields (`journal_output_dir_resolved`, `local_tz`) are populated
    by `load()` after env-var expansion and timezone resolution; they are NOT in
    the on-disk TOML.
    """

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    schema_version: int
    ado: ConfigAdo
    claude: ConfigClaude
    copilot: ConfigCopilot
    journal: ConfigJournal
    schedule: ConfigSchedule = Field(default_factory=ConfigSchedule)
    catchup: ConfigCatchup = Field(default_factory=ConfigCatchup)

    # Resolved (post-expand) fields — populated by loader, not in TOML:
    journal_output_dir_resolved: Path
    local_tz: ZoneInfo

    @field_validator("schema_version")
    @classmethod
    def _known_version(cls, v: int) -> int:
        # D-06: hard-fail with remediation hint.
        if v != SCHEMA_VERSION:
            raise ValueError(
                f"unknown schema_version={v} (expected {SCHEMA_VERSION}); "
                f"upgrade work-journal or run a migrate command"
            )
        return v

    @classmethod
    def load(cls, path: Path | None = None) -> "Config":
        """Classmethod facade over module-level `load()` — keep call-site `Config.load()` idiomatic."""
        return load(path)


def _expand_env_vars(value: str, env: Mapping[str, str]) -> str:
    """Expand ${VAR} tokens; raise MissingEnvVar(var_name) for unresolved (D-04 + D-12).

    Accepts a Mapping (not just dict) so callers can pass `os.environ` directly,
    which on Windows performs case-insensitive lookups (critical for
    env vars like %OneDriveCommercial% that Windows normalizes to uppercase).
    """

    def _sub(m: re.Match[str]) -> str:
        name = m.group(1)
        v = env.get(name)
        if v is None:
            raise MissingEnvVar(name)
        return v

    return _ENV_VAR_RE.sub(_sub, value)


def load(path: Path | None = None) -> Config:
    """Load config.toml from `default_config_path()` (or override).

    Failure modes:
    - file absent → `ConfigMissing` with remediation pointing at `work-journal init`
    - TOML parse failure → `ConfigInvalid`
    - pydantic schema validation failure → `ConfigInvalid` (wraps the original error)
    - schema_version != 1 → `ConfigInvalid` with literal "schema_version" in message
    - ${VAR} in journal.output_dir unresolved → `MissingEnvVar` (raised with var_name)
    """
    target = path if path is not None else default_config_path()
    # MIG-02 / MIG-04 / MIG-05: pre-check for v1 install signals before
    # raising ConfigMissing. Lazy import so a broken migrate package never
    # breaks Config import for unrelated callers (mirrors the lazy tzlocal
    # import below). Module-level _MIGRATION_ATTEMPTED flag in
    # `work_journal.migrate.detect` guarantees exactly one log line per
    # CLI process even if Config.load() is called repeatedly.
    #
    # WR-01: Only run the v1->v2 splice when called against the canonical
    # config path (path is None / explicit default). Explicit non-default
    # paths come from `_write_config_atomic`'s `Config.load(path=tmp)`
    # validation gate and from unit tests — both must not consume the
    # per-process MIG-05 event slot by emitting `migrate.already_v2`
    # against a `.tmp.<pid>` path.
    if path is None:
        from work_journal.migrate import migrate_v1_if_needed
        migrate_v1_if_needed(target)
    if not target.exists():
        raise ConfigMissing(
            f"config.toml not found at {target}. "
            f"Run `work-journal init` to create one."
        )
    try:
        raw = tomllib.loads(target.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise ConfigInvalid(
            f"config.toml at {target} is not valid TOML: {e}"
        ) from e

    # D-04: expand ${VAR} in journal.output_dir BEFORE pydantic validation so
    # MissingEnvVar surfaces with the variable name (not a path-derived error
    # later). Loader-level — single resolution site per D-12.
    # Use os.environ directly (not dict(os.environ)) so Windows' native
    # case-insensitive env-var lookup is preserved — `os.environ["OneDriveCommercial"]`
    # resolves the same as `os.environ["ONEDRIVECOMMERCIAL"]`. Snapshotting
    # into a plain dict loses that property and silently breaks the
    # `${OneDriveCommercial}` template on real laptops.
    env: Mapping[str, str] = os.environ
    journal_section = raw.get("journal", {})
    output_dir_raw = journal_section.get("output_dir", "")
    if isinstance(output_dir_raw, str) and "${" in output_dir_raw:
        output_dir_resolved = _expand_env_vars(output_dir_raw, env)
    else:
        output_dir_resolved = output_dir_raw

    # Expand ~ to user home directory (supports ~/work-journal default).
    if isinstance(output_dir_resolved, str):
        output_dir_resolved = str(Path(output_dir_resolved).expanduser())

    # Resolve timezone (lazy `import tzlocal` per D-12 / CONTEXT §code_context
    # "Lazy imports for monkeypatchability" — tests monkeypatch
    # tzlocal.get_localzone, which only works if the import happens at call time).
    tz_name = journal_section.get("timezone")
    if not tz_name:
        import tzlocal

        local_tz = tzlocal.get_localzone()
    else:
        local_tz = ZoneInfo(tz_name)

    try:
        return Config.model_validate(
            {
                **raw,
                "journal_output_dir_resolved": Path(output_dir_resolved) if output_dir_resolved else Path(""),
                "local_tz": local_tz,
            }
        )
    except ValidationError as e:
        raise ConfigInvalid(
            f"config.toml at {target} failed schema validation: {e}"
        ) from e
