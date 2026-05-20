---
phase: 09-v1-v2-migration-teammate-onboarding-docs
plan: 01
subsystem: migration-test-scaffold
tags: [tests, migration, scaffolding, wave-0, xfail-stubs]
dependency_graph:
  requires: []
  provides:
    - "tests/migrate/__init__.py"
    - "tests/migrate/conftest.py"
    - "tests/migrate/test_detect.py"
    - "tests/migrate/test_write.py"
    - "tests/migrate/test_idempotent.py"
    - "tests/migrate/test_log.py"
  affects:
    - "Plans 02-04 land production code into populated test surface"
tech_stack:
  added: []
  patterns:
    - "module-attribute monkeypatch with raising=False (pre-shipped target)"
    - "lazy import inside test body (collection survives missing module)"
    - "structlog.testing.capture_logs() for event-record assertions"
    - "root conftest auto-discovery (no explicit pytest_plugins)"
key_files:
  created:
    - tests/migrate/__init__.py
    - tests/migrate/conftest.py
    - tests/migrate/test_detect.py
    - tests/migrate/test_write.py
    - tests/migrate/test_idempotent.py
    - tests/migrate/test_log.py
  modified: []
decisions:
  - "Followed plan path tests/migrate/ (not tests/unit/migrate/ from PATTERNS.md) — frontmatter files_modified is authoritative."
  - "fake_subprocess returns non-zero by default (unknown argv) so probes treat as 'signal not present' — matches RESEARCH probe semantics."
  - "Every test lazy-imports work_journal.migrate.* inside the test body; no module-top import; xfail raises=(ImportError, AssertionError, ModuleNotFoundError) tolerates Wave 0 + Plans 02-04 transition."
metrics:
  duration_minutes: 8
  completed_date: 2026-05-19
  tasks_completed: 2
  files_created: 6
  files_modified: 0
requirements_completed: [MIG-01, MIG-02, MIG-03, MIG-04, MIG-05]
---

# Phase 9 Plan 01: Migration Test Scaffolding Summary

Wave-0 test surface for the v1→v2 migration package: 5 shared fixtures + 8 xfail stubs spanning MIG-01..MIG-05, so Plans 02-04 land production code into an existing test target rather than inventing fixtures ad-hoc.

## What Shipped

### Task 1 — `tests/migrate/conftest.py` + `__init__.py` (commit `1f4c7e3`)

Five fixtures, all using module-attribute monkeypatch with `raising=False` so collection succeeds before `work_journal.migrate.*` exists:

| Fixture | Seam | Purpose |
|---------|------|---------|
| `fake_v1_state_json` | `platformdirs.user_data_dir` (via `tmp_state_dir`) | Pre-writes minimal v1 `state.json` so MIG-01 signal-detection probe finds the v1-install marker. |
| `fake_home` | `pathlib.Path.home` | Redirects `~` to `tmp_path`, pre-creates `.claude/projects` + `.copilot/session-state` (tests `rmtree` to flip to disabled). |
| `fake_subprocess` | `work_journal.migrate.detect.subprocess.run` (raising=False) | Dispatcher: `az account ...` → `foo@microsoft.com`; `powershell.exe ... Get-ScheduledTask ...` → ISO StartBoundary; unknown argv → returncode=1. Returns call-log dict for assertion. |
| `reset_migration_flag` (autouse) | `work_journal.migrate.detect._MIGRATION_ATTEMPTED` (raising=False) | Resets module-level guard between tests; autouse so every test starts clean. |
| `fake_v1_env_ado_org` | env var `WORK_JOURNAL_ADO_ORG=msazure` | Supplies the only v1 env var (`ado.org` inference source-of-truth). |

Root `tests/conftest.py` auto-discovered (no `pytest_plugins` declaration) — `tmp_state_dir`, `fake_onedrive`, `seed_config` are available transitively.

### Task 2 — Four xfail test files, 8 stubs (commit `5fa8988`)

| File | Stub | Requirement(s) |
|------|------|----------------|
| `test_detect.py` | `test_migrate_no_v1_signals_is_noop` | MIG-04 (clean teammate install path) |
| `test_detect.py` | `test_migrate_completed_all_signals` | MIG-01, MIG-02 (full inference happy path; `inferred_from` ≥ 7 signals) |
| `test_detect.py` | `test_migrate_partial_missing_ado_project` | MIG-04 (partial path → `migrate.partial` with `remediation == "work-journal init"`) |
| `test_write.py` | `test_migrate_writes_loadable_config` | MIG-01, MIG-02 (round-trip + Pitfall 4 literal `${OneDriveCommercial}` template) |
| `test_write.py` | `test_migrate_does_not_touch_state_json` | MIG-03 (bit-identical bytes + mtime_ns enforcement) |
| `test_idempotent.py` | `test_migrate_already_v2_is_noop` | MIG-02 (re-run with v2 config present → `migrate.already_v2`) |
| `test_log.py` | `test_migrate_log_line_field_completeness` | MIG-05 (9 mandatory fields on `migrate.completed`) |
| `test_log.py` | `test_migrate_one_log_per_process` | MIG-05 (`_MIGRATION_ATTEMPTED` short-circuits second call) |

All eight stubs decorated `@pytest.mark.xfail(strict=False, raises=(ImportError, AssertionError, ModuleNotFoundError))`. `strict=False` tolerates Plans 02-04 flipping XFAIL → XPASS without test-file edits.

## Verification

- `pytest tests/migrate -x --tb=short -rxX` → `8 xfailed in 0.48s` (exit 0).
- `pytest tests/ -x --tb=line -q` → `384 passed, 8 xfailed` (no regressions in any other module).

## Deviations from Plan

None. Plan executed exactly as written, with one minor scope note:

- The plan body refers to `tests/migrate/` while PATTERNS.md uses `tests/unit/migrate/`. Frontmatter `files_modified` is authoritative — followed `tests/migrate/`.

## Known Stubs

The eight test stubs are intentional xfail Wave-0 scaffolding — they describe the test contract that Plans 02-04 must satisfy. Each stub is documented above with its target requirement and the plan that will flip it to XPASS. No production-code stubs in this plan.

## Threat Flags

None. This plan adds tests only — no new network endpoints, auth paths, file access patterns outside `tmp_path`, or trust-boundary changes. Threat register T-09-01 / T-09-02 / T-09-03 from the plan are already mitigated by fixture design (monkeypatch-based env+fs+subprocess isolation; `reset_migration_flag` autouse; synthetic values only).

## Self-Check: PASSED

- `tests/migrate/__init__.py` — FOUND
- `tests/migrate/conftest.py` — FOUND
- `tests/migrate/test_detect.py` — FOUND
- `tests/migrate/test_write.py` — FOUND
- `tests/migrate/test_idempotent.py` — FOUND
- `tests/migrate/test_log.py` — FOUND
- commit `1f4c7e3` — FOUND on `worktree-agent-aeb1ac47aa2365ad1`
- commit `5fa8988` — FOUND on `worktree-agent-aeb1ac47aa2365ad1`
