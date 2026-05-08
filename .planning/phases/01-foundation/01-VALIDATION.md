---
phase: 1
slug: foundation
status: finalized
nyquist_compliant: true
wave_0_complete: false
created: 2026-05-07
updated: 2026-05-08
---

# Phase 1 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.
> Source: `01-RESEARCH.md` § Validation Architecture.
> Updated by `/gsd-plan-phase 1`: dropped Plan 08 (Task Scheduler XML — deferred to Phase 5 per CONTEXT.md and RESEARCH §7); DEPLOY-01 is satisfied by Plan 01 (`pyproject.toml` + console-script entry).

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest 8.x + respx (httpx mocking) |
| **Config file** | `pyproject.toml` `[tool.pytest.ini_options]` (Plan 01) |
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

> One row per anticipated task. Updated to match the 7-plan structure produced by the planner.

| Task ID | Plan | Wave | Requirement | Test Type | Automated Command | Status |
|---------|------|------|-------------|-----------|-------------------|--------|
| 1-01-01 | 01 | 0 | DEPLOY-01 | meta | `uv sync --dev && uv pip install -e .` resolves | ⬜ pending |
| 1-01-02 | 01 | 0 | — | unit | `uv run python -c "from work_journal.exceptions import AuthExpired, StateSchemaMismatch, OneDriveOffline, SummarizerUnavailable"` | ⬜ pending |
| 1-01-03 | 01 | 0 | — | unit | `uv run pytest --collect-only` returns 7 placeholder tests | ⬜ pending |
| 1-02-01 | 02 | 1 | AUTH-05 | unit | `uv run python -c "from work_journal.auth.scopes import ADO_RESOURCE_APP_ID; assert ADO_RESOURCE_APP_ID == '499b84ac-1321-427f-aa17-267ca6975798'"` | ⬜ pending |
| 1-02-02 | 02 | 1 | AUTH-01,02,03,04,05 | unit | `uv run pytest tests/test_auth.py -v` (all 11 tests green: device-code init, silent refresh both scopes, BOTH AuthExpired paths, DPAPI cache wiring) | ⬜ pending |
| 1-03-01 | 03 | 1 | JOUR-06 | unit | `uv run pytest tests/test_journal.py -k onedrive -v` (resolves from env, raises when unset, raises when path missing, monthly format) | ⬜ pending |
| 1-03-02 | 03 | 1 | JOUR-01,02,03,04,05 | unit | `uv run pytest tests/test_journal.py -v` (atomic temp+replace, idempotent, kill-mid-write fault injection, UTF-8 no-BOM LF, FilesOnDemand errno-22 retry, line-anchored idempotency) | ⬜ pending |
| 1-04-01 | 04 | 1 | STATE-01,02,03,06,07,08 | unit | `uv run pytest tests/test_state.py -v` (atomic state.json, kill-mid-write, default watermarks, schema_version mismatch, UTC roundtrip, processed_session_ids cap, %LOCALAPPDATA% only) | ⬜ pending |
| 1-04-02 | 04 | 1 | STATE-06,07 | unit | `uv run pytest tests/test_timewindow.py -v` (UTC enforcement, 7-day clamp, partition_by_local_day, DST spring-forward + fall-back) | ⬜ pending |
| 1-07-01 | 07 | 1 | OBS-01,02 | unit | `uv run pytest tests/test_logging.py -v` (TimedRotatingFileHandler config, dual sinks, redact processor, end-to-end token redaction) | ⬜ pending |
| 1-05-01 | 05 | 2 | NOTIF-01,02,03 | unit | `uv run pytest tests/test_notify.py -v` (Teams send, chatId cache, cascade semantics, rung 4 silent, eventcreate args, sanitize, heartbeat fresh/stale/never-run) | ⬜ pending |
| 1-06-01 | 06 | 2 | CLI-01,02; NOTIF-03/D-07 | unit + smoke | `uv run pytest tests/test_cli.py -v && uv run work-journal --version` | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements (covered by Plan 01)

- [ ] `pyproject.toml` — declare deps (msal, msal-extensions, httpx, tenacity, structlog, platformdirs, pydantic) + `[tool.pytest.ini_options]` + `[project.scripts] work-journal = "work_journal.cli:main"`
- [ ] `tests/conftest.py` — fixtures: `tmp_state_dir` (monkeypatched platformdirs), `frozen_clock`, `fake_onedrive`
- [ ] `tests/__init__.py` — empty marker
- [ ] `tests/test_auth.py`, `tests/test_journal.py`, `tests/test_state.py`, `tests/test_notify.py`, `tests/test_cli.py`, `tests/test_logging.py`, `tests/test_timewindow.py` — placeholder stubs (Plan 01); replaced with real tests in their owning plans
- [ ] `src/work_journal/__init__.py`, `src/work_journal/exceptions.py`, `src/work_journal/config.py`
- [ ] `uv venv` + `uv pip install -e .[dev]` — env bootstrap

---

## Plan -> Wave -> Dependencies

```
Wave 0:  01 (scaffold)
Wave 1:  02 (auth)  03 (journal)  04 (state+timewindow)  07 (logging)
Wave 2:  05 (notify ladder; needs 02, 03, 04, 07)
         06 (CLI; needs 02, 03, 04, 05, 07)
```

DEPLOY-01 (pip install -e .) is satisfied at packaging level by Plan 01. Task Scheduler registration (DEPLOY-02/03) ships in Phase 5 per CONTEXT.md `<deferred>` block and RESEARCH §7.

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| End-to-end Entra device-code flow on real tenant | AUTH-01 | Cannot mock Microsoft browser login | After Plan 06 ships: run `work-journal bootstrap` interactively, complete device-code in browser, confirm `state.json` shows `notes_to_self_chat_id` populated and Graph + ADO scopes both acquirable via `acquire_token_silent` on a fresh process |
| Real OneDrive write succeeds and survives sync | JOUR-01..06 | OneDrive client behavior cannot be fully mocked | Manually call `journal.append_day` against `<%OneDriveCommercial%>/work-journal/2026/05.md` from a Python repl after bootstrap; force OneDrive sync; confirm no conflict file appears |
| Teams Notes-to-Self notification arrives | NOTIF-01 | Graph chat send to self requires real account | Run `work-journal doctor --test-notify` after bootstrap; confirm test message appears in Teams "Chat with self" |
| Windows Event Log entry created | NOTIF-03 | Requires inspecting Event Viewer | Run `work-journal heartbeat` with state.last_successful_run_utc set to >7d ago; open Event Viewer -> Windows Logs -> Application -> filter Source=WorkJournal; confirm ERROR entry with ID 1000 |

---

## Validation Sign-Off

- [ ] All tasks have `<automated>` verify or Wave 0 dependencies — yes (every task in plans 01-07 has an `<automated>` block)
- [ ] Sampling continuity: no 3 consecutive tasks without automated verify — yes
- [ ] Wave 0 covers all MISSING references — yes (Plan 01 creates the test stub files; downstream plans replace them)
- [ ] No watch-mode flags — confirmed
- [ ] Feedback latency < 10s — pytest collection + 5 unit tests average ~5s
- [x] `nyquist_compliant: true` set in frontmatter

**Approval:** finalized by `/gsd-plan-phase 1`
