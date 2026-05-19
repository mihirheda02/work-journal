---
phase: 07-init-wizard
plan: 01
subsystem: cli
tags: [init-wizard, config, packaging, importlib-resources, foundation]
dependency_graph:
  requires: []
  provides:
    - "questionary runtime dep available to all subsequent Phase 07 plans"
    - "importlib.resources path work_journal.resources.config.default.toml.template"
    - "`work-journal init` argparse surface with --write-default / --reconfigure mutex"
    - "cmd_init stub importable from work_journal.cli.init"
    - "D-13 drift gate enforces template ↔ Config field parity at PR time"
  affects:
    - "Plan 02 (wizard implementation) replaces cmd_init body, reads template via importlib.resources"
tech_stack:
  added:
    - "questionary>=2.1,<3.0 (runtime dep — D-01)"
  patterns:
    - "importlib.resources.files() over a package marker __init__.py for shipped templates"
    - "argparse mutually-exclusive group for flag pairs"
    - "lazy import in dispatch arm to keep import errors scoped to the subcommand"
    - "Pydantic v2 model_fields recursion for schema-vs-template drift gates"
key_files:
  created:
    - "src/work_journal/resources/config/__init__.py"
    - "src/work_journal/resources/config/default.toml.template"
    - "src/work_journal/cli/init.py"
    - "tests/cli/test_init_template_schema_parity.py"
  modified:
    - "pyproject.toml"
    - "src/work_journal/cli/__init__.py"
decisions:
  - "Stub cmd_init in Plan 01 so dispatch wiring lands atomically; Plan 02 replaces body"
  - "Template ships enabled=true defaults for claude+copilot so sessions_path appears (D-12)"
  - "Drift gate excludes loader-populated post-load fields (journal_output_dir_resolved, local_tz) and pydantic-optional fields"
metrics:
  duration_minutes: ~10
  tasks_completed: 3
  files_created: 4
  files_modified: 2
  tests_added: 1
  completed_date: "2026-05-19"
---

# Phase 07 Plan 01: Foundation Summary

Wave-1 foundation for the Phase 07 init wizard — lands the questionary runtime dep, the importlib.resources-packaged `default.toml.template` (D-12), the `work-journal init` argparse surface with mutually-exclusive `--write-default` / `--reconfigure` flags, a `cmd_init` stub so dispatch imports succeed, and the D-13 schema-vs-template drift gate test. No wizard logic — Plan 02 owns that.

## What Landed

### Files Created

| Path                                                            | Role                                                                                         |
| --------------------------------------------------------------- | -------------------------------------------------------------------------------------------- |
| `src/work_journal/resources/config/__init__.py`                 | Package marker enabling `importlib.resources.files("work_journal.resources.config")`         |
| `src/work_journal/resources/config/default.toml.template`       | D-12 commented TOML template — every required pydantic field with `# description` comment    |
| `src/work_journal/cli/init.py`                                  | Minimal `cmd_init(run_id, *, write_default, reconfigure)` stub raising `NotImplementedError` |
| `tests/cli/test_init_template_schema_parity.py`                 | D-13 drift gate — recurses `Config.model_fields` and asserts template covers every required field |

### Files Modified

| Path                              | Change                                                                                                |
| --------------------------------- | ----------------------------------------------------------------------------------------------------- |
| `pyproject.toml`                  | Append `"questionary>=2.1,<3.0",` to `[project.dependencies]`                                         |
| `src/work_journal/cli/__init__.py` | (a) Add `"init"` to `INTERACTIVE_SUBCOMMANDS` (b) register `init` subparser with mutex group (c) add dispatch arm lazy-importing `cmd_init` |

## Commits

| Task | Hash      | Type   | Subject                                                                |
| ---- | --------- | ------ | ---------------------------------------------------------------------- |
| 1    | `f940056` | feat   | add questionary dep, config/ resources package, cli/init.py stub        |
| 2    | `b4a6381` | feat   | wire `init` subparser + dispatch in cli/__init__.py                    |
| 3    | `c902c07` | test   | D-13 drift gate for default.toml.template vs Config schema             |

## Template Contents (D-12)

```
schema_version = 1                          # constant, do not edit
[ado] org / project / user_email            # required str (min_length=1)
[claude] enabled = true / sessions_path     # bool + path (model_validator requires when enabled)
[copilot] enabled = true / sessions_path    # same shape as [claude]
[journal] output_dir / timezone             # output_dir keeps literal ${OneDriveCommercial} per D-04
[schedule] daily_time = "17:30"             # HH:MM zero-padded for Phase 08 awareness
[catchup] window_days = 7                   # PROJECT.md hard cap
```

