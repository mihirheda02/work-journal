---
phase: 01-foundation
verified: 2026-05-07T20:50:00Z
status: human_needed
score: 5/5 success criteria verified (programmatic); 25/25 requirements covered with code+tests
overrides_applied: 0
test_results:
  total: 89
  passed: 89
  failed: 0
  command: "uv run pytest -q"
human_verification:
  - test: "Real Entra device-code bootstrap end-to-end on the laptop"
    expected: "`uv run work-journal bootstrap` opens device-code URL, accepts user, persists DPAPI-encrypted token cache to %LOCALAPPDATA%/work-journal/token_cache.bin, validates GET /me + ADO connectionData, caches Notes-to-Self chatId in state.json. Subsequent `work-journal doctor` reports HEALTHY without any prompt."
    why_human: "Real MSAL device-code + DPAPI cache + Conditional Access cannot be exercised by mocks; only a real M365 + ADO-org bootstrap proves SC-1 end-to-end."
  - test: "Silent refresh from non-interactive context (Task Scheduler equivalent)"
    expected: "After bootstrap, run `work-journal doctor` from a fresh shell (no MSAL UI). token_cache check passes (Graph + ADO both silent-acquirable) without prompts."
    why_human: "Verifies SC-1 'silent refresh works for both Graph and ADO scopes from non-interactive context' against real Entra."
  - test: "doctor --test-notify posts a real Teams Notes-to-Self message"
    expected: "`uv run work-journal doctor --test-notify` produces a message visible in Teams Chat with self."
    why_human: "Real Graph POST /chats/{id}/messages cannot be mocked; verifies NOTIF-01 against real tenant."
  - test: "Atomic write under real OneDrive sync"
    expected: "Trigger an `append_day` write into the real %OneDriveCommercial%/work-journal/2026/05.md folder; verify file appears, syncs, no .tmp.{pid} leftovers, no partial corruption when re-run mid-sync."
    why_human: "Files-On-Demand hydration / sync race behavior (JOUR-03/06) cannot be reproduced in tmp_path; only real OneDrive client interaction validates SC-3 in production."
  - test: "Failure-notify ladder smoke against real Event Log"
    expected: "Manually raise an exception in a wrapper that calls `notify_failure` with rungs 1-2 forced to fail; verify Windows Application Event Log contains a `WorkJournal` ERROR entry with id 1000."
    why_human: "eventcreate.exe behavior on a fresh machine (auto-registering source `WorkJournal`) is environment-specific; SC-4 requires the rung to fire on a real Windows event log, not a captured fake_run."
  - test: "Heartbeat task fires under Task Scheduler"
    expected: "Schedule `work-journal heartbeat` weekly; with `last_successful_run_utc` artificially set >7 days old, confirm Task Scheduler 'Last Run Result' surfaces non-zero (3) and Event Log has a heartbeat ERROR entry."
    why_human: "Task Scheduler integration (NOTIF-03 / D-07) is OS-level and cannot be auto-tested."
---

# Phase 1: Foundation Verification Report

**Phase Goal:** Trust primitives — Entra auth (DPAPI cache + dual-scope silent refresh), atomic OneDrive markdown writer, atomic state.json (pydantic v2 + watermarks), 4-rung failure-notify ladder, structlog dual-sink, and the work-journal CLI surface.

**Verified:** 2026-05-07T20:50:00Z
**Status:** human_needed
**Re-verification:** No — initial verification

## Goal Achievement

### Observable Truths (ROADMAP Success Criteria)

