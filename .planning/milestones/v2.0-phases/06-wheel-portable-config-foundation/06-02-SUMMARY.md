---
phase: 06-wheel-portable-config-foundation
plan: 02
subsystem: config
tags: [config, pydantic, toml, platformdirs, foundation, wave-2]
requires:
  - ConfigMissing / ConfigInvalid / MissingEnvVar from work_journal.exceptions (Plan 06-01)
  - platformdirs.user_config_dir (existing runtime dep)
  - pydantic v2 BaseModel + model_validator (existing runtime dep)
  - tzlocal.get_localzone (existing runtime dep, lazy-imported)
  - stdlib tomllib (Python 3.11+)
provides:
  - Config (pydantic v2 BaseModel, frozen)
  - default_config_path() returning %APPDATA%/work-journal/config.toml
  - load(path) / Config.load(path) loader with TOML parse + ${VAR} expansion + tz resolution
  - Nested submodels ConfigAdo, ConfigClaude, ConfigCopilot, ConfigJournal, ConfigSchedule, ConfigCatchup
  - SCHEMA_VERSION = 1 module constant
  - Extended tmp_state_dir fixture (now monkeypatches user_config_dir too)
affects:
  - Plan 06-04 (CLI rewire) will swap Config.from_env → Config.load at every CLI subcommand
  - Plan 06-05 (doctor effective-config block) consumes the resolved Config
  - All future Wave-3 plans build on this loader as their single config entry point
tech_stack_added: []
tech_stack_patterns:
  - Pydantic v2 nested submodels with model_config = ConfigDict(frozen=True)
  - model_validator(mode='after') for cross-field invariants (D-05 enabled→sessions_path gate)
  - Lazy import of tzlocal inside load() preserves monkeypatchability (CONTEXT §code_context)
  - Module-attribute lookup of platformdirs.user_config_dir (monkeypatch-friendly)
  - os.environ passed by reference (not dict-snapshot) to preserve Windows case-insensitive lookups
key_files_created: []
key_files_modified:
  - src/work_journal/config.py
  - tests/conftest.py
  - tests/test_config.py
decisions:
  - D-03: Config at user_config_dir (Roaming AppData) — separate from state at user_data_dir (Local)
  - D-04: ${VAR} env-template expansion in journal.output_dir; raw absolute paths pass through
  - D-05: claude/copilot enabled=true requires sessions_path (enforced via model_validator)
  - D-06: schema_version=1 hard-required; mismatch raises ConfigInvalid with remediation hint
  - D-11: load_dotenv_if_present and Config.from_env deleted entirely (no env-var fallback shim)
  - D-12: env-var resolution happens once at config-load time, not at scattered call sites
requirements: [CFG-01, CFG-02, CFG-03, CFG-05, CWD-02]
metrics:
  duration_minutes: 12
  tasks_completed: 3
  files_created: 0
  files_modified: 3
  tests_added: 17
  tests_total: 39
  completed: 2026-05-18
---

# Phase 6 Plan 2: Pydantic v2 Config Schema + TOML Loader Summary

Replaced the v1 env-var-only `Config` dataclass with a pydantic v2 nested-submodel schema and a `load()` function that resolves `%APPDATA%/work-journal/config.toml` via `platformdirs.user_config_dir("work-journal", appauthor=False)`. `${VAR}` references in `journal.output_dir` expand once at load time; unresolved variables raise `MissingEnvVar(var_name)`. Schema-version mismatch and TOML/validation failures route through `ConfigInvalid` with remediation hints. The loader is now the single config entry point — `Config.from_env` and `load_dotenv_if_present` are gone.

## What Shipped

### `tests/conftest.py` — Task 1

Extended the `tmp_state_dir` fixture to also create `tmp_path / "config"` and monkeypatch `platformdirs.user_config_dir` to return its path as a string. Existing `user_data_dir` / `user_log_dir` redirects preserved verbatim. State tests stay 16/16 green — no regression.

### `src/work_journal/config.py` — Task 2

Full rewrite. New shape:

- **Module constants:** `CONFIG_FILENAME = "config.toml"`, `SCHEMA_VERSION = 1`, `_ENV_VAR_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")`.
- **`default_config_path()`** returns `Path(platformdirs.user_config_dir("work-journal", appauthor=False)) / "config.toml"`. Module-attribute lookup style (per CONTEXT §code_context "Test fixtures monkeypatch `platformdirs.user_*_dir`").
- **Submodels** (all `model_config = ConfigDict(frozen=True)`):
  - `ConfigAdo(org, project, user_email)` — all `Field(min_length=1)`, no defaults.
  - `ConfigClaude(enabled, sessions_path: Path | None = None)` + `@model_validator(mode="after")` enforcing D-05.
  - `ConfigCopilot(...)` — same shape, declared as its own class with its own validator (not a subclass — avoids pydantic v2 inheritance surprises).
  - `ConfigJournal(output_dir, timezone)` — raw `output_dir` string; loader expands and writes the resolved Path onto the top-level config.
  - `ConfigSchedule(daily_time = "17:30")`, `ConfigCatchup(window_days = 7)`.
