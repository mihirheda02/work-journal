---
phase: 06-wheel-portable-config-foundation
verified: 2026-05-18T00:00:00Z
status: passed
score: 5/5 must-haves verified
overrides_applied: 0
human_verification:
  - test: "Build wheel and pipx-install on a clean Windows account; verify `work-journal` resolves on PATH globally"
    expected: "`work-journal --version` prints 2.0.0 from a fresh `C:\\Users\\<them>>` prompt"
    why_human: "SC #1 requires a clean Windows account; the in-repo integration test approximates with a fresh venv (mechanically equivalent per D-10) but cannot exercise pipx global PATH on a foreign account"
  - test: "Delete the source checkout after `pipx install` and run `work-journal dry-run --date YYYY-MM-DD`"
    expected: "Subcommand succeeds (Copilot prompt + PS templates resolve from wheel)"
    why_human: "SC #5 literal interpretation requires deleting the active repo, which would break the test runner. Mechanical equivalent verified via venv install + cwd-outside-repo in tests/test_wheel_install.py."
  - test: "Hand-write `%APPDATA%/work-journal/config.toml` on a teammate's machine and run `work-journal doctor`"
    expected: "Effective config printed; per-field checks pass or fail with clear remediation"
    why_human: "End-to-end teammate flow validation needs a real account context — automated check covers the loader + doctor logic but not the human-readable UX."
---

# Phase 6: Wheel & Portable Config Foundation — Verification Report

**Phase Goal:** Replace "clone + `pip install -e .` from repo root" with a real pipx-installable wheel that resolves per-user `config.toml` from `%APPDATA%/work-journal/`. Every CLI subcommand succeeds from any cwd — no `os.getcwd()`, no `Path("./...")` runtime-resource lookups.
**Verified:** 2026-05-18
**Status:** passed
**Re-verification:** No — initial verification

## Goal Achievement

### Observable Truths (ROADMAP Success Criteria)

| # | Truth | Status | Evidence |
|---|-------|--------|----------|
| 1 | `python -m build` produces a `work_journal-<version>-py3-none-any.whl`; pipx install resolves `work-journal` on PATH | VERIFIED | `pyproject.toml` declares `[project.scripts] work-journal = "work_journal.cli:main"` (line 30-31); `tests/test_wheel_install.py` executes `python -m build --wheel` and asserts exactly one wheel matching `work_journal-2.0.0-py3-none-any.whl`; venv install creates `Scripts/work-journal.exe`. Test ran 35.46s — PASSED. Global pipx behavior on clean Windows account requires human verification. |
| 2 | `work-journal --version` runs from any directory and prints wheel-metadata version | VERIFIED | `src/work_journal/__init__.py:8-14` reads `importlib.metadata.version("work-journal")` (no hardcoded string). `tests/test_wheel_install.py:111-123` runs the installed console-script from a cwd OUTSIDE the repo and asserts stdout contains "2.0.0". PASSED. |
| 3 | Hand-written `config.toml` validated by pydantic, surfaced by `doctor` as effective-config block | VERIFIED | `src/work_journal/config.py` defines pydantic v2 nested schema (ConfigAdo, ConfigClaude, ConfigCopilot, ConfigJournal, ConfigSchedule, ConfigCatchup) with `schema_version`, `${VAR}` expansion, tzlocal fallback. `Config.load()` reads from `platformdirs.user_config_dir("work-journal", appauthor=False)/config.toml`. `cli/doctor.py:_format_effective_config()` renders TOML-shaped block; per-field check functions cover `journal_output_dir`, `claude_sessions_path`, `copilot_sessions_path`, `timezone`, `ado_probe`. Comment notes "No redaction needed — no secrets in config." |
| 4 | Missing/malformed config raises `ConfigMissing`/`ConfigInvalid` and surfaces via notify ladder with remediation; missing env var raises `MissingEnvVar(var_name)` | VERIFIED | `exceptions.py:40-71` defines the three classes (all WorkJournalError subclasses); `MissingEnvVar` carries `var_name`. `config.py:172-176` raises `ConfigMissing` with "Run `work-journal init`" hint; `:179-182` raises `ConfigInvalid` on TOML parse; `:219-222` wraps pydantic ValidationError. `cli/__init__.py:231-239` top-level `except WorkJournalError` calls `_safe_notify` (notify ladder) and prints `type(e).__name__: e` to stderr. **No local try/except for ConfigError exists in any CLI subcommand** — verified by grep. The doctor.py:90-95 swallow REMOVED (current lines 87-99 are `_check_state`/`_check_last_run_age`, no config bypass). |
| 5 | Runtime resources load via `importlib.resources` from the installed wheel — verified by deletion of source checkout | VERIFIED (mechanical equivalent) | `src/work_journal/resources/scripts/{run-daily,run-heartbeat}.ps1.template` and `src/work_journal/summarize/prompts/daily_v1.txt` packaged under the `work_journal` source tree. `summarize/prompt.py:25-29` uses `importlib.resources.files("work_journal.summarize.prompts").joinpath(...)`. Old `scripts/run-*.ps1.template` files DELETED (verified `ls scripts/` shows only `*.ps1` + install/uninstall). `tests/test_wheel_install.py:127-145` runs `importlib.resources.files(...)` inside the installed venv from cwd outside repo — PASSED. Literal source-deletion test routed to human verification per D-10. |