| # | Truth (SC) | Status | Evidence |
|---|------------|--------|----------|
| 1 | `work-journal bootstrap` completes Entra device-code once; subsequent silent refresh works for both Graph and ADO scopes from non-interactive context | ✓ VERIFIED (programmatic) — needs human smoke | `src/work_journal/cli/bootstrap.py:23-98` performs device-code → silent ADO acquire → Graph + ADO probes → chatId cache. `src/work_journal/auth/msal_client.py:42-69` builds PCA with DPAPI cache and supports silent refresh. Tests: `tests/test_auth.py:54-81` (silent refresh both scopes), `tests/test_cli.py:74-115` (bootstrap dispatch end-to-end mocked). Real Entra round-trip is human-only (listed). |
| 2 | `work-journal doctor` produces a health report covering token cache, OneDrive path, Copilot CLI | ✓ VERIFIED | `src/work_journal/cli/doctor.py:31-131` runs 5 checks (token_cache, onedrive, copilot_cli, state, last_run_age), supports `--json`. Tests: `tests/test_cli.py:142-239` (healthy/unhealthy/json/D-06 distinction). |
| 3 | `<OneDrive>/work-journal/YYYY/MM.md` write is atomic, idempotent, partial-write-safe | ✓ VERIFIED | `src/work_journal/journal/writer.py:57-95` uses per-month msvcrt lock, line-anchored idempotency check, write-to-`.tmp.{pid}` + fsync + os.replace; `src/work_journal/journal/onedrive.py:52-62` enforces YYYY/MM.md layout. Tests: `tests/test_journal.py:56-164` cover atomic write, idempotency, kill-mid-write, UTF-8 no BOM, FilesOnDemand errno-22 retry, line-anchored false-positive. |
| 4 | Failure-notify ladder fires Teams → OneDrive FAILURE-*.md → Event Log → local log, with each rung independently verifiable | ✓ VERIFIED | `src/work_journal/notify/ladder.py:20-73` cascades 4 rungs; rungs separated into `teams.py`, `onedrive_failure.py`, `event_log.py`, with sanitize util. Tests: `tests/test_notify.py:45-202` cover Teams send, chatId cache, AuthExpired fast-path, cascade short-circuit, full cascade to local log, rung-4 never-raises, OneDrive atomic+sanitized, eventcreate.exe args. |
| 5 | state.json writes are atomic, encode per-source watermarks + last_successful_run, survive kill-mid-write | ✓ VERIFIED | `src/work_journal/state/store.py:43-53` (atomic temp+os.replace) and `models.py:14-82` (RunState with `schema_version`, `last_successful_run_utc`, `watermarks: dict[str, SourceWatermark]`, processed_session_ids cap). Tests: `tests/test_state.py:26-169` cover atomic write, kill-mid-write, per-source defaults, independence, schema_version mismatch, UTC roundtrip, naive-rejection, location under %LOCALAPPDATA%. |

**Score (programmatic):** 5/5 success criteria pass. Human-only items below gate full PASS.

### Required Artifacts

