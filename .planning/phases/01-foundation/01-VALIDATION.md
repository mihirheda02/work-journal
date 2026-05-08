---
phase: 1
slug: foundation
status: draft
nyquist_compliant: false
wave_0_complete: false
created: 2026-05-07
---

# Phase 1 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.
> Source: `01-RESEARCH.md` § Validation Architecture.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest 8.x + respx (httpx mocking) |
| **Config file** | `pyproject.toml` `[tool.pytest.ini_options]` (Wave 0 installs) |
| **Quick run command** | `uv run pytest -x -q` |
| **Full suite command** | `uv run pytest --tb=short` |
| **Estimated runtime** | ~5 seconds (all unit; integration markers off by default) |

---

## Sampling Rate

- **After every task commit:** Run `uv run pytest -x -q`
- **After every plan wave:** Run `uv run pytest --tb=short`
- **Before `/gsd-verify-work`:** Full suite must be green
- **Max feedback latency:** 10 seconds

---

## Per-Task Verification Map

> One row per anticipated task. Filled by planner; status updated during execution.

| Task ID | Plan | Wave | Requirement | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|-----------|-------------------|-------------|--------|
| 1-01-01 | 01 | 0 | — | meta | `uv run pytest --collect-only` | ❌ W0 | ⬜ pending |
| 1-02-01 | 02 | 1 | AUTH-01 | unit | `uv run pytest tests/test_auth.py::test_device_code_initiation` | ❌ W0 | ⬜ pending |
| 1-02-02 | 02 | 1 | AUTH-02 | unit | `uv run pytest tests/test_auth.py::test_silent_refresh_graph_scope` | ❌ W0 | ⬜ pending |
| 1-02-03 | 02 | 1 | AUTH-02 | unit | `uv run pytest tests/test_auth.py::test_silent_refresh_ado_scope` | ❌ W0 | ⬜ pending |
| 1-02-04 | 02 | 1 | AUTH-03 | unit | `uv run pytest tests/test_auth.py::test_dpapi_cache_roundtrip` | ❌ W0 | ⬜ pending |
| 1-02-05 | 02 | 1 | AUTH-04 | unit | `uv run pytest tests/test_auth.py::test_msal_ui_required_triggers_notify` | ❌ W0 | ⬜ pending |
| 1-02-06 | 02 | 1 | AUTH-05 | unit | `uv run pytest tests/test_auth.py::test_acquire_token_silent_for_each_scope` | ❌ W0 | ⬜ pending |
| 1-03-01 | 03 | 1 | JOUR-01 | unit | `uv run pytest tests/test_journal.py::test_atomic_write_temp_then_replace` | ❌ W0 | ⬜ pending |
| 1-03-02 | 03 | 1 | JOUR-02 | unit | `uv run pytest tests/test_journal.py::test_idempotent_append_same_date` | ❌ W0 | ⬜ pending |
| 1-03-03 | 03 | 1 | JOUR-03 | unit | `uv run pytest tests/test_journal.py::test_kill_mid_write_no_partial` | ❌ W0 | ⬜ pending |
| 1-03-04 | 03 | 1 | JOUR-04 | unit | `uv run pytest tests/test_journal.py::test_monthly_filename_format` | ❌ W0 | ⬜ pending |
| 1-03-05 | 03 | 1 | JOUR-05 | unit | `uv run pytest tests/test_journal.py::test_utf8_no_bom_lf_endings` | ❌ W0 | ⬜ pending |
| 1-03-06 | 03 | 1 | JOUR-06 | unit | `uv run pytest tests/test_journal.py::test_onedrive_placeholder_handled` | ❌ W0 | ⬜ pending |
| 1-04-01 | 04 | 1 | STATE-01 | unit | `uv run pytest tests/test_state.py::test_atomic_write_state_json` | ❌ W0 | ⬜ pending |
| 1-04-02 | 04 | 1 | STATE-02 | unit | `uv run pytest tests/test_state.py::test_per_source_watermarks` | ❌ W0 | ⬜ pending |
| 1-04-03 | 04 | 1 | STATE-03 | unit | `uv run pytest tests/test_state.py::test_last_successful_run_field` | ❌ W0 | ⬜ pending |
| 1-04-04 | 04 | 1 | STATE-06 | unit | `uv run pytest tests/test_state.py::test_processed_session_ids_capped` | ❌ W0 | ⬜ pending |
| 1-04-05 | 04 | 1 | STATE-07 | unit | `uv run pytest tests/test_state.py::test_kill_mid_write_no_partial_state` | ❌ W0 | ⬜ pending |
| 1-04-06 | 04 | 1 | STATE-08 | unit | `uv run pytest tests/test_state.py::test_schema_version_load` | ❌ W0 | ⬜ pending |
| 1-05-01 | 05 | 2 | NOTIF-01 | unit | `uv run pytest tests/test_notify.py::test_rung1_teams_notes_to_self_send` | ❌ W0 | ⬜ pending |
| 1-05-02 | 05 | 2 | NOTIF-02 | unit | `uv run pytest tests/test_notify.py::test_rung_cascade_on_failure` | ❌ W0 | ⬜ pending |
| 1-05-03 | 05 | 2 | NOTIF-03 | unit | `uv run pytest tests/test_notify.py::test_rung4_never_raises` | ❌ W0 | ⬜ pending |
| 1-06-01 | 06 | 2 | CLI-01 | unit | `uv run pytest tests/test_cli.py::test_bootstrap_command_dispatch` | ❌ W0 | ⬜ pending |
| 1-06-02 | 06 | 2 | CLI-02 | unit | `uv run pytest tests/test_cli.py::test_doctor_health_report_exit_codes` | ❌ W0 | ⬜ pending |
| 1-07-01 | 07 | 2 | OBS-01 | unit | `uv run pytest tests/test_logging.py::test_structlog_json_renderer` | ❌ W0 | ⬜ pending |
| 1-07-02 | 07 | 2 | OBS-02 | unit | `uv run pytest tests/test_logging.py::test_rotating_file_handler_path` | ❌ W0 | ⬜ pending |
| 1-08-01 | 08 | 3 | DEPLOY-01 | unit | `uv run pytest tests/test_scheduler.py::test_task_xml_generation` | ❌ W0 | ⬜ pending |
| 1-08-02 | 08 | 3 | DEPLOY-01 | manual | manual: `schtasks /Query /TN "WorkJournal Daily"` after `bootstrap` | N/A | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

