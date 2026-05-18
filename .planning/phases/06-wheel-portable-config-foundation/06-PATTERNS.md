# Phase 6: Wheel & Portable Config Foundation - Pattern Map

**Mapped:** 2026-05-18
**Files analyzed:** 14 (7 modify, 7 create — incl. tests + package markers)
**Analogs found:** 14 / 14 (all in-codebase; no `importlib.resources` analog yet — pattern is stdlib-canonical)

## File Classification

| New/Modified File | Role | Data Flow | Closest Analog | Match Quality |
|-------------------|------|-----------|----------------|---------------|
| `pyproject.toml` (modify) | config | build metadata | (self — current shape) | n/a |
| `src/work_journal/config.py` (rewrite) | loader + model | file-I/O (TOML read) + validation | `src/work_journal/state/store.py` + `src/work_journal/state/models.py` | exact (loader pattern from `store.py`, model shape from `models.py`) |
| `src/work_journal/exceptions.py` (extend) | exception | n/a | self (existing `WorkJournalError`, `StateSchemaMismatch`, `OneDriveOffline`) | exact |
| `src/work_journal/summarize/prompt.py` (modify) | resource loader | file-I/O | self lines 16, 19-20 (`Path(__file__).parent / "prompts"`) | self (migrating) |
| `src/work_journal/cli/bootstrap.py` (audit) | CLI subcommand | request-response | self (call-site swap `Config.from_env` → `Config.load`) | exact |
| `src/work_journal/cli/doctor.py` (extend) | CLI subcommand | request-response + reporting | self lines 87-144 (check-list scaffolding) | exact |
| `src/work_journal/cli/run.py` (audit) | CLI subcommand | request-response | self lines 38-42 | exact |
| `src/work_journal/cli/dry_run.py` (audit) | CLI subcommand | request-response | self lines 47-52 | exact |
| `src/work_journal/cli/show.py` (audit) | CLI subcommand | request-response | self lines 31-36 | exact |
| `src/work_journal/cli/fetch.py` (audit) | CLI subcommand | request-response | self lines 102-107 | exact |
| `src/work_journal/cli/heartbeat.py` (audit) | CLI subcommand | request-response | self (no Config call today; verify) | exact |
| `src/work_journal/__main__.py` (verify) | entrypoint | n/a | self (no edit anticipated) | exact |
| `src/work_journal/resources/__init__.py` (create) | package marker | n/a | `src/work_journal/state/__init__.py` shape | role-match |
| `src/work_journal/resources/scripts/__init__.py` (create) | package marker | n/a | same as above | role-match |
| `src/work_journal/resources/scripts/run-daily.ps1.template` (relocate) | template | n/a | `scripts/run-daily.ps1.template` (move, no content change) | exact |
| `src/work_journal/resources/scripts/run-heartbeat.ps1.template` (relocate) | template | n/a | `scripts/run-heartbeat.ps1.template` (move) | exact |
| `tests/test_config.py` (rewrite) | test | n/a | `tests/test_state.py` (full fixture+model+loader test set) | exact |
| `tests/test_resources.py` (create, optional) | test | n/a | `tests/test_state.py` lines 175-216 (path-resolution tests) | role-match |

## Pattern Assignments

### `src/work_journal/config.py` (loader + pydantic model — full rewrite)

**Analogs:** `src/work_journal/state/store.py` (loader+path resolution); `src/work_journal/state/models.py` (pydantic v2 shape)

#### Imports / module docstring pattern (mirror `state/store.py:1-11`)

```python
"""Load %APPDATA%/work-journal/config.toml. Pydantic v2 schema; ${ENV} expansion.

Per D-03: config under user_config_dir (Roaming AppData). Per D-04: env-var
expansion of ${VAR} in journal.output_dir. Per D-06: schema_version=1 required.
"""
from __future__ import annotations

import os
import re
import tomllib
from pathlib import Path
from zoneinfo import ZoneInfo

import platformdirs
from pydantic import BaseModel, ConfigDict, Field, field_validator

from work_journal.exceptions import ConfigInvalid, ConfigMissing, MissingEnvVar
```