| Artifact | Expected | Status | Details |
|----------|----------|--------|---------|
| `src/work_journal/__init__.py` | Package marker + version | ✓ VERIFIED | exports `__version__ = "0.1.0"` consumed by argparse `--version` |
| `src/work_journal/exceptions.py` | Distinct exception hierarchy | ✓ VERIFIED | `WorkJournalError`, `AuthExpired`, `StateSchemaMismatch`, `OneDriveOffline`, `SummarizerUnavailable` |
| `src/work_journal/config.py` | Env/`.env` loader | ✓ VERIFIED | `Config.from_env`, `load_dotenv_if_present`, raises `ConfigError` for missing vars |
| `src/work_journal/auth/msal_client.py` | PCA factory, silent + device-code, DPAPI cache | ✓ VERIFIED | `build_pca`, `acquire_silent`, `acquire_device_code`, `default_cache_path`, `_cache` (DPAPI persistence) |
| `src/work_journal/auth/scopes.py` | Graph + ADO scope constants | ✓ VERIFIED | `GRAPH_SCOPES`, `ADO_SCOPES = ["499b84ac-1321-427f-aa17-267ca6975798/.default"]`, `ALL_BOOTSTRAP_SCOPES` |
| `src/work_journal/journal/writer.py` | Atomic monthly markdown writer | ✓ VERIFIED | `append_day` with msvcrt lock, errno-22 retry, line-anchored idempotency, atomic temp+replace |
| `src/work_journal/journal/onedrive.py` | OneDrive root + month path | ✓ VERIFIED | `resolve_onedrive_root` (case-insensitive env lookup), `month_path` (year:04d/month:02d) |
| `src/work_journal/state/models.py` | Pydantic v2 RunState + SourceWatermark | ✓ VERIFIED | `SCHEMA_VERSION=1`, UTC validators, processed_session_ids cap (500) |
| `src/work_journal/state/store.py` | Atomic load/save | ✓ VERIFIED | `default_state_path` under `platformdirs.user_data_dir`, `load`/`save` with schema-version check |
| `src/work_journal/notify/ladder.py` | 4-rung cascade + heartbeat | ✓ VERIFIED | `notify_failure` cascade, `heartbeat_check` w/ 7-day threshold, exit code 3 |
| `src/work_journal/notify/teams.py` | Rung 1: Teams Notes-to-Self via Graph | ✓ VERIFIED | `notify_teams`, `resolve_notes_to_self_chat_id`, `RungUnavailable` fast-path |
| `src/work_journal/notify/onedrive_failure.py` | Rung 2: FAILURE-*.md atomic | ✓ VERIFIED | `notify_onedrive_failure_md` writes `FAILURE-{ts}.md` via `_atomic_write` |
| `src/work_journal/notify/event_log.py` | Rung 3: eventcreate.exe | ✓ VERIFIED | `notify_event_log` invokes `eventcreate.exe /T ERROR /L APPLICATION /SO WorkJournal /ID 1000` |
| `src/work_journal/notify/_sanitize.py` | Token redaction utility | ✓ VERIFIED (existence) | `sanitize_for_notification` referenced by all 3 rungs; tests verify `access_token=…`, `Bearer …` redacted |
| `src/work_journal/obs/logging.py` | structlog dual-sink + redact | ✓ VERIFIED | `setup_logging`, `bind_run_id`, `_redact_secrets`, `TimedRotatingFileHandler` (when=midnight, backupCount=14, utc=True) |
| `src/work_journal/util/timewindow.py` | Pure UTC/DST/clamp math | ✓ VERIFIED | `ensure_aware_utc`, `clamp_to_max_days`, `partition_by_local_day` |
| `src/work_journal/cli/__init__.py` | argparse composition root | ✓ VERIFIED | 3 subcommands (bootstrap/doctor/heartbeat), `--version`, exit codes 0/1/2/3, `_safe_notify` top-level handler |
| `src/work_journal/cli/bootstrap.py` | CLI-01 implementation | ✓ VERIFIED | `cmd_bootstrap` |
| `src/work_journal/cli/doctor.py` | CLI-02 implementation | ✓ VERIFIED | `cmd_doctor` w/ `--test-notify`, `--json` |
| `src/work_journal/cli/heartbeat.py` | NOTIF-03 invocation | ✓ VERIFIED | `cmd_heartbeat` |
| `pyproject.toml` (DEPLOY-01) | console-script + pinned deps | ✓ VERIFIED | `[project.scripts] work-journal = "work_journal.cli:main"`; deps pinned to recommended versions |

### Key Link Verification

| From | To | Via | Status | Details |
|------|----|-----|--------|---------|
| `cli/__init__.py` | `auth`, `state`, `obs`, `notify` | imports + dispatch | ✓ WIRED | `main()` invokes `setup_logging` first, `bind_run_id`, lazy-imports subcommand modules; uncaught exceptions routed through `_safe_notify` → `notify.notify_failure` |
| `cli/bootstrap.py` | `auth.build_pca`, `acquire_device_code`, `acquire_silent` | direct call | ✓ WIRED | sequential device-code Graph → silent ADO → probes → resolve+cache chatId → `state.save` |
| `cli/doctor.py` | `auth.acquire_silent` (Graph + ADO), `resolve_onedrive_root`, `shutil.which("copilot")`, `state.load`, `notify_teams` | direct call | ✓ WIRED | five checks composed via `_check`; `--test-notify` invokes `notify_teams` with real Graph token |
| `cli/heartbeat.py` | `state.load`, `heartbeat_check` | direct call | ✓ WIRED | exit code from `heartbeat_check` returned to argparse main |
| `notify/ladder.py` | `teams.notify_teams`, `onedrive_failure.notify_onedrive_failure_md`, `event_log.notify_event_log`, structlog | injected `*_fn` callables | ✓ WIRED | rungs are tuples `(name, callable)`; default factories used when caller omits overrides |
| `notify/teams.py` | `state.notes_to_self_chat_id` cache | r/w via `save_state` callable | ✓ WIRED | first failure resolves + caches; subsequent runs reuse |
| `journal/writer.py` | `journal/onedrive.month_path` | path construction | ✓ WIRED | tests use `month_path` then `append_day` end-to-end |
| `notify/onedrive_failure.py` | `journal/onedrive.resolve_onedrive_root` | direct import | ✓ WIRED | rung 2 reuses OneDrive discovery |
| `state/store.py` | `state/models.RunState`, `platformdirs.user_data_dir` | direct | ✓ WIRED | `load`/`save` deserialize via `RunState.model_validate` |
| `auth/msal_client.py` | `msal_extensions.build_encrypted_persistence` | direct call | ✓ WIRED | DPAPI persistence wrapped in `PersistedTokenCache` and passed to `PublicClientApplication(token_cache=...)` |
| `obs/logging.py` | `TimedRotatingFileHandler`, `structlog`, `_redact_secrets` processor | configure | ✓ WIRED | `_redact_secrets` is in the structlog `processors` chain BEFORE renderer; verified by `test_end_to_end_json_file_log_redacts` |

