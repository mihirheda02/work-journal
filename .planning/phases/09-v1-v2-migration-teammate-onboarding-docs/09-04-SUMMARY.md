---
phase: 09-v1-v2-migration-teammate-onboarding-docs
plan: 04
subsystem: migrate
tags: [migration, orchestrator, config-splice, mig-02, mig-04, mig-05]
dependency_graph:
  requires: ["09-02", "09-03"]
  provides:
    - "work_journal.migrate.migrate_v1_if_needed(target: Path) -> None"
    - "Config.load() implicit v1->v2 migration pre-check"
  affects: ["downstream phases — config.toml now appears on first v2 subcommand run if v1 signals present"]
tech-stack:
  added: []
  patterns:
    - "module-level mutable flag mutation via imported-module attribute access (`_detect._MIGRATION_ATTEMPTED = True`) — never `from detect import _MIGRATION_ATTEMPTED`"
    - "lazy import inside Config.load() mirroring the existing tzlocal lazy import (monkeypatchability + circular-import safety)"
    - "structlog event taxonomy with verbatim RESEARCH event names (already_v2 / no_v1_signals / completed / partial)"
key-files:
  created:
    - src/work_journal/migrate/orchestrate.py
  modified:
    - src/work_journal/migrate/__init__.py
    - src/work_journal/config.py
    - tests/test_config.py
    - tests/migrate/test_detect.py
    - tests/migrate/test_write.py
    - tests/migrate/test_idempotent.py
    - tests/migrate/test_log.py
decisions:
  - "Mutate `_MIGRATION_ATTEMPTED` via `_detect._MIGRATION_ATTEMPTED = True` (module-attribute path). `from .detect import _MIGRATION_ATTEMPTED` would only rebind a local name and the global flag would never flip."
  - "Lazy `from work_journal.migrate import migrate_v1_if_needed` import lives INSIDE Config.load() (not at config.py top). Matches the existing tzlocal lazy-import pattern and avoids a circular import once cli.init transitively imports config."
  - "On a `partial` outcome AFTER a successful write (only optional fields missing), emit `migrate.partial` with the full common-fields payload plus `remediation='work-journal init --reconfigure'`. The pre-write `partial` (required fields missing) uses `remediation='work-journal init'` per RESEARCH taxonomy."
  - "Tests' `.env` location moved from `fake_home/.env` to `LOCALAPPDATA/work-journal/.env`. Plan 01 stubs assumed `_probe_dotenv` walks `Path.home()`; the probe actually walks cwd / LOCALAPPDATA / cwd-parent (per detect.py docstring + RESEARCH). Aligned tests to the probe contract — did not loosen the probe to match the test."
metrics:
  duration: "~25 min"
  completed: "2026-05-19"
  tasks: 3
  files_created: 1
  files_modified: 7
  commits: 3
---

# Phase 9 Plan 04: migrate_v1_if_needed orchestrator + Config.load splice Summary

`work_journal.migrate.migrate_v1_if_needed(target)` lands as the top-level orchestrator that composes Plan 02's probe surface and Plan 03's emit surface into the user-visible "migration runs implicitly on first v2 subcommand" behavior (MIG-02, MIG-04, MIG-05). Wired into `Config.load()` as a lazy pre-check; all 8 Plan 01 xfail stubs flipped to green real assertions.

## What landed

**`src/work_journal/migrate/orchestrate.py` (~125 LOC)** — the single public entry point:

```python
def migrate_v1_if_needed(target: Path) -> None:
    # Gate 1: in-process flag (no log if already attempted)
    # Gate 2: target.exists() → migrate.already_v2
    # Probe   → not sources.any() → migrate.no_v1_signals
    # Infer   → required fields missing → migrate.partial (pre-write)
    # Write   → exception → migrate.write_failed + re-raise
    # Summary → missing optional fields → migrate.partial (post-write)
    #         → else → migrate.completed
```

Event taxonomy (RESEARCH §"Event taxonomy", verbatim):

| Event                  | Fields                                                                                                                                                            |
|------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `migrate.already_v2`   | `config_path`                                                                                                                                                     |
| `migrate.no_v1_signals`| (none)                                                                                                                                                            |
| `migrate.completed`    | `config_path`, `inferred_from`, `ado_org`, `ado_project`, `ado_user_email`, `claude_enabled`, `copilot_enabled`, `journal_output_dir`, `schedule_time`            |
| `migrate.partial`      | `missing_fields`, `remediation`, optionally the `completed` field set (when partial-after-write)                                                                  |

**`src/work_journal/migrate/__init__.py`** — re-exports `migrate_v1_if_needed`; module docstring updated to point at the orchestrator as the public-API surface.

**`src/work_journal/config.py` `load()`** — 7-line splice between `target = ...` and `if not target.exists():`. Lazy import; one call; no other logic touched.

**`tests/test_config.py`** — 2 new integration tests:

* `test_load_invokes_migration_before_missing_raise` — monkeypatched `fake_migrate` proves the splice runs exactly once with the target path before `ConfigMissing` fires.
* `test_load_skips_real_migration_when_config_exists` — exercises the real orchestrator + `structlog.testing.capture_logs`; asserts exactly one `migrate.already_v2` record (the on-disk gate, not the in-process flag, fired).

**`tests/migrate/test_*.py`** — all 4 files lost their `@pytest.mark.xfail` decorators and were aligned to the probe contract (see Deviations §1).

## Splice diff (config.py)