- **Top-level `Config`** with `model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)` (the `arbitrary_types_allowed` is for `ZoneInfo`). Includes post-loader-populated fields `journal_output_dir_resolved: Path` and `local_tz: ZoneInfo`. `@field_validator("schema_version")` hard-fails when `v != SCHEMA_VERSION` with a message containing the literals `"schema_version"` and `"upgrade"`.
- **`_expand_env_vars(value, env: Mapping[str, str])`** substitutes each `${VAR}` match; raises `MissingEnvVar(var_name)` for unresolved (D-04 + D-12).
- **`load(path=None)`** — public entry point. Sequence:
  1. Default to `default_config_path()` when no override.
  2. Absent file → `ConfigMissing` with `work-journal init` remediation.
  3. `tomllib.loads(...)` — `TOMLDecodeError` → `ConfigInvalid`.
  4. Expand `${VAR}` in `journal.output_dir` if it contains `${`. Passes `os.environ` (not `dict(os.environ)`) so Windows case-insensitive lookups survive.
  5. Resolve timezone: lazy `import tzlocal` and call `get_localzone()` when no `journal.timezone`; else `ZoneInfo(name)`.
  6. `Config.model_validate({...raw, "journal_output_dir_resolved": Path(...), "local_tz": local_tz})`. `ValidationError` → `ConfigInvalid`.
- **`Config.load(path=None)`** classmethod delegates to the module-level `load()` so call sites can use the idiomatic `Config.load()` per CONTEXT §Integration Points.
- **Deleted entirely** (per D-01 / D-11): `load_dotenv_if_present`, `Config.from_env`, `ConfigError`. No env-var fallback shim.

### `tests/test_config.py` — Task 3

17 tests covering the full D-01..D-06 + D-12 behavior contract. Mirrors `tests/test_state.py` shape (inline TOML write → `load(path=path)` → assert). Includes:

| Test | Asserts |
|------|---------|
| `test_config_path_under_appdata_roaming` | `default_config_path` resolves under monkeypatched `user_config_dir` |
| `test_load_raises_ConfigMissing_when_no_file` | D-01 hard-require |
| `test_schema_version_1_loads` | Happy path with valid TOML |
| `test_unknown_schema_version_raises_ConfigInvalid` | `match="schema_version"` |
| `test_invalid_toml_raises_ConfigInvalid` | `TOMLDecodeError` wrapped |
| `test_output_dir_env_var_expansion` | `${OneDriveCommercial}` resolved (env set) |
| `test_output_dir_missing_env_var_raises_MissingEnvVar` | `exc.value.var_name == "OneDriveCommercial"` |
| `test_output_dir_absolute_path_passes_through` | Raw absolute path |
| `test_claude_enabled_true_requires_sessions_path` | D-05 |
| `test_claude_enabled_false_omits_sessions_path` | D-05 |
| `test_copilot_enabled_true_requires_sessions_path` | D-05 |
| `test_copilot_enabled_false_omits_sessions_path` | D-05 |
| `test_ado_org_required` | `ado.org` missing → ConfigInvalid |
| `test_journal_timezone_loads_as_ZoneInfo` | Explicit IANA |
| `test_journal_timezone_defaults_via_tzlocal_when_absent` | Lazy-import monkeypatch |
| `test_Config_load_classmethod_delegates` | Facade |
| `test_config_is_frozen` | `model_config.frozen=True` invariant |

## Tests

- `pytest tests/test_config.py -x -v` → **17 passed**
- `pytest tests/test_state.py -x` → **16 passed** (no regression from conftest extension)
- `pytest tests/test_exceptions.py -x` → **6 passed**
- Combined targeted: **39 passed** in 0.55s

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 — Bug] D-05 validator did not fire when `sessions_path` was omitted from TOML**

- **Found during:** Task 3 (test_claude_enabled_true_requires_sessions_path failed)
- **Issue:** Pydantic v2's `@field_validator("sessions_path")` only runs when the field is *present* in the input dict. When TOML omits `sessions_path` entirely (the realistic D-05 failure mode — user writes `[claude]\nenabled=true` with no path), the validator is skipped and the field gets its default `None` value silently. The PATTERNS.md sketch (lines 116-122) used `field_validator` and would have shipped a broken contract.
- **Fix:** Switched both `ConfigClaude` and `ConfigCopilot` from `@field_validator("sessions_path")` to `@model_validator(mode="after")`. Post-construction validation always runs; correctly raises `ValueError` (wrapped as `ConfigInvalid` by the loader) when `enabled and sessions_path is None`.
- **Files modified:** `src/work_journal/config.py`
- **Commit:** `9ba9aed`

**2. [Rule 1 — Bug] Windows env-var case-sensitivity broke `${OneDriveCommercial}` expansion**