### Data-Flow Trace (Level 4)

| Artifact | Data Variable | Source | Produces Real Data | Status |
|----------|---------------|--------|--------------------|--------|
| `state.json` | `RunState.notes_to_self_chat_id` | `bootstrap.cmd_bootstrap` → `resolve_notes_to_self_chat_id` → POST /chats | YES (real Graph call in bootstrap) | ✓ FLOWING |
| `state.json` | `watermarks[*]` | Phase 2 fetchers will populate | N/A in Phase 1 (defaults seeded for 6 sources) | n/a (deferred to Phase 2) |
| `<OneDrive>/work-journal/YYYY/MM.md` | body content | `append_day(body_md=...)` callers | Phase 3 produces real summary text; Phase 1 only verifies the writer mechanism | ✓ FLOWING (mechanism); content sourced in Phase 3 |
| Token cache | refresh_token | MSAL `acquire_token_by_device_flow` writes via `PersistedTokenCache` | YES (DPAPI persistence) | ✓ FLOWING |
| `FAILURE-*.md` | error + traceback | `notify_onedrive_failure_md(error, …)` | YES (formats real exception) | ✓ FLOWING |

### Behavioral Spot-Checks

| Behavior | Command | Result | Status |
|----------|---------|--------|--------|
| Test suite passes | `uv run pytest -q` | `89 passed in 2.44s` | ✓ PASS |
| Console script entry point installed | `uv run work-journal --version` | `0.1.0` | ✓ PASS |
| Subcommand discovery | (covered by `tests/test_cli.py::test_parser_has_three_subcommands`) | bootstrap, doctor, heartbeat parse cleanly | ✓ PASS |
| Real Entra device-code | n/a — requires interactive M365 | — | ? SKIP (human, see Human Verification) |
| Real Teams Notes-to-Self send | n/a — requires real Graph + chat | — | ? SKIP (human) |
| Real OneDrive write under sync | n/a — requires real OneDrive client | — | ? SKIP (human) |
| Real Event Log write | n/a — requires Windows event log + admin scope on first run | — | ? SKIP (human) |

### Requirements Coverage

