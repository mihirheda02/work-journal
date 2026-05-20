---
phase: 06-wheel-portable-config-foundation
plan: 05
subsystem: cli
tags: [cli, doctor, config, effective-config, wave-4]
requires:
  - Config.load() / nested pydantic schema (Plan 06-02)
  - CLI rewire + ConfigError swallow removal (Plan 06-04)
  - Existing _check helper + cmd_doctor scaffolding
provides:
  - _format_effective_config(cfg) → TOML-shaped string of resolved config
  - _check_journal_output_dir / _check_claude_sessions_path / _check_copilot_sessions_path
  - _check_timezone / _check_ado_probe (connectionData reuse from bootstrap.py)
  - effective_config inline as a doctor check result
affects:
  - User-facing doctor output now surfaces full resolved config (SC #3)
tech_stack:
  added: []
  patterns:
    - Hand-rendered TOML output (no tomli_w) preserves "no extra deps" stance
    - Stubbed httpx.get pattern for ADO probe testing (mirrors bootstrap test)
key_files:
  created:
    - tests/cli/test_doctor_effective_config.py
  modified:
    - src/work_journal/cli/doctor.py
    - tests/test_cli.py (3 pre-existing tests: stub new ADO probe)
decisions:
  - D-13 implemented: TOML-shaped block, no redaction, per-field validations
  - Effective-config rendered as a check entry (printed inline with status list)
  - ADO probe reuses bootstrap.py URL template (api-version=7.1-preview.1)
  - sessions_path resolution uses cfg.<source>.sessions_path; disabled returns
    literal "disabled" so doctor output is grep-friendly
requirements: [CFG-04]
metrics:
  duration_minutes: 15
  tasks_completed: 1
  files_created: 1
  files_modified: 2
  tests_added: 16
  tests_total: 331
  completed: 2026-05-18
---

# Phase 6 Plan 5: Doctor Effective-Config + Per-Field Validations Summary

Extended `work-journal doctor` so it prints the resolved effective config as a
TOML-shaped block (D-13) and validates each path independently. The new helpers
(`_format_effective_config`, `_check_journal_output_dir`,
`_check_claude_sessions_path`, `_check_copilot_sessions_path`, `_check_timezone`,
`_check_ado_probe`) all consume the loaded `Config` instance — there are zero
new `os.getcwd` / `Path.cwd` sites and no new imports beyond stdlib + `httpx`
(reused). Per CONTEXT §code_context the implementation hand-renders TOML rather
than pulling in `tomli_w`; per D-13 no field is redacted (config has no secrets —
auth is the `az` CLI shell-out and `ado.user_email` is the user's own work email).

## What Shipped

### `src/work_journal/cli/doctor.py`

- New module-level constants `ADO_PROBE_URL_TEMPLATE` / `ADO_PROBE_TIMEOUT_SEC`
  mirroring the bootstrap probe shape.
- `_check_journal_output_dir(cfg)` — raises `RuntimeError` if
  `cfg.journal_output_dir_resolved` doesn't exist or is not writable
  (`os.access(..., os.W_OK)`); returns `"writable: {path}"` on success.
- `_check_claude_sessions_path(cfg)` — returns the literal `"disabled"` when
  `cfg.claude.enabled is False`; raises when enabled and the path is missing;
  returns `"exists: {path}"` on success.
- `_check_copilot_sessions_path(cfg)` — symmetric.
- `_check_timezone(cfg)` — returns the IANA name (`str(cfg.local_tz)`). The
  loader has already validated this at `Config.load()` time so this is a sanity
  surface, not a re-validator.
- `_check_ado_probe(cfg)` — `httpx.get` against
  `https://dev.azure.com/{org}/_apis/connectionData?api-version=7.1-preview.1`
  with the current `az`-borrowed ADO token; returns `"connectionData OK"` on
  2xx, propagates `httpx.HTTPError` otherwise (caught by `_check`).
- `_format_effective_config(cfg)` — hand-rendered TOML string. Sections in
  order: `schema_version`, `[ado]`, `[claude]`, `[copilot]`, `[journal]`
  (including a `# resolved: ...` comment for the post-`${VAR}`-expansion path),
  `[schedule]`, `[catchup]`. Booleans lowercased (`true`/`false`). Backslashes
  in paths normalized to forward slashes for Windows readability.
- All five new checks + the effective-config block wired into `cmd_doctor`'s
  `results` list. The effective-config entry uses
  `lambda: "\n" + _format_effective_config(cfg)` so the multi-line block prints
  inline below its check name.

### `tests/cli/test_doctor_effective_config.py` (new — 16 tests)

| Test | Asserts |
|------|---------|
| `test_format_effective_config_contains_section_headers` | All six TOML section headers + `schema_version = 1` present |
| `test_format_effective_config_no_redaction` | No `***` / `redacted` markers; `user_email` surfaced verbatim (D-13) |
| `test_format_effective_config_emits_lowercase_bools` | `enabled = true` / `enabled = false` (never `True`/`False`) |
| `test_check_journal_output_dir_ok` | Writable path → returns `"writable: ..."` |
| `test_check_journal_output_dir_missing_raises` | Missing path → `RuntimeError` naming `journal.output_dir` |
| `test_check_claude_sessions_path_disabled_returns_disabled` | Literal `"disabled"` |
| `test_check_claude_sessions_path_enabled_ok` | Existing path passes |
| `test_check_claude_sessions_path_enabled_missing_raises` | Missing path → `RuntimeError` naming claude |
| `test_check_copilot_sessions_path_disabled_returns_disabled` | Literal `"disabled"` |
| `test_check_copilot_sessions_path_enabled_missing_raises` | Missing path → `RuntimeError` naming copilot |
| `test_check_ado_probe_ok` | Stubbed 2xx response → `"connectionData OK"` |
| `test_check_ado_probe_http_error_raises` | `httpx.HTTPError` propagates |
| `test_doctor_prints_effective_config_block` | End-to-end stdout contains `schema_version = 1` + `[ado]` + `[journal]` |
| `test_doctor_reports_missing_output_dir` | Missing output dir → rc != 0 + path/field in output |
| `test_doctor_skips_disabled_source_path_check` | Output contains literal `"disabled"` |
| `test_doctor_reports_enabled_source_with_missing_path` | rc != 0 + ✗ marker + `"claude"` in output |

All tests run in-process via `cmd_doctor(run_id=...)` with `stub_probes` fixture
that stubs `auth.get_token`, `state.load`, `_check_copilot_cli`, `_check_onedrive`,
and `httpx.get` — sidesteps the same `pyyaml` AppData footgun documented in
Plan 06-04 (subprocess `APPDATA` redirect breaks the user's
`%APPDATA%/Python/.../site-packages`).

### `tests/test_cli.py` (3 tests updated)

Pre-existing tests `test_doctor_health_report_exit_codes`, `test_doctor_json_output`,
and `test_doctor_local_tz_check_ok` each gained a `monkeypatch.setattr` for
`work_journal.cli.doctor.httpx.get` returning a MagicMock with a no-op
`raise_for_status`. Without this stub the new `_check_ado_probe` would attempt
a real network call and fail, dragging the doctor exit code to 1.

## Tests

- `pytest tests/cli/test_doctor_effective_config.py -x -v` → **16 passed**
- `pytest -x` full suite → **331 passed, 1 unrelated structlog warning**

## Deviations from Plan

**1. [Rule 3 — Blocking issue] Three pre-existing doctor tests broke**

- **Found during:** Task 1 GREEN verification (`pytest -x`)
- **Issue:** `test_doctor_health_report_exit_codes`, `test_doctor_json_output`,
  `test_doctor_local_tz_check_ok` all asserted `rc == 0` (healthy). My new
  `_check_ado_probe` makes an `httpx.get` call by default; without a stub the
  probe raised, dragging the doctor exit code to 1.
- **Fix:** Added a `monkeypatch.setattr("work_journal.cli.doctor.httpx.get", ...)`
  returning a MagicMock with no-op `raise_for_status` to each of the three
  tests. Same in-module attribute-lookup pattern used in `bootstrap` tests.
- **Files modified:** `tests/test_cli.py`
- **Commit:** `e20aeb2` (GREEN)

## Verification

- `grep "_format_effective_config" src/work_journal/cli/doctor.py` → present
- `grep "_check_journal_output_dir\|_check_claude_sessions_path\|_check_copilot_sessions_path\|_check_ado_probe" src/work_journal/cli/doctor.py` → all four present
- `grep "tomli_w\|tomli " src/work_journal/cli/doctor.py` → empty (no extra deps)
- `grep "redacted\|\\*\\*\\*" src/work_journal/cli/doctor.py` → empty (D-13 no-redaction)
- Targeted suite green: 16/16
- Full suite green: 331/331

## Commits

| Commit  | Type | Message                                                                       |
| ------- | ---- | ----------------------------------------------------------------------------- |
| 50b5bb9 | test | test(06-05): add failing tests for doctor effective-config + per-field validations (RED) |
| e20aeb2 | feat | feat(06-05): add effective-config block + per-field validations to doctor (GREEN) |

## TDD Gate Compliance

- **RED:** `50b5bb9` — collection ImportError (`cannot import name '_format_effective_config'`) — symbols didn't exist yet. No spurious passes.
- **GREEN:** `e20aeb2` — full implementation of helpers + wiring + pre-existing test fixes. All 16 new tests pass; 331 / 331 full suite pass.
- **REFACTOR:** None needed; the hand-rendered TOML output is already minimal.

## Self-Check: PASSED

- FOUND: `src/work_journal/cli/doctor.py` (modified — 5 helpers + effective-config block)
- FOUND: `tests/cli/test_doctor_effective_config.py` (created — 16 tests)
- FOUND: `tests/test_cli.py` (modified — 3 tests stub new ADO probe)
- FOUND commit: `50b5bb9` (RED)
- FOUND commit: `e20aeb2` (GREEN)
- Full pytest suite: 331 / 331 passing (1 unrelated structlog UserWarning)
- All four grep regression gates: PASS