#### Path resolution (mirror `state/store.py:16-26` exactly — D-03 mandate)

```python
CONFIG_FILENAME = "config.toml"


def default_config_path() -> Path:
    """Return %APPDATA%/work-journal/config.toml (Roaming — D-03).

    `appauthor=False` suppresses platformdirs' Windows default of doubling
    the directory (`<appname>/<appname>`).
    """
    # NOTE: Resolve via the module attribute (not `from platformdirs import user_config_dir`)
    # so test fixtures that monkeypatch `platformdirs.user_config_dir` take effect.
    return Path(platformdirs.user_config_dir("work-journal", appauthor=False)) / CONFIG_FILENAME
```

Identical contract to `state/store.py:default_state_path` — the only differences are:
1. `user_config_dir` instead of `user_data_dir`
2. `CONFIG_FILENAME = "config.toml"` instead of `"state.json"`

The monkeypatch-friendly attribute-lookup style (`platformdirs.user_config_dir(...)` not `from platformdirs import user_config_dir`) is load-bearing — see `state/store.py:24-25` comment and `tests/conftest.py:22-23` fixture.

#### Pydantic v2 nested model shape (mirror `state/models.py:28-46` + `48-66`)

`state/models.py:28-31` shows the canonical BaseModel layout used in the project. New config models follow the same shape, with `model_config = ConfigDict(frozen=True)` per D-02 (CONTEXT §code_context: "Frozen dataclass-like immutables — current `Config` is `@dataclass(frozen=True)`. Pydantic equivalent: `model_config = ConfigDict(frozen=True)`").

Reference shape from `state/models.py:38-45`:

```python
@field_validator("last_item_timestamp_utc")
@classmethod
def _must_be_aware_utc(cls, v: datetime | None) -> datetime | None:
    if v is None:
        return v
    if v.tzinfo is None:
        raise ValueError("last_item_timestamp_utc must be timezone-aware UTC")
    return v.astimezone(timezone.utc)
```