| Requirement | Source Plan | Description (paraphrased) | Status | Evidence |
|-------------|------------|---------------------------|--------|----------|
| AUTH-01 | 01-01 | bootstrap triggers device-code, acquires Graph + ADO | ✓ SATISFIED | `cli/bootstrap.py:37,50`; `tests/test_cli.py::test_bootstrap_command_dispatch`, `tests/test_auth.py::test_device_code_initiation` |
| AUTH-02 | 01-01 | DPAPI-encrypted token cache under %LOCALAPPDATA% | ✓ SATISFIED | `auth/msal_client.py:_cache + default_cache_path`; `tests/test_auth.py::test_dpapi_cache_roundtrip`, `test_default_cache_path_uses_platformdirs` |
| AUTH-03 | 01-01 | Daily run uses cached refresh token silently | ✓ SATISFIED | `auth/msal_client.py:acquire_silent`; `tests/test_auth.py::test_silent_refresh_graph_scope`, `test_silent_refresh_ado_scope`, `test_acquire_token_silent_for_each_scope` |
| AUTH-04 | 01-01 | Expired/revoked refresh raises distinct AuthExpired | ✓ SATISFIED | `auth/msal_client.py:60-69` + `exceptions.AuthExpired`; `tests/test_auth.py::test_silent_no_account_raises`, `test_silent_returns_none_raises`, `test_silent_invalid_grant_raises`, `test_msal_ui_required_triggers_authexpired` |
| AUTH-05 | 01-01 | ADO uses Bearer w/ `499b84…/.default` (no PATs) | ✓ SATISFIED | `auth/scopes.py:25-26`; `tests/test_auth.py::test_silent_refresh_ado_scope` asserts exact scope string |
| JOUR-01 | 01-02 | YYYY/MM.md monthly layout | ✓ SATISFIED | `journal/onedrive.month_path`; `tests/test_journal.py::test_monthly_filename_format`, `test_monthly_filename_zero_pads_month`, `test_month_path_rejects_invalid_month` |
| JOUR-02 | 01-02 | Daily entry under `## YYYY-MM-DD` header | ✓ SATISFIED | `journal/writer._splice` + `append_day`; `tests/test_journal.py::test_atomic_write_temp_then_replace` asserts `## 2026-05-07\n` |
| JOUR-03 | 01-02 | Atomic write (read → splice → tmp → os.replace), never append-mode | ✓ SATISFIED | `journal/writer.py:81-89`; `tests/test_journal.py::test_kill_mid_write_no_partial`, `test_utf8_no_bom_lf_endings` |
| JOUR-04 | 01-02 | Per-month file lock | ✓ SATISFIED | `journal/writer.py:66-69` (msvcrt.locking on `.lock` sibling); enforced for every `append_day` call |
| JOUR-05 | 01-02 | Re-run for same date is idempotent no-op | ✓ SATISFIED | `journal/writer.py:74-77` (line-anchored header check); `tests/test_journal.py::test_idempotent_append_same_date`, `test_idempotency_check_is_line_anchored` |
| JOUR-06 | 01-02 | OneDrive root via `%OneDriveCommercial%`, explicit error if unset | ✓ SATISFIED | `journal/onedrive.resolve_onedrive_root`; `tests/test_journal.py::test_onedrive_root_resolves_from_env`, `test_onedrive_root_raises_when_env_missing`, `test_onedrive_root_raises_when_path_missing`. Files-On-Demand handled in `_read_with_filesondemand_retry`; `tests/test_journal.py::test_onedrive_placeholder_handled` |
| STATE-01 | 01-03 | state.json: per-source watermarks + global `last_successful_run` | ✓ SATISFIED | `state/models.RunState` (`watermarks` dict + `last_successful_run_utc`); `tests/test_state.py::test_per_source_watermarks`, `test_last_successful_run_field` |
| STATE-02 | 01-03 | Global `last_successful_run` advances only when ALL sources ok | ✓ SATISFIED (primitive supports it) | RunState has both `last_successful_run_utc` + per-source `last_run_status`; advancement policy is implemented in Phase 4 orchestration but the data shape required is in place. Plan 01-03 explicitly scopes to the data primitive. |
| STATE-03 | 01-03 | Per-source watermarks advance independently | ✓ SATISFIED | `tests/test_state.py::test_default_watermarks_independent` |
| STATE-06 | 01-04 | Time-window math in single pure module | ✓ SATISFIED | `util/timewindow.py` (no I/O, no global state); `tests/test_timewindow.py` (10 tests, DST included) |
| STATE-07 | 01-04 | Internal time math in UTC; only day-partition uses local TZ | ✓ SATISFIED | `ensure_aware_utc` raises on naive; `partition_by_local_day` is the only TZ-aware function; `tests/test_timewindow.py::test_naive_raises`, DST tests |
| STATE-08 | 01-03 | State writes are atomic (same temp + os.replace pattern) | ✓ SATISFIED | `state/store.save:46-53`; `tests/test_state.py::test_atomic_write_state_json`, `test_kill_mid_write_no_partial_state` |
| NOTIF-01 | 01-05 | Teams Notes-to-Self via Graph POST /me/chats/{id}/messages | ✓ SATISFIED | `notify/teams.notify_teams`; `tests/test_notify.py::test_rung1_teams_notes_to_self_send`, `test_chat_id_cached_after_resolution`, `test_teams_message_truncated_at_500_chars` |
| NOTIF-02 | 01-05 | Cascade Teams → OneDrive FAILURE-*.md → Event Log → local log | ✓ SATISFIED | `notify/ladder.notify_failure` 4-rung sequence; `tests/test_notify.py::test_rung_cascade_on_failure`, `test_full_cascade_to_local_log`, `test_rung4_never_raises`, `test_onedrive_failure_md_writes_atomically`, `test_event_log_calls_eventcreate` |
| NOTIF-03 | 01-05 | Weekly heartbeat checks `last_successful_run` >7d, surfaces alarm | ✓ SATISFIED | `notify/ladder.heartbeat_check`; `cli/heartbeat.cmd_heartbeat`; `tests/test_notify.py::test_heartbeat_*`, `tests/test_cli.py::test_heartbeat_fresh_returns_0`, `test_heartbeat_stale_returns_3` |
| CLI-01 | 01-06 | `work-journal bootstrap` | ✓ SATISFIED | `cli/__init__.py:40-43`, `cli/bootstrap.py`; tests in `tests/test_cli.py` |
| CLI-02 | 01-06 | `work-journal doctor` health report | ✓ SATISFIED | `cli/__init__.py:45-58`, `cli/doctor.py`; `tests/test_cli.py::test_doctor_*` (4 tests inc. JSON + D-06 distinction) |
| OBS-01 | 01-07 | structlog rotating logfile under %LOCALAPPDATA%/work-journal/logs/ | ✓ SATISFIED | `obs/logging.setup_logging` wires `TimedRotatingFileHandler` to `log_dir()`; `tests/test_logging.py::test_log_dir_under_localappdata`, `test_rotating_file_handler_path`, `test_end_to_end_json_file_log_redacts` |
| OBS-02 | 01-07 | 14-day rotation retention | ✓ SATISFIED | `BACKUP_COUNT=14`, `when="midnight"`, `utc=True`; `tests/test_logging.py::test_rotating_file_handler_path` asserts `backupCount == 14` |
| DEPLOY-01 | 01-06 | `pip install -e .` via `pyproject.toml` w/ `work-journal` console script | ✓ SATISFIED | `pyproject.toml:29-30` defines `work-journal = "work_journal.cli:main"`; `uv run work-journal --version` returns `0.1.0` |