- **Found during:** Task 3 (test_output_dir_env_var_expansion failed despite `monkeypatch.setenv("OneDriveCommercial", ...)`)
- **Issue:** On Windows, `os.environ` is a case-insensitive mapping at the OS level — `os.environ.get("OneDriveCommercial")` and `os.environ.get("ONEDRIVECOMMERCIAL")` resolve identically. But `dict(os.environ)` snapshots into a plain `dict`, which is strictly case-sensitive and stores keys in their normalized (uppercase, on Windows) form. The first-cut implementation did `env = dict(os.environ)`, which silently broke real-laptop expansion: the env var is set and reachable via `os.environ`, but absent from `dict(os.environ)["OneDriveCommercial"]`. This would have shipped a config loader that worked on `os.environ`-monkeypatched tests if the keys matched exactly, then crashed on the actual user laptop with the very `MissingEnvVar` it was supposed to prevent.
- **Fix:** Loader passes `os.environ` directly (typed as `Mapping[str, str]`) into `_expand_env_vars`. Windows case-insensitive lookup is preserved. `_expand_env_vars` signature widened from `dict[str, str]` to `Mapping[str, str]`.
- **Files modified:** `src/work_journal/config.py`
- **Commit:** `9ba9aed`

### Known Wave-Boundary Issue (not a deviation — by planner design)

The plan's Task 3 acceptance criterion `Behavior: full suite \`pytest -x\` still green (no regression)` cannot be satisfied within this wave because Plan 06-02 deliberately deletes `Config.from_env`, `ConfigError`, and `load_dotenv_if_present` (per D-01 / D-11), while every CLI subcommand (`src/work_journal/cli/{bootstrap,doctor,run,dry_run,show,fetch}.py`) still imports those symbols. The CLI rewire is owned by **Plan 06-04 (wave 3, depends_on: [06-01, 06-02, 06-03])**, which will swap every call site to `Config.load()` and broaden the exception tuple.

Until Plan 06-04 ships:
- `pytest tests/test_config.py` — green (17/17)
- `pytest tests/test_state.py` — green (16/16)
- `pytest tests/test_exceptions.py` — green (6/6)
- `pytest` (full suite) — collection errors in CLI test modules (`ImportError: cannot import name 'ConfigError'`) — **expected and tracked**.

The plan's grep gate (`grep "load_dotenv_if_present\|Config.from_env" src/work_journal/config.py` returns nothing) is satisfied and intentionally conflicts with the "full suite green" criterion. This is a known wave-2 → wave-3 sequencing contract from the planner: ship the new contract in 06-02, migrate consumers in 06-04. Not a regression — Plan 06-04 is the prescribed remediation.

## Verification

- `pytest tests/test_config.py -x -v` exits 0 (17/17)
- `pytest tests/test_state.py -x` exits 0 (16/16) — conftest extension didn't regress
- `grep -n "load_dotenv_if_present\|Config\.from_env" src/work_journal/config.py` → no matches (grep gate passed)
- `grep -n "tomli\b\|tomli_w" src/work_journal/config.py` → no matches (CONTEXT §code_context "do NOT add tomli or tomli_w")

## Commits

| Commit  | Type | Message                                                                      |
| ------- | ---- | ---------------------------------------------------------------------------- |
| eed45a6 | test | test(06-02): extend tmp_state_dir fixture to monkeypatch user_config_dir     |
| 6bdf8fb | test | test(06-02): add failing tests for default_config_path + load (RED)          |
| 9c6489d | feat | feat(06-02): rewrite config.py with pydantic v2 + TOML loader (GREEN)        |
| 9ba9aed | test | test(06-02): comprehensive test suite for config.py + D-05 validator fix     |

## TDD Gate Compliance

- **RED:** `6bdf8fb` — `tests/test_config.py` referenced symbols `default_config_path` and `load` that did not exist on `work_journal.config`. Collection failed with `ImportError` as expected. No spurious passes.
- **GREEN:** `9c6489d` — Full rewrite of `config.py` made the 2 anchor tests pass.
- **REFACTOR:** Folded into `9ba9aed` along with the comprehensive test suite + 2 auto-fixed bugs (D-05 validator + Windows env-var case-sensitivity). Both changes are correctness fixes, not refactors per se, but no separate refactor commit was needed.

## Self-Check: PASSED

- FOUND: `src/work_journal/config.py` (modified — full rewrite)
- FOUND: `tests/conftest.py` (modified — fixture extended)
- FOUND: `tests/test_config.py` (modified — comprehensive rewrite)
- FOUND commit: `eed45a6` (Task 1 fixture)
- FOUND commit: `6bdf8fb` (Task 2 RED)
- FOUND commit: `9c6489d` (Task 2 GREEN)
- FOUND commit: `9ba9aed` (Task 3 + D-05/case-sensitivity fixes)
- Targeted suite: 39/39 passing (config + state + exceptions)