> Planner refines task IDs and may split/merge plans. The mapping above is the validation contract; the planner MUST keep at least one automated verify per requirement, and may add more.

---

## Wave 0 Requirements

- [ ] `pyproject.toml` — declare deps (msal, msal-extensions, httpx, tenacity, structlog, platformdirs) + `[tool.pytest.ini_options]` (testpaths=tests, addopts=-ra)
- [ ] `tests/conftest.py` — shared fixtures: `tmp_state_dir` (monkeypatched platformdirs), `mock_token_cache`, `mock_httpx` (respx), `frozen_clock`
- [ ] `tests/__init__.py` — empty marker
- [ ] `tests/test_auth.py` — stubs for AUTH-01..05
- [ ] `tests/test_journal.py` — stubs for JOUR-01..06
- [ ] `tests/test_state.py` — stubs for STATE-01..08 (subset in this phase)
- [ ] `tests/test_notify.py` — stubs for NOTIF-01..03
- [ ] `tests/test_cli.py` — stubs for CLI-01..02
- [ ] `tests/test_logging.py` — stubs for OBS-01..02
- [ ] `tests/test_scheduler.py` — stubs for DEPLOY-01
- [ ] `uv venv` + `uv pip install -e .[dev]` — env bootstrap

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| End-to-end Entra device-code flow on real tenant | AUTH-01 | Cannot mock real Microsoft login UX | Run `work-journal bootstrap` interactively, complete device-code in browser, confirm `state.json` shows `last_bootstrap` populated and Graph + ADO scopes both acquirable via `acquire_token_silent` on a fresh process |
| Real OneDrive write succeeds and survives sync | JOUR-04 | OneDrive client behavior cannot be fully mocked | Run `work-journal run --dry-run` after bootstrap; confirm `<OneDrive>/work-journal/2026/05.md` exists with `## 2026-05-07` header; force OneDrive sync and confirm no conflict file appears |
| Teams Notes-to-Self notification arrives | NOTIF-01 | Graph chat send to self requires real account | Run `python -c "from work_journal.notify import notify; notify('test failure')"` after bootstrap; confirm message appears in Teams "Chat with self" |
| Task Scheduler registration + wake-from-sleep | DEPLOY-01 | Requires Task Scheduler subsystem + sleep cycle | Run `work-journal bootstrap`; confirm `schtasks /Query /TN "WorkJournal Daily"` shows the task; sleep machine past 17:30, wake after, confirm catch-up run executed |

---

## Validation Sign-Off

- [ ] All tasks have `<automated>` verify or Wave 0 dependencies
- [ ] Sampling continuity: no 3 consecutive tasks without automated verify
- [ ] Wave 0 covers all MISSING references
- [ ] No watch-mode flags
- [ ] Feedback latency < 10s
- [ ] `nyquist_compliant: true` set in frontmatter (set after planner finalizes task IDs)

**Approval:** pending