**Coverage:** 25/25 Phase-1 requirements satisfied with code+test evidence (per REQUIREMENTS.md traceability table). No requirements orphaned; no requirements unclaimed.

### Anti-Patterns Found

Targeted scan of all `src/work_journal/**/*.py`:

| File | Line | Pattern | Severity | Impact |
|------|------|---------|----------|--------|
| `notify/teams.py:81-87` | conditional skip on AuthExpired w/ no chatId | early-return / fast-path | ℹ️ Info | Documented W2 optimization (avoids 10s auth timeout). Tested by `test_authexpired_with_no_chatid_fastpaths_via_rung_unavailable`. Not a stub. |
| `cli/__init__.py:140-141` | `except Exception: pass` in `_safe_notify` | broad swallow | ℹ️ Info | Intentional: notify path must NEVER re-raise (would mask original error and crash CLI). Documented in docstring. |
| `journal/writer.py:91-94` | `except OSError: pass` on lock release | broad swallow | ℹ️ Info | Intentional cleanup-only path; documented inline. |
| `obs/logging.py` | n/a | — | — | All log calls go through `_redact_secrets`; tested end-to-end. |
| `README.md` | (empty file, 0 bytes) | missing documentation | ⚠️ Warning | DEPLOY-04 is Phase 5 ("README documents bootstrap walkthrough and uninstall steps") so this is NOT a Phase-1 gap. Flagged so it isn't forgotten. |

No TODO/FIXME/PLACEHOLDER markers, no `return null/[]` stubs in render paths, no console-only handlers, no hardcoded empty data flowing to user-visible output. `processed_session_ids: list[str] = Field(default_factory=list)` is a legitimate empty-list default that fetchers populate (Phase 2).

### Human Verification Required

The 5 ROADMAP success criteria have full programmatic evidence (code + tests + 89/89 passing), but several SCs require interaction with real M365/ADO/Windows services that cannot be mocked. Listed in YAML frontmatter. Summary:

1. **Real Entra device-code bootstrap** — proves SC-1 against a live tenant.
2. **Silent refresh from non-interactive shell** — proves SC-1 second clause.
3. **`doctor --test-notify` posts a real Teams message** — proves NOTIF-01 / SC-4 rung 1.
4. **Atomic write under real OneDrive sync** — proves SC-3 in production conditions (Files-On-Demand hydration).
5. **Failure-notify ladder against real Event Log** — proves SC-4 rung 3 via `eventcreate.exe` on a fresh machine.
6. **Heartbeat under Task Scheduler** — proves NOTIF-03 OS integration.