Path values use forward slashes (Pitfall 8); `${OneDriveCommercial}` is left literal so the loader can resolve per Windows session (D-04 / D-05 / Pitfall 4).

## Argparse Surface

```
$ work-journal init --help
usage: work-journal init [-h] [--write-default | --reconfigure]

$ work-journal init                          # both flags False → cmd_init(run_id, write_default=False, reconfigure=False)
$ work-journal init --write-default          # write_default=True
$ work-journal init --reconfigure            # reconfigure=True
$ work-journal init --write-default --reconfigure   # argparse SystemExit(2): "not allowed with"
```

`"init"` is in `INTERACTIVE_SUBCOMMANDS` so the wizard's stdin prompts (Plan 02) get interactive logging mode.

## D-13 Drift Gate

The test recurses `Config.model_fields`, descends into nested `BaseModel` sections (`ConfigAdo`, `ConfigClaude`, `ConfigCopilot`, `ConfigJournal`, `ConfigSchedule`, `ConfigCatchup`), and collects the dotted paths of every pydantic-required field. Loader-populated fields (`journal_output_dir_resolved`, `local_tz`) are excluded. The template is loaded via `importlib.resources.files(...).read_text(...)` and parsed by `tomllib.loads(...)`. Any missing path produces an assertion failure listing the offending dotted paths — future schema additions that forget the template update fail at PR time.

Edge case: `claude.sessions_path` / `copilot.sessions_path` have `default=None` so `FieldInfo.is_required()` returns False — the model_validator enforces them conditionally on `enabled=true`. The template ships `enabled=true` defaults so both `sessions_path` entries are present anyway; the drift gate intentionally only covers pydantic-required fields and leaves conditional-required validation out of scope.

## Verification

- `pytest tests/cli/test_init_template_schema_parity.py -x -v` → 1 passed (0.94s)
- `pytest tests/ --co -q` → 332 tests collected (was 331; new +1)
- `python -c "from work_journal.cli import build_parser; build_parser().parse_args(['init'])"` → succeeds
- `python -c "from work_journal.cli import build_parser; build_parser().parse_args(['init','--write-default','--reconfigure'])"` → SystemExit(2) (mutex)
- `python -c "from work_journal.cli import INTERACTIVE_SUBCOMMANDS; assert 'init' in INTERACTIVE_SUBCOMMANDS"` → ok
- `python -c "import importlib.resources, tomllib; t = importlib.resources.files('work_journal.resources.config').joinpath('default.toml.template').read_text('utf-8'); p = tomllib.loads(t); assert p['schema_version']==1"` → ok
- `python -c "from work_journal.cli.init import cmd_init; cmd_init('r')"` → raises NotImplementedError (as designed)
- `ruff check src/work_journal/cli/init.py src/work_journal/resources/config/__init__.py` → All checks passed

Pre-existing ruff warning `UP017` on `src/work_journal/cli/__init__.py:28` (`datetime.timezone.utc` → `datetime.UTC`) is **out of scope** (not in Task 2's diff; unchanged from base). Logged here for awareness, not for fix.

## Plan 02 Hand-off

- `cmd_init` is importable from `work_journal.cli.init` — Plan 02 replaces the body
- `args.write_default` / `args.reconfigure` are forwarded by the dispatch arm — Plan 02 reads them as the wizard's mode selector
- `questionary` is available as a runtime dep — `pip install -e .` will install it on next sync
- `default.toml.template` is reachable via `importlib.resources.files("work_journal.resources.config").joinpath("default.toml.template")` — Plan 02's `--write-default` path emits it verbatim to `%APPDATA%/work-journal/config.toml`

## Deviations from Plan

None — plan executed exactly as written. No Rule 1/2/3 auto-fixes triggered.

## Threat Flags

None — no new network surface, no new auth paths, no new file-system reach beyond what the plan's threat_model already cataloged (T-07-01..03).

## Known Stubs

- `src/work_journal/cli/init.py:cmd_init` raises `NotImplementedError("Plan 02 implements cmd_init")` — intentional handoff to Plan 02. Dispatch wiring is live; calling `work-journal init` will surface NotImplementedError through the central exception handler until Plan 02 lands. Documented in plan output spec; not a real stub-as-bug.

## Self-Check: PASSED

- FOUND: src/work_journal/resources/config/__init__.py
- FOUND: src/work_journal/resources/config/default.toml.template
- FOUND: src/work_journal/cli/init.py
- FOUND: tests/cli/test_init_template_schema_parity.py
- FOUND: commit f940056 (Task 1)
- FOUND: commit b4a6381 (Task 2)
- FOUND: commit c902c07 (Task 3)
