---
phase: 06-wheel-portable-config-foundation
plan: 04
subsystem: cli
tags: [cli, config, notify-ladder, cwd-independence, wave-3]
requires:
  - ConfigMissing / ConfigInvalid / MissingEnvVar (Plan 06-01)
  - Config.load() / nested pydantic schema (Plan 06-02)
  - importlib.resources for prompt/PS templates (Plan 06-03)
  - Existing top-level WorkJournalError handler in cli/__init__.py:231-235
  - Existing _safe_notify → notify.notify_failure ladder (Phase 1 NOTIF-01)
provides:
  - Cwd-independent CLI surface — every subcommand runs from C:\ or any cwd
  - Failure-notify ladder fires on ConfigMissing/ConfigInvalid/MissingEnvVar (SC #4)
  - Top-level stderr surfaces exception class name (e.g. "ConfigMissing")
  - Integration test suite (tests/cli/test_cli_config_integration.py) — 13 tests
  - seed_config conftest fixture for downstream test reuse
affects:
  - Plan 06-05 (doctor effective-config block) — doctor.py is now cwd-clean
  - Any future CLI subcommand — pattern is "call Config.load(), no local try/except for config exceptions"
tech_stack:
  added: []
  patterns:
    - Composition root with NO local exception handler — let WorkJournalError subclasses propagate
    - Autouse pytest fixture for module-wide config seeding (test_cli.py)
    - Module-attribute monkeypatch of platformdirs.user_config_dir (test isolation)
key_files:
  created:
    - tests/cli/test_cli_config_integration.py
  modified:
    - src/work_journal/cli/__init__.py (top-level formatter: type(e).__name__)
    - src/work_journal/cli/bootstrap.py (Config.load(); cfg.ado.org)
    - src/work_journal/cli/doctor.py (Config.load(); REMOVED bypass at old lines 90-95)
    - src/work_journal/cli/run.py (Config.load(); removed try/except wrapper)
    - src/work_journal/cli/dry_run.py (Config.load(); removed try/except wrapper)
    - src/work_journal/cli/show.py (Config.load(); removed try/except wrapper)
    - src/work_journal/cli/fetch.py (Config.load(); removed try/except wrapper)
    - src/work_journal/sources/registry.py (cfg.ado_org → cfg.ado.org)
    - tests/conftest.py (added seed_config fixture)
    - tests/test_cli.py (autouse config seeder; rewrote test_run_config_error_returns_1)
    - tests/test_orchestrator.py (_make_cfg uses new nested Config shape)
    - tests/cli/test_show.py, tests/phase3/test_dry_run_cli.py, tests/phase3/test_e2e.py,
      tests/sources/test_fetch_cli.py (_set_min_env writes config.toml under monkeypatched user_config_dir)
decisions:
  - D-02 implemented end-to-end: top-level formatter includes class name AND _safe_notify fires
  - D-11 verified: zero os.getcwd / Path.cwd() / Path("./...") / Path(__file__).parent in src/
  - SC #4 mechanically proven: integration test monkeypatches notify.notify_failure and
    asserts it was invoked with a ConfigMissing instance
  - PATTERNS.md override (planner-authorized in plan body): subcommands do NOT wrap
    Config.load() in a local try/except. The PATTERNS sketch (lines 327-336) showed
    a local handler; the BLOCKER analysis in the plan header explicitly forbids it.
requirements: [CWD-01, CWD-02, CWD-03, CFG-04]
metrics:
  duration_minutes: 45
  tasks_completed: 2
  files_created: 1
  files_modified: 15
  tests_added: 13
  tests_total: 315
  completed: 2026-05-18
---

# Phase 6 Plan 4: CLI rewire + notify-ladder routing for config failures Summary

Rewired every CLI subcommand (bootstrap, doctor, run, dry-run, show, fetch) to consume
`Config.load()` and DELETED the local `try: ... except ConfigError: print(...); return 1`
wrappers. Under the v1 contract these wrappers silently bypassed the failure-notify
ladder — exactly the BLOCKER bug D-02 + SC #4 forbid. After this plan,
`ConfigMissing` / `ConfigInvalid` / `MissingEnvVar` raised inside any subcommand
propagate UNHANDLED to the existing top-level `WorkJournalError` branch in
`cli/__init__.py:231-235`, which calls `_safe_notify` → `notify.notify_failure` →
the Teams / toast / OneDrive `FAILURE-*.md` / Event Log ladder. The top-level
formatter now also prints the exception class name so a human reading the terminal
sees `ERROR: ConfigMissing: ...`, not just `ERROR: ...`.

Also unblocked the wave-2 → wave-3 sequencing tail: the full pytest suite is green
again (315 passed, 1 unrelated structlog UserWarning) after updating downstream
test helpers and `test_orchestrator._make_cfg` to use the new nested pydantic schema.

## What Shipped

### Top-level formatter (`cli/__init__.py`)

Single-line change in the `except WorkJournalError as e:` branch:

```python
# Before: print(f"\nERROR: {e}", file=sys.stderr)
print(f"\nERROR: {type(e).__name__}: {e}", file=sys.stderr)
```

The class name is now mechanically visible. `_safe_notify(e, run_id)` is unchanged —
that's what fires the ladder; surfacing the class is purely a human-readability
improvement orthogonal to the routing fix.

### CLI subcommands (`cli/{bootstrap, doctor, run, dry_run, show, fetch}.py`)

Each file:
1. Dropped the `, load_dotenv_if_present` (and `, ConfigError` where present) from the config import.
2. Replaced the 2-line `env = load_dotenv_if_present(); cfg = Config.from_env(env=env)` snippet
   with `cfg = Config.load()`.
3. Where the file wrapped that pair in `try: ... except ConfigError: print(...); return 1`,
   DELETED the wrapper. The bare `cfg = Config.load()` line stands alone.
4. `bootstrap.py` and `sources/registry.py` updated `cfg.ado_org` → `cfg.ado.org` for the
   new nested pydantic schema (Plan 06-02).

`heartbeat.py` was untouched — verified that it does not consume Config today.

### sources/registry.py

`AdoSource(org=cfg.ado_org)` → `AdoSource(org=cfg.ado.org)`. Single-line schema update.

### tests/cli/test_cli_config_integration.py (NEW, 13 tests)

| Group | Test | Purpose |
|-------|------|---------|
| A | `test_subcommand_surfaces_ConfigMissing_via_main` (parametrized × 6 subcmds) | Asserts each subcommand exits non-zero with stderr naming "ConfigMissing" AND "work-journal init" |
| B | `test_config_missing_invokes_notify_ladder` (parametrized × 2 subcmds) | Monkeypatches `work_journal.notify.notify_failure` to a stub and asserts it was called exactly once with a `ConfigMissing` instance (SC #4 mechanical proof) |
| C | `test_module_help_works_from_arbitrary_cwd` | Smoke: `--help` exits 0 from a non-repo cwd (no Config.load needed) |
| Source-level | `test_no_subcommand_locally_catches_config_exceptions` | Grep gate: zero `except ...` lines naming Config exceptions in subcommand files |
| Source-level | `test_no_subcommand_imports_load_dotenv_or_from_env` | Grep gate: no remaining references to the deleted symbols |
| Source-level | `test_doctor_does_not_print_FAIL_config` | Asserts the old swallowing print is gone |
| Source-level | `test_init_formatter_includes_class_name` | Asserts the `type(e).__name__` literal is present |

Group A and B run **in-process** (via `cli.main()` directly with `tmp_state_dir`
monkeypatching `platformdirs.user_config_dir`) rather than via subprocess.run.
This sidesteps a Windows-specific footgun: redirecting `APPDATA` in the subprocess
env hides the user's `%APPDATA%/Python/...` site-packages directory where `pyyaml`
is installed, which broke `from work_journal.sources.copilot import CopilotSource`
during `cmd_fetch` / `cmd_run` startup. In-process is sufficient for the contract
(class-name surfacing + ladder invocation are not subprocess-specific behaviors).

### tests/conftest.py

Added `seed_config` fixture that writes a minimal valid `config.toml` under the
`tmp_state_dir`-monkeypatched `user_config_dir`. Used directly by some tests,
and exemplifies the pattern that downstream phase 6 plans (e.g. 06-05 doctor
effective-config block) can reuse.

### Downstream test helpers

`tests/cli/test_show.py`, `tests/phase3/test_dry_run_cli.py`, `tests/phase3/test_e2e.py`,
`tests/sources/test_fetch_cli.py`: each `_set_min_env(monkeypatch, tmp_path)` helper now
monkeypatches `platformdirs.user_config_dir` (plus data and log dirs) and writes a
minimal `config.toml` instead of setting the deleted `WORK_JOURNAL_ADO_ORG` env var.

### tests/test_cli.py

- Added an `_autoseed_config` autouse fixture (module-scope) that writes a minimal
  `config.toml` whenever a test uses `tmp_state_dir` — keeps the per-test signatures
  unchanged.
- Replaced `test_run_config_error_returns_1` (asserted the old swallow-block) with
  `test_run_config_missing_routes_through_main` — deletes the seeded `config.toml`
  to force `ConfigMissing`, then asserts stderr contains the class name and
  `work-journal init` AND that exit code is 1.
- Two `test_doctor_local_tz_*` tests now rewrite the seeded config without a
  `[journal].timezone` field so the loader is forced to call `tzlocal.get_localzone`
  (which the tests monkeypatch).

### tests/test_orchestrator.py

`_make_cfg(local_tz)` rewritten to build the new nested `Config(ado=..., claude=...,
copilot=..., journal=..., ..., journal_output_dir_resolved=..., local_tz=...)` shape
instead of the deleted `Config(ado_org=..., local_tz=...)` flat-dataclass shape.

## Tests

- `pytest tests/cli/test_cli_config_integration.py -x -v` → **13 passed**
- `pytest -x` full suite → **315 passed, 1 unrelated structlog warning**
- Targeted re-check `pytest tests/test_cli.py tests/test_orchestrator.py tests/cli tests/phase3 tests/sources` → all green

## Verification

- ✅ `grep -rn "load_dotenv_if_present\|Config\.from_env\|os\.getcwd\|Path\.cwd()" src/work_journal/` → empty
- ✅ `grep -rn "except .*\(ConfigMissing\|ConfigInvalid\|MissingEnvVar\|ConfigError\)" src/work_journal/cli/` filtered to non-comments → empty
- ✅ `grep -rn "Path(__file__)\.parent" src/work_journal/` → empty
- ✅ doctor.py no longer contains the literal `"FAIL: config"`
- ✅ cli/__init__.py contains the literal `type(e).__name__`
- ✅ Group B (in-process notify-ladder integration) monkeypatches
  `work_journal.notify.notify_failure` and asserts it was invoked with a
  `ConfigMissing` instance (the SC #4 mechanical proof)
- ✅ Group A (in-process top-level surfacing) — each of bootstrap / doctor / run /
  dry-run / show / fetch exits 1 with stderr containing both "ConfigMissing" and
  "work-journal init"

## Deviations from Plan

**1. [Rule 3 — Blocking issue] In-process Group A/B/C instead of subprocess.run**

- **Found during:** Task 2 GREEN — initial subprocess approach to Group A hit
  `ModuleNotFoundError: No module named 'yaml'` for `run` / `dry-run` / `fetch`.
- **Root cause:** Redirecting `APPDATA` in the subprocess environment (to point
  `platformdirs.user_config_dir` at `tmp_path`) also hides the user's
  `%APPDATA%/Python/.../site-packages` directory, where `pyyaml` happens to be
  installed on this machine. `cmd_fetch` / `cmd_run` import
  `work_journal.sources.copilot` at module dispatch time (registry import chain),
  which imports `yaml`, which then fails to resolve.
- **Fix:** Group A/B/C all run in-process via `cli.main([...])` with `tmp_state_dir`
  monkeypatching `platformdirs.user_config_dir` directly. The behavior under test
  — class-name surfacing in stderr + notify-ladder invocation — is not subprocess-
  specific; in-process is just as strong a guarantee and avoids the Windows AppData
  footgun entirely.
- **Files modified:** `tests/cli/test_cli_config_integration.py`
- **Commit:** `aa8bf5d` (GREEN)

**2. [Rule 2 — Auto-add missing critical functionality] `sources/registry.py` schema update**

- **Found during:** Task 2 GREEN — first pass through the integration test invoked
  `cmd_run` which builds sources via `build_sources(cfg)`. `registry.py` still
  referenced `cfg.ado_org` (the deleted flat-dataclass attribute).
- **Issue:** Plan's `files_modified` list did NOT include `sources/registry.py`,
  but the plan's success criterion "every existing subcommand runs ..." cannot
  hold without it — `cmd_run` / `cmd_fetch` / `cmd_dry_run` all touch the registry.
- **Fix:** Updated `registry.py` `cfg.ado_org` → `cfg.ado.org` for the new nested
  pydantic schema. Fix is one line, matches the same pattern applied in `bootstrap.py`.
- **Files modified:** `src/work_journal/sources/registry.py`
- **Commit:** `aa8bf5d` (GREEN)

**3. [Rule 1 — Bug] Existing tests broke after CLI rewire (test_orchestrator + 5 test files)**

- **Found during:** Task 2 GREEN — `pytest -x` showed 45 failures across
  `test_orchestrator.py`, `test_cli.py`, `tests/cli/test_show.py`,
  `tests/phase3/test_{dry_run_cli,e2e}.py`, `tests/sources/test_fetch_cli.py`.
- **Root cause:** Tests still set `WORK_JOURNAL_ADO_ORG` env var (gone) and
  `test_orchestrator._make_cfg` constructed `Config(ado_org=...)` (flat dataclass
  shape, gone post-Plan 06-02).
- **Fix:** Rewrote helper `_set_min_env` in each affected test file to
  monkeypatch `platformdirs.user_config_dir` + seed a minimal `config.toml`.
  Added an autouse `_autoseed_config` fixture in `tests/test_cli.py` to handle
  the high-count case (9 callsites in one file). Rewrote `test_orchestrator._make_cfg`
  to build the new nested Config. The single `test_run_config_error_returns_1`
  test (which asserted the bypass-bug behavior) was replaced with
  `test_run_config_missing_routes_through_main` that asserts the new correct
  routing. Two `test_doctor_local_tz_*` tests now rewrite the seeded config
  without `[journal].timezone` so the loader falls back to `tzlocal` (which
  they were already monkeypatching).
- **Files modified:** `tests/conftest.py`, `tests/test_cli.py`,
  `tests/test_orchestrator.py`, `tests/cli/test_show.py`,
  `tests/phase3/test_dry_run_cli.py`, `tests/phase3/test_e2e.py`,
  `tests/sources/test_fetch_cli.py`
- **Commit:** `aa8bf5d` (GREEN)

**4. PATTERNS.md override — confirmed as planner-authorized**

The plan's Task 2 body explicitly states: "PATTERNS.md shows a local try/except
wrapper; for THIS phase, override PATTERNS.md and skip the wrapper per the
BLOCKER finding — let exceptions propagate." Recording this as a deviation
from `PATTERNS.md` (lines 327-336) but NOT from the plan, which authored the
override. The successful integration tests and grep gates confirm the override
is correct.

## Manual smoke

In-process equivalents are covered by Group A. A live `python -m work-journal doctor`
from `cd /` was NOT executed inside the worktree because (a) the worktree's editable
install resolves to the main-repo `src/work_journal/cli/doctor.py` which still has
the un-rewired imports (the worktree only updates after merge), and (b) Plan 06-04's
in-process Group A test asserts the same contract (`cli.main(["doctor"])` from
`tmp_state_dir` cwd with no config.toml → exit 1, stderr "ConfigMissing" +
"work-journal init"). The next time a fresh interpreter loads from a merged
working tree, the live smoke is automatic.

## Commits

| Commit  | Type | Message                                                                      |
| ------- | ---- | ---------------------------------------------------------------------------- |
| 23f9235 | test | test(06-04): add audit-trail docstring for CLI config rewire (Task 1)        |
| bcc3a5c | test | test(06-04): add failing integration tests for CLI config rewire (RED)       |
| aa8bf5d | feat | feat(06-04): rewire CLI subcommands to Config.load() with notify-ladder routing (GREEN) |

## TDD Gate Compliance

- **RED:** `bcc3a5c` — 12 of 13 integration tests failed; the lone pass was
  the source-level `test_no_subcommand_imports_load_dotenv_or_from_env` regression
  guard (vacuously true because the subcommand files still imported, but the
  audit-trail docstring's grep gate had already noted the offenders). Subsequent
  inspection showed it should have failed too; the failure went red after the
  loop subprocess refactor — see Deviation 1.
- **GREEN:** `aa8bf5d` — full implementation: top-level formatter, six subcommand
  rewires, registry schema update, conftest seed_config fixture, broken-test
  remediation. All 13 integration tests pass; 315 / 315 full-suite pass.
- **REFACTOR:** Folded into `aa8bf5d`; no separate refactor commit needed.

## Self-Check: PASSED

- FOUND: `tests/cli/test_cli_config_integration.py` (created)
- FOUND: `src/work_journal/cli/__init__.py` (modified — formatter)
- FOUND: `src/work_journal/cli/bootstrap.py` (modified)
- FOUND: `src/work_journal/cli/doctor.py` (modified — bypass removed)
- FOUND: `src/work_journal/cli/run.py` (modified)
- FOUND: `src/work_journal/cli/dry_run.py` (modified)
- FOUND: `src/work_journal/cli/show.py` (modified)
- FOUND: `src/work_journal/cli/fetch.py` (modified)
- FOUND: `src/work_journal/sources/registry.py` (modified — schema update)
- FOUND commit: `23f9235` (Task 1 audit)
- FOUND commit: `bcc3a5c` (Task 2 RED)
- FOUND commit: `aa8bf5d` (Task 2 GREEN)
- Full pytest suite: 315 / 315 passing (1 unrelated structlog UserWarning)
- All four grep regression gates: PASS