Apply to new submodels. Recommended layout (per CONTEXT §Claude's Discretion — "nested produces better error paths"):

```python
SCHEMA_VERSION: int = 1


class ConfigAdo(BaseModel):
    model_config = ConfigDict(frozen=True)
    org: str = Field(min_length=1)
    project: str = Field(min_length=1)
    user_email: str = Field(min_length=1)


class ConfigClaude(BaseModel):
    model_config = ConfigDict(frozen=True)
    enabled: bool
    sessions_path: Path | None = None

    @field_validator("sessions_path")
    @classmethod
    def _required_when_enabled(cls, v, info):
        # D-05: enabled=true requires sessions_path; enabled=false leaves it free
        if info.data.get("enabled") and v is None:
            raise ValueError("sessions_path required when enabled=true")
        return v


class ConfigCopilot(ConfigClaude):
    """Same contract as Claude — enabled + sessions_path with D-05 validator."""


class ConfigJournal(BaseModel):
    model_config = ConfigDict(frozen=True)
    output_dir: str   # raw string; expanded by loader (D-04). Could also store Path post-expand.
    timezone: str | None = None  # IANA; loader defaults via tzlocal if absent


class ConfigSchedule(BaseModel):
    model_config = ConfigDict(frozen=True)
    daily_time: str = "17:30"


class ConfigCatchup(BaseModel):
    model_config = ConfigDict(frozen=True)
    window_days: int = 7


class Config(BaseModel):
    model_config = ConfigDict(frozen=True)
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
        if v != SCHEMA_VERSION:
            raise ValueError(
                f"unknown schema_version={v} (expected {SCHEMA_VERSION}); "
                f"upgrade work-journal or run a migrate command"
            )
        return v
```

(`ZoneInfo` arbitrary-type usage may need `model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)` on `Config`.)

#### Loader pattern (mirror `state/store.py:53-75`)

```python
_ENV_VAR_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


def _expand_env_vars(value: str, env: dict[str, str]) -> str:
    """Expand ${VAR} tokens; raise MissingEnvVar(var_name) for unresolved (D-04, D-12)."""
    def _sub(m: re.Match[str]) -> str:
        name = m.group(1)
        v = env.get(name)
        if v is None:
            raise MissingEnvVar(name)
        return v
    return _ENV_VAR_RE.sub(_sub, value)


def load(path: Path | None = None) -> Config:
    """Load config.toml from default_config_path() (or override). Raises ConfigMissing/ConfigInvalid."""
    target = path if path is not None else default_config_path()
    if not target.exists():
        raise ConfigMissing(
            f"config.toml not found at {target}. "
            f"Run `work-journal init` to create one."
        )
    try:
        raw = tomllib.loads(target.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise ConfigInvalid(f"config.toml at {target} is not valid TOML: {e}") from e

    # D-04: expand ${VAR} in journal.output_dir BEFORE schema validation;
    # MissingEnvVar surfaces with the variable name, not a path-derived error later.
    env = dict(os.environ)
    journal = raw.get("journal", {})
    output_dir_raw = journal.get("output_dir", "")
    if "${" in output_dir_raw:
        output_dir_resolved = _expand_env_vars(output_dir_raw, env)
    else:
        output_dir_resolved = output_dir_raw

    # Resolve timezone (lazy import per CONTEXT §code_context "Lazy imports for monkeypatchability")
    tz_name = journal.get("timezone")
    if not tz_name:
        import tzlocal
        local_tz = tzlocal.get_localzone()
    else:
        local_tz = ZoneInfo(tz_name)

    try:
        return Config.model_validate({
            **raw,
            "journal_output_dir_resolved": Path(output_dir_resolved),
            "local_tz": local_tz,
        })
    except Exception as e:  # pydantic ValidationError
        raise ConfigInvalid(f"config.toml at {target} failed schema validation: {e}") from e
```

Pattern is structurally identical to `state/store.py:load` (lines 53-75): exists check → read+parse → validate → wrap structured errors.

---

### `src/work_journal/exceptions.py` (extend — add 3 classes)

**Analog:** self — `WorkJournalError` (line 11), `StateSchemaMismatch` (lines 25-30), `OneDriveOffline` (lines 33-37)

#### Pattern (mirror `exceptions.py:25-30` exactly)

Each new class is a single-line subclass of `WorkJournalError` with a docstring naming the remediation (the failure-notify ladder reads the docstring/str()):

```python
class ConfigMissing(WorkJournalError):
    """config.toml not found at resolved path.

    Remediation: run `work-journal init` to create one (or hand-write per
    docs/CONFIG.md example).
    """


class ConfigInvalid(WorkJournalError):
    """config.toml exists but failed TOML parse or pydantic schema validation.

    Remediation: see the validation error message for the offending field;
    run `work-journal init --force` to regenerate or fix in place.
    """


class MissingEnvVar(WorkJournalError):
    """A ${VAR} reference in config.toml could not be resolved from os.environ.

    Remediation: ensure the named env var is set (e.g. %OneDriveCommercial%
    requires OneDrive client to be signed in).
    """

    def __init__(self, var_name: str) -> None:
        super().__init__(
            f"env var ${{{var_name}}} referenced in config.toml is not set"
        )
        self.var_name = var_name
```

Insert immediately after `OneDriveOffline` (line 37) so config-related exceptions cluster. All three inherit cleanly; the notify ladder already routes any `WorkJournalError` subclass per CONTEXT §code_context "Notify ladder".

---

### `src/work_journal/summarize/prompt.py` (lines 14-20 — replace `_PROMPT_PATH` + `_load_template`)

**Analog:** self — current shape:

```python
PROMPT_VERSION = "daily_v1"
_PROMPT_PATH = Path(__file__).parent / "prompts" / "daily_v1.txt"


def _load_template() -> str:
    return _PROMPT_PATH.read_text(encoding="utf-8")
```

#### Replacement (per D-08)

```python
import importlib.resources

PROMPT_VERSION = "daily_v1"


def _load_template() -> str:
    """Load prompt template via importlib.resources so a pipx-installed wheel works."""
    return (
        importlib.resources.files("work_journal.summarize.prompts")
        .joinpath("daily_v1.txt")
        .read_text(encoding="utf-8")
    )
```

Remove the `from pathlib import Path` import only if no other reference remains (line 8 currently imports it; check post-edit). `daily_v1.txt` itself stays at `src/work_journal/summarize/prompts/daily_v1.txt` — no file move. Hatchling already packages it because the parent `work_journal.summarize.prompts` package lives under `src/work_journal/` (per `pyproject.toml:36-37`); D-10 verification step is `python -m build` + `unzip -l dist/*.whl | grep daily_v1.txt`.

The `prompts/` directory may need an `__init__.py` for `importlib.resources.files()` to find it as a package (verify; modern `importlib.resources.files` accepts namespace packages but a marker file removes ambiguity).

---

### `src/work_journal/cli/*.py` (audit pass — D-11)

**Current call-site pattern** (identical across `bootstrap.py:28-29`, `doctor.py:91-92`, `run.py:38-42`, `dry_run.py:47-52`, `show.py:31-36`, `fetch.py:102-107`):

```python
env = load_dotenv_if_present()
try:
    cfg = Config.from_env(env=env)
except ConfigError as e:
    print(f"ERROR: config -- {e}", file=sys.stderr)
    return 1
```

#### Replacement pattern (per D-01, D-11 — drop `load_dotenv_if_present` entirely)

```python
from work_journal.config import Config, load
from work_journal.exceptions import ConfigInvalid, ConfigMissing, MissingEnvVar

try:
    cfg = load()
except (ConfigMissing, ConfigInvalid, MissingEnvVar) as e:
    print(f"ERROR: config -- {e}", file=sys.stderr)
    return 1
```

(Or: keep `Config.load()` as a classmethod on `Config` per CONTEXT §Integration Points "`Config.load()` (new method name; not `from_env`)" and have the call sites just do `cfg = Config.load()`.)

**Note on import path:** `cli/run.py:28`, `cli/dry_run.py:23`, `cli/show.py:21`, `cli/fetch.py:27`, `cli/bootstrap.py:16`, `cli/doctor.py:21` all import `load_dotenv_if_present` — remove from each.

**Audit grep targets** (D-11):
- `os.getcwd` (none expected in current code)
- `Path.cwd()` — confirmed only in `config.py:64` (`load_dotenv_if_present`), removed when that function is deleted
- `Path("./...")` / relative `Path("...")` — sweep all `cli/*.py` and `src/work_journal/**/*.py`
- `.env` references — sweep README, scripts, install.ps1 (read-only)

---

### `src/work_journal/cli/doctor.py` (extend — add effective-config block per D-13)

**Analog:** self lines 87-144 — `cmd_doctor` already has check-list scaffolding (`_check` helper at lines 31-36, results list at lines 97-104, printer block at lines 134-142).

#### Pattern for the new effective-config block

Insert before the existing check loop:

```python
def _format_effective_config(cfg: Config) -> str:
    """Render config as TOML-shaped text (D-13). No redaction needed — no secrets in config."""
    # Use tomli_w? NO — per CONTEXT §code_context "stdlib tomllib" + "do NOT add tomli or tomli_w".
    # Hand-render the small known shape:
    lines = [
        f"schema_version = {cfg.schema_version}",
        "",
        "[ado]",
        f'org = "{cfg.ado.org}"',
        f'project = "{cfg.ado.project}"',
        f'user_email = "{cfg.ado.user_email}"',
        "",
        "[claude]",
        f"enabled = {str(cfg.claude.enabled).lower()}",
    ]
    if cfg.claude.sessions_path is not None:
        lines.append(f'sessions_path = "{cfg.claude.sessions_path}"')
    # ... [copilot], [journal] (show both raw output_dir AND resolved), [schedule], [catchup]
    return "\n".join(lines)
```

Then add a check that uses the existing `_check` helper signature (`name: str, fn`):

```python
results.append(_check("effective_config", lambda: "\n" + _format_effective_config(cfg)))
```

And per-path validation checks already follow the pattern in `_check_onedrive` (line 51-53):

```python
def _check_journal_output_dir(cfg: Config) -> str:
    p = cfg.journal_output_dir_resolved
    if not p.exists():
        raise RuntimeError(f"journal.output_dir does not exist: {p}")
    if not os.access(p, os.W_OK):
        raise RuntimeError(f"journal.output_dir not writable: {p}")
    return f"writable: {p}"
```

ADO probe (D-13) — already exists in `bootstrap.py:55-67`; reuse `httpx.get` against `connectionData` with `cfg.ado.org`.

---

### `src/work_journal/resources/__init__.py` + `resources/scripts/__init__.py` (create)

**Analog:** `src/work_journal/state/__init__.py` shape (re-exports symbols). For pure-marker packages, a docstring-only file:

```python
"""Runtime resources packaged with work-journal (importlib.resources accessible)."""
```

Both files are one-liners. Required so `importlib.resources.files("work_journal.resources.scripts")` resolves unambiguously in installed wheels.

---

### `src/work_journal/resources/scripts/run-daily.ps1.template` + `run-heartbeat.ps1.template`

**Pure file move from `scripts/run-*.ps1.template` to `src/work_journal/resources/scripts/run-*.ps1.template`.** Content unchanged. Hatchling picks them up automatically because `[tool.hatch.build.targets.wheel] packages = ["src/work_journal"]` (pyproject.toml:36-37) already includes the whole tree.

**Phase 6 does NOT modify the old `scripts/install.ps1`** (CONTEXT §canonical_refs "Phase 6 does NOT change this script; Phase 8 supersedes it"). Decide whether to delete the old `scripts/run-daily.ps1.template` and `scripts/run-heartbeat.ps1.template` files now (clean cutover, install.ps1 v1 stops working) or leave them parallel until Phase 8 (planner's call — favor delete since CONTEXT D-01 mandates cutover-clean).

---

### `pyproject.toml` (modify — add resources, verify wheel)

Current shape (lines 32-37):

```toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/work_journal"]
```

Per D-10: no change needed for `.ps1.template` and `daily_v1.txt` because both live under `src/work_journal/` (a package source). Verify with:

```
python -m build
python -c "import zipfile; print('\n'.join(zipfile.ZipFile('dist/work_journal-0.1.0-py3-none-any.whl').namelist()))" | grep -E "(daily_v1.txt|\.ps1\.template)"
```

If hatch excludes non-`.py` by default in some configuration, add explicit include:

```toml
[tool.hatch.build.targets.wheel.force-include]
"src/work_journal/resources/scripts/run-daily.ps1.template" = "work_journal/resources/scripts/run-daily.ps1.template"
"src/work_journal/resources/scripts/run-heartbeat.ps1.template" = "work_journal/resources/scripts/run-heartbeat.ps1.template"
"src/work_journal/summarize/prompts/daily_v1.txt" = "work_journal/summarize/prompts/daily_v1.txt"
```

(Only add if the bare-bones wheel build excludes them — verify first per D-10.)

D-09: `__init__.py:3` already has `__version__ = "0.1.0"` and `cli/__init__.py:14` imports it; `--version` flag at `cli/__init__.py:37` consumes it. The Phase 6 plan should switch the source-of-truth to `importlib.metadata.version("work-journal")` so wheel installs stay in sync without manual `__init__.py` edits:

```python
# src/work_journal/__init__.py
from importlib.metadata import version as _v
__version__ = _v("work-journal")
```

---

### `tests/test_config.py` (rewrite — analog: `tests/test_state.py`)

**Analog:** `tests/test_state.py` is the gold-standard test set in this codebase. It covers fixture-redirected `platformdirs`, defaults, atomic writes, schema-version validation, mismatch errors, and migration paths — all of which map 1:1 onto config tests.

#### Test fixture pattern (mirror `tests/conftest.py:11-24` exactly — extend for `user_config_dir`)

Add `user_config_dir` to `tmp_state_dir` (or create a sibling fixture) — without this, config tests cannot run without writing to real `%APPDATA%`:

```python
# tests/conftest.py — extend tmp_state_dir
@pytest.fixture
def tmp_state_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    data_dir = tmp_path / "appdata"
    log_dir = tmp_path / "logs"
    config_dir = tmp_path / "config"   # NEW
    data_dir.mkdir(parents=True, exist_ok=True)
    log_dir.mkdir(parents=True, exist_ok=True)
    config_dir.mkdir(parents=True, exist_ok=True)   # NEW
    monkeypatch.setattr("platformdirs.user_data_dir", lambda *a, **kw: str(data_dir))
    monkeypatch.setattr("platformdirs.user_log_dir", lambda *a, **kw: str(log_dir))
    monkeypatch.setattr("platformdirs.user_config_dir", lambda *a, **kw: str(config_dir))   # NEW
    return tmp_path
```

#### Test cases (mirror `tests/test_state.py` shape)

| Existing test in `test_state.py` | New test in `test_config.py` |
|----------------------------------|------------------------------|
| `test_load_returns_default_when_missing` (line 137) | `test_load_raises_ConfigMissing_when_no_file` — opposite contract (config is hard-required per D-01) |
| `test_bad_schema_version_raises` (line 129) | `test_unknown_schema_version_raises_ConfigInvalid` |
| `test_schema_version_load` (line 122) | `test_schema_version_1_loads` |
| `test_utc_roundtrip` (line 148) | `test_journal_timezone_loads_as_ZoneInfo` |
| `test_state_path_under_localappdata_not_onedrive` (line 163) | `test_config_path_under_appdata_roaming` |
| (n/a) | `test_output_dir_env_var_expansion` — `${OneDriveCommercial}` → resolved (set env in test) |
| (n/a) | `test_output_dir_missing_env_var_raises_MissingEnvVar` — assert exception's `var_name` attr |
| (n/a) | `test_output_dir_absolute_path_passes_through` |
| (n/a) | `test_claude_enabled_true_requires_sessions_path` (ConfigInvalid) |
| (n/a) | `test_claude_enabled_false_omits_sessions_path` |
| (n/a) | `test_invalid_toml_raises_ConfigInvalid` |

#### Concrete fixture-pattern example (mirror `test_state.py:129-134`)

```python
def test_unknown_schema_version_raises_ConfigInvalid(tmp_state_dir: Path):
    path = default_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('schema_version = 999\n[ado]\norg="x"\nproject="y"\nuser_email="z"\n', encoding="utf-8")
    with pytest.raises(ConfigInvalid, match="schema_version"):
        load(path=path)
```

#### Lazy-import / monkeypatch example (mirror existing `test_config.py:14`)

The existing `test_config.py:11-19` already shows the `tzlocal.get_localzone` monkeypatch pattern — preserve it for the timezone-default test case in the new file.

---

### `tests/test_resources.py` (optional — create)

**Analog:** `tests/test_state.py:175-216` (path-resolution tests). Minimal coverage:

```python
def test_load_prompt_template_via_importlib_resources():
    from work_journal.summarize.prompt import _load_template
    text = _load_template()
    assert "prompt_version: daily_v1" in text


def test_load_ps_templates_via_importlib_resources():
    import importlib.resources
    for name in ("run-daily.ps1.template", "run-heartbeat.ps1.template"):
        text = (
            importlib.resources.files("work_journal.resources.scripts")
            .joinpath(name)
            .read_text(encoding="utf-8")
        )
        assert "{{REPO_ROOT}}" in text or "{{COPILOT_DIR}}" in text
```

---

## Shared Patterns

### platformdirs resolution (Roaming vs Local)

**Source:** `src/work_journal/state/store.py:16-26` (Local — data) and `src/work_journal/obs/logging.py:40-50` (Local — logs)
**New site (Roaming — config):** `src/work_journal/config.py:default_config_path`

```python
return Path(platformdirs.user_config_dir("work-journal", appauthor=False)) / CONFIG_FILENAME
```

**Three load-bearing invariants every site shares:**
1. `appauthor=False` (suppresses Windows `<appname>/<appname>` doubling)
2. Resolve via module attribute (`platformdirs.user_config_dir`), not `from platformdirs import user_config_dir` — the monkeypatch on `platformdirs.user_config_dir` in `tests/conftest.py` only catches attribute lookups
3. Wrapped in a function (`default_config_path()`, `default_state_path()`, `log_dir()`) — never module-level constant — so monkeypatched paths take effect at call time

### Pydantic v2 model shape

**Source:** `src/work_journal/state/models.py:28-46` (BaseModel + field_validator); CONTEXT §code_context Established Patterns ("`model_config = ConfigDict(frozen=True)`")
**Apply to:** All new `Config*` BaseModel classes

Pattern: `class Foo(BaseModel): model_config = ConfigDict(frozen=True); <fields>; <@field_validator methods>`

### Exception hierarchy

**Source:** `src/work_journal/exceptions.py:11` (base) + lines 25-37 (one-class-per-failure-mode shape)
**Apply to:** `ConfigMissing`, `ConfigInvalid`, `MissingEnvVar` — single-line subclass + docstring naming remediation

Each new exception inherits cleanly from `WorkJournalError`, which means the notify ladder (CONTEXT §code_context "Notify ladder — `notify/` package already routes `WorkJournalError` subclasses") fires automatically with no plumbing changes.

### Atomic temp+replace write (carryover; not used in Phase 6 but contract preserved for Phase 7 wizard)

**Source:** `src/work_journal/state/store.py:78-88`, `src/work_journal/journal/writer.py:119-126`
**Apply to:** Phase 7 wizard's config writer (not Phase 6). Pattern: write to `target.with_name(f"{name}.tmp.{os.getpid()}")` → `f.flush()` → `os.fsync(f.fileno())` → `os.replace(tmp, target)`.

### Lazy imports for monkeypatchability

**Source:** current `config.py:38-40` ("Lazy import so unit tests can monkeypatch `tzlocal.get_localzone`")
**Apply to:** New config loader's `tzlocal` import — keep inline inside `load()` so `monkeypatch.setattr("tzlocal.get_localzone", ...)` (already used in `test_config.py:14`) keeps working.

### CLI subcommand composition root

**Source:** every existing `cli/<sub>.py` uses the same opening 4-5 lines
**Apply to:** All audit-pass subcommands. Uniform replacement: drop `env = load_dotenv_if_present()` line, change `Config.from_env(env=env)` to `Config.load()` (or `load()`), broaden exception class tuple to `(ConfigMissing, ConfigInvalid, MissingEnvVar)`.

---

## No Analog Found

| File | Role | Data Flow | Reason |
|------|------|-----------|--------|
| (none) | — | — | Every file in this phase has a strong in-codebase analog. `importlib.resources` is stdlib-canonical and not in the codebase yet, but the API is small enough (`importlib.resources.files(pkg).joinpath(name).read_text(encoding="utf-8")`) that no analog is needed. |

## Metadata

**Analog search scope:** `src/work_journal/` (full tree), `tests/` (full tree), `scripts/`, `pyproject.toml`
**Files scanned:** ~30 (full state package, full cli package, full obs package, journal/writer, journal/onedrive, summarize/prompt, exceptions, config, __init__, __main__, tests/{conftest,test_state,test_config}, scripts/run-*.ps1.template, pyproject.toml)
**Pattern extraction date:** 2026-05-18