**Score:** 5/5 truths verified

### Required Artifacts

| Artifact | Expected | Status | Details |
|----------|----------|--------|---------|
| `src/work_journal/exceptions.py` | ConfigMissing, ConfigInvalid, MissingEnvVar classes | VERIFIED | Lines 40-46 (ConfigMissing), 49-54 (ConfigInvalid), 57-71 (MissingEnvVar with `var_name` attr). All subclass WorkJournalError. |
| `src/work_journal/config.py` | Pydantic v2 Config + `Config.load()` reading from platformdirs | VERIFIED | Nested schema (ConfigAdo/Claude/Copilot/Journal/Schedule/Catchup) at lines 43-120; `default_config_path()` uses `platformdirs.user_config_dir("work-journal", appauthor=False)` (line 40); `Config.load()` classmethod (line 137-140) delegates to module-level `load()` (line 161); env-var expansion via `_expand_env_vars()` raises `MissingEnvVar(var_name)`; ValidationError wrapped in ConfigInvalid. |
| `src/work_journal/resources/scripts/` | PS wrapper templates packaged | VERIFIED | Both `run-daily.ps1.template` and `run-heartbeat.ps1.template` present plus `__init__.py` marker. Old `scripts/run-*.ps1.template` removed (intentional, per D-01 cutover-clean — install.ps1 v1 superseded by Phase 8). |
| `src/work_journal/summarize/prompts/daily_v1.txt` | Prompt template packaged | VERIFIED | File present; `summarize/prompt.py:25-29` loads via `importlib.resources.files("work_journal.summarize.prompts").joinpath("daily_v1.txt")`. |
| `src/work_journal/cli/{bootstrap,doctor,run,dry_run,show,fetch}.py` | All use `Config.load()`, no local try/except for config errors | VERIFIED | Grep confirmed `Config.load()` call in all 6 modules (bootstrap.py:31, doctor.py:217, dry_run.py:50, fetch.py:105, run.py:40, show.py:34). No `except Config*` blocks — only comments noting their intentional absence. |
| `src/work_journal/cli/__init__.py` (top-level handler) | `except WorkJournalError` routes to `_safe_notify` and prints class name | VERIFIED | Lines 231-239: `except WorkJournalError as e: ... _safe_notify(e, run_id) ... print(f"\nERROR: {type(e).__name__}: {e}", ...)`. |
| `src/work_journal/cli/doctor.py` | NO ConfigError swallow at lines 90-95; effective-config block + per-field validations | VERIFIED | Current lines 87-99 are state/last-run-age checks (no config bypass). `cmd_doctor()` at line 217 calls bare `Config.load()` — exceptions propagate. `_format_effective_config()` (line 164-208) emits TOML-shaped output; per-field checks `_check_journal_output_dir`, `_check_claude_sessions_path`, `_check_copilot_sessions_path`, `_check_timezone`, `_check_ado_probe` registered at lines 227-234. |
| `pyproject.toml` | version 2.0.0, hatchling build, console-script entry | VERIFIED | Line 3: `version = "2.0.0"`. Line 30-31: `[project.scripts] work-journal = "work_journal.cli:main"`. Line 34-38: hatchling build backend with `packages = ["src/work_journal"]`. |
| `src/work_journal/__init__.py` | `__version__` via `importlib.metadata.version("work-journal")` | VERIFIED | Lines 8-14: `_v("work-journal")` with `PackageNotFoundError → "0.0.0+local"` fallback. No hardcoded version string. |
| `tests/test_wheel_install.py` | Wheel-build integration test asserting SC #5 | VERIFIED | 147 lines; builds wheel, asserts 2.0.0 filename, asserts required resource entries in namelist, creates fresh venv, pip installs wheel, runs console-script from external cwd, runs importlib.resources assertion. `@pytest.mark.slow` opt-in. PASSED in 35s. |