```diff
     target = path if path is not None else default_config_path()
+    # MIG-02 / MIG-04 / MIG-05: pre-check for v1 install signals before
+    # raising ConfigMissing. Lazy import so a broken migrate package never
+    # breaks Config import for unrelated callers (mirrors the lazy tzlocal
+    # import below). Module-level _MIGRATION_ATTEMPTED flag in
+    # `work_journal.migrate.detect` guarantees exactly one log line per
+    # CLI process even if Config.load() is called repeatedly.
+    from work_journal.migrate import migrate_v1_if_needed
+    migrate_v1_if_needed(target)
     if not target.exists():
         raise ConfigMissing(...)
```

## Test-flip results

| Metric                                | Before (Plan 01) | After (Plan 04) |
|---------------------------------------|------------------|-----------------|
| `@pytest.mark.xfail` markers in `tests/migrate/`   | 8                | 0               |
| `tests/migrate/` passing tests        | 0                | 8               |
| `tests/migrate/` XFAIL                | 4                | 0               |
| `tests/migrate/` XPASS                | 3                | 0               |
| `tests/migrate/` FAILED               | 1                | 0               |
| Full suite (`pytest tests/`)          | n/a              | 394 passed      |

All 8 migration-spec tests now run as green real assertions covering MIG-01..MIG-05.

## Acceptance criteria

### Task 1 — orchestrator
- [x] `src/work_journal/migrate/orchestrate.py` exists.
- [x] `grep -c 'def migrate_v1_if_needed'` → 1.
- [x] `grep -c 'from work_journal.migrate.orchestrate import migrate_v1_if_needed'` in `__init__.py` → 1.
- [x] `_detect._MIGRATION_ATTEMPTED` appears for both read and write.
- [x] All 4 event strings present (`already_v2`, `no_v1_signals`, `completed`, `partial`).
- [x] `python -c "..."` smoke (flag flips on first call) — `ok`.
- [x] Second invocation in same process is a silent no-op — `ok`.

### Task 2 — Config.load splice
- [x] Lazy `from work_journal.migrate import migrate_v1_if_needed` lives INSIDE `load()` (indented).
- [x] `migrate_v1_if_needed(target)` appears exactly once, BEFORE the `if not target.exists():` check.
- [x] Both new integration tests pass.
- [x] Existing `test_load_raises_ConfigMissing_when_no_file` still passes.
- [x] Full suite (excluding migrate) green — 385 pass, 0 fail.

### Task 3 — flip xfail stubs
- [x] Zero `xfail` markers across all 4 `tests/migrate/test_*.py`.
- [x] `pytest tests/migrate` → 8 passed.
- [x] `pytest tests/` → 394 passed.

## Deviations from Plan

### 1. [Rule 1 - Test bug] `.env` fixture location

* **Found during:** Task 3 (flipping xfail stubs).
* **Issue:** Plan 01 stubs wrote `.env` to `fake_home/.env` (Path.home() = `tmp_path`). `_probe_dotenv` searches cwd / `LOCALAPPDATA/work-journal/.env` / cwd-parent — NOT `Path.home()`. So `WORK_JOURNAL_ADO_PROJECT` was never picked up, `ado.project` missing, route to `migrate.partial`, no config written, `test_migrate_writes_loadable_config` fails on `FileNotFoundError`.
* **Fix:** Updated tests to write `.env` to `Path(platformdirs.user_data_dir("work-journal", appauthor=False)) / ".env"` (the LOCALAPPDATA probe path, which `tmp_state_dir` redirects to `tmp_path/appdata`). Aligns tests to the probe contract documented in `detect.py`; does not relax the probe.
* **Files modified:** `tests/migrate/test_detect.py`, `tests/migrate/test_write.py`, `tests/migrate/test_log.py`.
* **Commit:** `533aba0`.

### 2. [Rule 1 - Test bug] `test_migrate_no_v1_signals_is_noop` subprocess overrides

* **Found during:** Task 3.
* **Issue:** Plan 01 stub stripped only env vars + `~/.claude` + `~/.copilot`. The autouse `fake_subprocess` fixture canned-returns success for both `az account show` and `Get-ScheduledTask`, so `sources.any()` was True even on a "clean" install → `migrate.partial` fired (not `migrate.no_v1_signals`).
* **Fix:** Added `monkeypatch.setattr` overrides for `_probe_az_user_email` and `_probe_scheduled_task_time` returning `None` so probe walks empty.
* **File modified:** `tests/migrate/test_detect.py`.
* **Commit:** `533aba0`.

## Authentication gates

None encountered.

## Known Stubs

None. All 4 events emit fully-populated payloads per the RESEARCH taxonomy. Implementation `partial`-after-write path emits both the common-fields block (`config_path`, `inferred_from`, `ado_*`, etc.) AND `missing_fields` + `remediation` — no field is a placeholder.

## Self-Check: PASSED

- [x] `src/work_journal/migrate/orchestrate.py` exists (verified via `git ls-tree`).
- [x] Commit `b43a3f5` (Task 1 — orchestrator) found in `git log`.
- [x] Commit `1a0b1f1` (Task 2 — Config.load splice) found in `git log`.
- [x] Commit `533aba0` (Task 3 — xfail flip) found in `git log`.
- [x] `pytest tests/migrate -v` → 8 passed, 0 xfail, 0 xpass, 0 fail.
- [x] `pytest tests/` → 394 passed.
- [x] `grep -rc 'xfail' tests/migrate/test_*.py` → all zero.
- [x] Splice ordering verified: `migrate_v1_if_needed(target)` precedes `if not target.exists():` in `config.py`.