### Gaps Summary

No code-level gaps found.

- All 25 Phase-1 requirements have implementation + automated test coverage.
- All 5 success criteria have code paths and tests that exercise the mechanism end-to-end (with mocks for external services).
- All key links are wired and exercised by at least one test.
- The empty `README.md` is acknowledged but DEPLOY-04 is explicitly mapped to Phase 5, so it is not a Phase-1 gap.
- `STATE-02` ("global `last_successful_run` advances only when ALL sources ok") — the Phase-1 plan implements the data shape (per-source `last_run_status` + global `last_successful_run_utc`); the actual gating policy is exercised by Phase-4 orchestration. The required primitive is in place; SATISFIED at the primitive layer.

**Final verdict: PASS at the code/test layer; awaiting human smoke-test of 6 items above to confirm production readiness.**

---

_Verified: 2026-05-07T20:50:00Z_
_Verifier: Claude (gsd-verifier)_

---

## Post-Pivot Reverification — 2026-05-08

The original verification ran against the MSAL implementation and flagged six items as `human_needed`. The 2026-05-08 auth pivot (MSAL → `az` CLI shell-out — see `01-CONTEXT.md` "Pivot — 2026-05-08") changed which of those are still meaningful. Status of each:

| Original `human_needed` item | Post-pivot status | Evidence |
|---|---|---|
| Real Entra device-code bootstrap end-to-end on the laptop | **OBSOLETED** by tenant policy. New equivalent: `uv run work-journal bootstrap` borrows tokens from `az`, probes Graph `/me` (200 OK, returns UPN) and ADO `/_apis/connectionData?api-version=7.1-preview.1` (200 OK, returns display name). | Real-tenant run captured in `.planning/quick/260508-hcg-auth-az-pivot/SUMMARY.md` |
| Silent refresh from non-interactive context | **VERIFIED (recontextualized)**. `az account get-access-token` is non-interactive when az's refresh token is fresh; `work-journal doctor` runs the same `auth.get_token` calls non-interactively and reports HEALTHY. | `uv run work-journal doctor` → 5/5 ✓ HEALTHY |
| `doctor --test-notify` posts a real Teams Notes-to-Self message | **PERMANENTLY UNAVAILABLE under current auth.** az's pre-consented Graph scopes don't include `Chat.ReadWrite`; `POST /chats` returns 403 → `ChatScopeMissing`. Notify rung 1 (Teams) cascades to rung 2 (OneDrive `FAILURE-*.md`) per design. Re-evaluating in Phase 2 once a Graph-data auth source is selected. | Bootstrap output: `[SKIP] Notes-to-Self chatId not resolved — Teams notify rung will be unavailable` |
| Atomic write under real OneDrive sync | **NOT YET RETESTED** post-pivot (orthogonal to auth changes). Phase 1 plan 01-03 unit tests cover the atomic-write contract; real-OneDrive smoke deferred to first Phase 2/4 daily-run integration. | Open |
| Failure-notify ladder smoke against real Event Log | **PARTIALLY VERIFIED.** Rung 2 (OneDrive `FAILURE-*.md`) confirmed firing during pivot iteration when Graph 400/403 errors escaped the bootstrap (see `notify.rung_succeeded rung=onedrive_failure_md` log entries from 2026-05-08T19:39 and 19:43 runs). Rung 3 (Event Log via `eventcreate.exe`) not yet exercised in production — intended Phase 5 install/integration. | Real run logs |
| Heartbeat task fires under Task Scheduler | **DEFERRED to Phase 5** (Task Scheduler registration). `work-journal heartbeat` returns exit 3 against current state (no successful daily run yet), as expected. | `uv run work-journal heartbeat` → exit 3 |

**Net result:** Phase 1's success criteria are now satisfied at the appropriate auth layer. AUTH-01..05 in REQUIREMENTS.md have been annotated (`REVISED 2026-05-08`) to reflect the new delivery shape. The Teams rung is permanently down under az auth; OneDrive `FAILURE-*.md` is the primary failure surface until Phase 2 selects a Graph-data auth source that includes `Chat.ReadWrite`.

_Reverified: 2026-05-08_
_Reverifier: Claude (orchestrator + user manual smoke)_