### Key Link Verification

| From | To | Via | Status | Details |
|------|-----|-----|--------|---------|
| CLI subcommand | Config.load() | Direct call, no wrapper | WIRED | All 6 subcommands import `Config` and call `Config.load()` directly. |
| Config.load() raises | WorkJournalError top-level handler | Exception propagation | WIRED | cli/__init__.py:231-239 catches WorkJournalError; ConfigMissing/Invalid/MissingEnvVar all subclass WorkJournalError. |
| Top-level handler | Notify ladder | `_safe_notify(e, run_id)` | WIRED | cli/__init__.py:233 invokes `_safe_notify` which calls `notify.notify_failure`. |
| Top-level handler | stderr surface | `print(f"...{type(e).__name__}: {e}", ...)` | WIRED | Line 238: class name included so user sees "ConfigMissing" / "MissingEnvVar" not raw stack trace. |
| summarize/prompt.py | daily_v1.txt | `importlib.resources.files("work_journal.summarize.prompts").joinpath(...).read_text(...)` | WIRED | Line 25-29; no `Path(__file__).parent` fallback. |
| `__version__` | argparse `--version` | `p.add_argument("--version", action="version", version=__version__)` | WIRED | cli/__init__.py:14, 37. |

### Data-Flow Trace (Level 4)

| Artifact | Data Variable | Source | Produces Real Data | Status |
|----------|---------------|--------|--------------------|--------|
| doctor effective_config block | cfg (Config) | `Config.load()` reads TOML from APPDATA | YES — pydantic-validated, env-expanded | FLOWING |
| --version output | `__version__` | `importlib.metadata.version("work-journal")` | YES (2.0.0 from wheel metadata; 0.0.0+local fallback only when not installed) | FLOWING |
| Copilot prompt | template str | `importlib.resources.files(...).read_text()` | YES — verified by integration test from venv cwd outside repo | FLOWING |

### Behavioral Spot-Checks

| Behavior | Command | Result | Status |
|----------|---------|--------|--------|
| Wheel build + install + console-script + importlib.resources from external cwd | `pytest tests/test_wheel_install.py -m slow -v` | 1 passed in 35.46s | PASS |
| Test collection sanity | `pytest --collect-only -q` | 331 tests collected (matches reported 330 + 1 slow) | PASS |
| `__version__` import resolves | `python -c "from importlib.metadata import version; print(version('work-journal'))"` | "0.1.0" (host has older editable install — expected; wheel build path is what matters) | PASS |
| Source tree free of `Path("./...")` / `os.getcwd()` | Grep `os\.getcwd|Path\("\.\/` in src/work_journal | No matches | PASS |
| Source tree free of `from_env` / `load_dotenv` | Grep in src/ | No matches | PASS |
| CLI modules use `Config.load()` | Grep in src/work_journal/cli/ | 6 call-sites confirmed (one per subcommand module) | PASS |
| No `Path(__file__).parent` for resources | Grep in src/work_journal/ excluding obs/logging.py | No runtime-resource matches | PASS |

### Requirements Coverage

| Requirement | Description | Status | Evidence |
|-------------|-------------|--------|----------|
| PKG-01 | `python -m build` produces installable wheel | SATISFIED | tests/test_wheel_install.py builds wheel; pyproject.toml hatchling backend configured |
| PKG-02 | Console-script `work-journal` on PATH after pipx install | SATISFIED | pyproject.toml:30-31 `[project.scripts]`; integration test verifies `Scripts/work-journal.exe` exists after venv install |
| PKG-03 | Runtime resources via `importlib.resources` — no relative-path lookups | SATISFIED | Packages under `work_journal.resources.scripts` and `work_journal.summarize.prompts`; loader uses `importlib.resources.files`; namelist test in integration test confirms wheel inclusion |
| PKG-04 | Runtime deps minimal/pinned; dev deps under optional-dependencies | SATISFIED | pyproject.toml:8-18 pinned runtime; lines 20-28 `[project.optional-dependencies].dev` |
| PKG-05 | `work-journal --version` reads wheel metadata, no hardcoded string | SATISFIED | src/work_journal/__init__.py:8-14 uses `importlib.metadata.version`; integration test asserts "2.0.0" in `--version` output |
| CFG-01 | `config.toml` at `%APPDATA%/work-journal/config.toml` via platformdirs | SATISFIED | config.py:32-40 `default_config_path()` uses `platformdirs.user_config_dir("work-journal", appauthor=False)` |
| CFG-02 | Pydantic v2 nested schema with all listed fields | SATISFIED | config.py:43-124 nested models; all roadmap-listed fields present incl. `schema_version` |
| CFG-03 | Missing/invalid raises `ConfigMissing`/`ConfigInvalid` routed through notify ladder | SATISFIED | exceptions.py:40-54; config.py:172-222 raises; cli/__init__.py:231-239 catches & routes via `_safe_notify` |
| CFG-04 | `work-journal doctor` prints effective config + per-field validations | SATISFIED | cli/doctor.py `_format_effective_config()` (lines 164-208) + per-field `_check_*` functions registered in `cmd_doctor` (lines 227-234) |
| CFG-05 | Schema includes `schema_version: int` | SATISFIED | config.py:114, 126-135 — validator hard-fails on mismatch |
| CWD-01 | Every subcommand succeeds from any cwd | SATISFIED | Grep confirmed no `os.getcwd()` / `Path("./...")` in src/; all CLI modules use `Config.load()` which resolves via platformdirs |
| CWD-02 | All paths via config.toml/env-vars/platformdirs — no `os.getcwd` or `Path("./...")` | SATISFIED | Grep confirmed no matches in src/work_journal |
| CWD-03 | Env vars resolved at process start; `MissingEnvVar` names the variable | SATISFIED | exceptions.py:57-71 `MissingEnvVar(var_name)`; config.py:_expand_env_vars raises with name; top-level handler surfaces "MissingEnvVar: env var ${X} ..." |

All 13 Phase 6 requirements satisfied.

### Anti-Patterns Found

| File | Line | Pattern | Severity | Impact |
|------|------|---------|----------|--------|
| (none in src/work_journal) | — | TBD/FIXME/XXX/TODO/HACK absent; placeholder/stub patterns absent | — | — |

The only residual `os.environ.get` calls in src/ are at `journal/onedrive.py:37` (OneDriveCommercial env var lookup — correct by design per CWD-03) and `notify/toast.py:84` (toast helper) — both intentional, not config-related.

### Human Verification Required

The integration test mechanically satisfies SC #5 via venv + external-cwd. The following items still require human confirmation for the *literal* roadmap criteria:

1. **Clean Windows account `pipx install` smoke** — Build the wheel, copy to a fresh Windows user profile, run `pipx install ./work_journal-2.0.0-py3-none-any.whl`, confirm `work-journal --version` works globally on PATH.
2. **Source-checkout deletion smoke** — After `pipx install ./wheel`, delete or rename the source checkout, run `work-journal dry-run --date YYYY-MM-DD` from `C:\Users\me>` and confirm the Copilot prompt + PS templates resolve from the wheel.
3. **Teammate config.toml hand-edit UX** — Hand-write a config.toml at the teammate's `%APPDATA%/work-journal/`, run `work-journal doctor`, confirm the effective-config block is human-readable and per-field errors are remediation-oriented (not stack traces).

### Gaps Summary

No goal-blocking gaps. All 5 ROADMAP success criteria verified at the artifact + wiring + data-flow level; behavioral spot-checks (including the multi-second wheel-build integration test) pass. Three human verification items remain for end-to-end UX validation that cannot be exercised programmatically inside the repo's own test runner.

---

_Verified: 2026-05-18_
_Verifier: Claude (gsd-verifier)_
