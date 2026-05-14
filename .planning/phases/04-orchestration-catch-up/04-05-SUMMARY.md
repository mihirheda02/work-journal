---
phase: 04-orchestration-catch-up
plan: 05
subsystem: orchestration-tests
tags: [phase-04, tests, orchestrator, success-criteria, abort-taxonomy]
dependency_graph:
  requires:
    - work_journal.orchestrator.run_catchup
    - work_journal.orchestrator.run_one_day
    - work_journal.exceptions.RunAborted
    - work_journal.journal.writer.append_day
  provides:
    - tests/test_orchestrator.py (Phase 4 SC + abort taxonomy gating proof)
  affects: []
tech_stack:
  added: []
  patterns:
    - injected-callable seams (run_copilot_fn, append_day_fn, notify_failure_fn, state_save_fn)
    - real writer.append_day on tmp_path for round-trip file integrity
    - parametrize over abort taxonomy scenarios
key_files:
  created:
    - tests/test_orchestrator.py
  modified: []
decisions:
  - "Use real writer.append_day (not stub) for SC #2 + SC #3 — only way to verify line-anchored idempotency + atomic-rename behavior end-to-end"
  - "Stub run_copilot_fn ALWAYS — never spawn real subprocess (T-04-05-03)"
  - "Pass onedrive_root=tmp_path (T-04-05-02) and state_save_fn=recorder (T-04-05-01) to keep all I/O in tmp_path"
  - "Test 4 (DST) uses recording append_day_fn instead of real writer to avoid OneDrive root requirement on a hypothetical path; chunk boundaries verified via state_save_calls watermarks"
metrics:
  duration_minutes: ~12
  completed_date: 2026-05-13
---

# Phase 4 Plan 5: Orchestrator Test Suite Summary

Comprehensive `pytest` coverage of `work_journal.orchestrator` validating ROADMAP Phase 4 Success Criteria #1-4, the D-03/D-04 abort taxonomy, and the D-09 first-ever-run today-only path. All seven named tests + three parametrize variants + one bonus AuthExpired test pass in under one second; the full project suite remains green at 256 tests.

## What Shipped

`tests/test_orchestrator.py` — 687 lines, 10 effective tests:

| Test | Covers | SC / Decision |
|------|--------|---------------|
| `test_sc1_multi_day_catchup_chronological_with_7day_silent_skip` | 12-day-old state -> exactly 7 days written, ascending, no duplicates, state advances to `now_utc` | ROADMAP SC #1, STATE-05 |
| `test_sc2_mid_window_failure_day3_leaves_days_12_written_state_at_eod2_resume_no_dup` | Mid-window `SummarizerUnavailable` aborts; days 1-2 persisted; resume completes 5-day window with no duplicate headers | ROADMAP SC #2, D-11 |
| `test_sc3_idempotent_re_run_existing_header_is_noop` | Pre-seeded `## YYYY-MM-DD` header -> outcome is `idempotent_skip`, file is byte-for-byte unchanged, copilot never invoked for that day | ROADMAP SC #3, Discretion (a) |
| `test_sc4_dst_boundary_6_30am_email_assigned_to_local_day` | 2026-03-08 spring-forward; partition produces 2026-03-07 + 2026-03-08 buckets; first chunk_end_utc lands at `2026-03-08T08:00:00Z` (PST midnight, NOT 07:00Z) | ROADMAP SC #4, STATE-04 |
| `test_d09_first_ever_run_is_today_only` | `last_successful_run_utc=None` -> exactly one append call for today's local-tz day | D-09 |
| `test_d02_single_source_failure_isolated_day_still_writes` | Source A=ok, source B=failed -> day still written, status line surfaces both sources, notify never called | D-02 |
| `test_d03_d04_abort_classes_each_trigger_runaborted_with_single_notify` (×3 parametrize: `SummarizerUnavailable`, `PromptOutputInvalid`, writer `OSError`) | Each class wraps as `RunAborted`; notify_failure_fn called exactly ONCE per run; state did not advance past failed day | D-03, D-04 |
| `test_d03_authexpired_propagates_unwrapped_with_single_notify` | `AuthExpired` propagates raw (NOT wrapped in `RunAborted`); notify still called once | D-03 bonus |

## Verification

- `python -m pytest tests/test_orchestrator.py -x -q` -> 10 passed in 0.78s
- `python -m pytest tests/ -x -q` -> 256 passed in 15.19s (no regressions in 246 prior tests)
- `grep -E "platformdirs|state\.store\.save|subprocess\.run" tests/test_orchestrator.py` -> no matches (T-04-05-01..03 all mitigated)

## Test Architecture

Reusable helpers grouped at module top:

- `_FakeSource` — minimal `Source`-protocol implementation with FIFO `responses` queue and per-call `calls` recorder
- `_make_cfg(local_tz)` — builds `Config(ado_org="testorg", local_tz=...)` without invoking `tzlocal`
- `_make_state(last)` — `RunState(last_successful_run_utc=last)`
- `_coding_session_item(occurred_at, project)` — produces an `ActivityItem` that survives the FILT-01 substantive floor (prompt_count=5, files_modified set, commands_run set)
- `_citation_for_session(project)` — mirrors `summarize.prompt._citation_for` backslash-normalization so stub copilot bullets pass `validate_output`'s set-membership citation check
- `_valid_copilot_payload(citation, text)` — emits the `\`\`\`json` fenced block `validate_output` expects
- `_malformed_copilot_payload()` — returns prose with no fenced JSON; triggers `PromptOutputInvalid`
- `_Recorder` — captures append/notify/state_save calls in mutable lists for assertions

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Test 3 byte-for-byte comparison broke when window included a yesterday chunk**
- **Found during:** Initial Test 3 run (only failure across the suite)
- **Issue:** Plan said `state.last_successful_run_utc = now - 1 day`, which made the window cover yesterday + today. The orchestrator wrote a real entry for yesterday, mutating the file before the today header was hit by idempotent-skip — the byte-for-byte assertion compared the seed (today only) to the post-write content (yesterday + today).
- **Fix:** Set `state.last_successful_run_utc = now - 1 hour` so the window covers ONLY today's local-tz day. The single-chunk window means the only day processed is today, and the assertion exercises the intended idempotent-skip path. Also seeded the file with explicit `newline="\n"` so the write doesn't emit Windows CRLF that would diverge from `writer.append_day`'s LF output.
- **Files modified:** `tests/test_orchestrator.py` (`test_sc3_idempotent_re_run_existing_header_is_noop`)
- **Commit:** 43114cc

### Threshold/structure decisions made within scope

- Test 4 doesn't pass `caplog` for log inspection — the planner suggested verifying `first_ever_run=True` via log capture in Test 5, but `structlog`'s pytest integration isn't wired in this project (logs print via `setup_logging` to a file/stream). Instead, Test 5 asserts on the observable state-advance behavior (`state.last_successful_run_utc == now_utc` after a single-chunk write), which is the same invariant. No deviation flag — `caplog` was suggested in the plan, not required.

## Threat Surface Scan

| Threat | Mitigation |
|--------|------------|
| T-04-05-01 (write to real `%LOCALAPPDATA%/state.json`) | All tests pass `state_save_fn=rec.state_save_fn` (recording stub) — never invokes `state.store.save` |
| T-04-05-02 (write to user OneDrive) | All tests pass `onedrive_root=tmp_path` (or a non-existent path when `append_day_fn` is also stubbed) |
| T-04-05-03 (real Copilot subprocess) | All tests pass `run_copilot_fn=` lambda or local function — never invokes `summarize.copilot.run_copilot` |

No new threat surface introduced. Threat flags: none.

## Self-Check: PASSED

- File `tests/test_orchestrator.py` exists (FOUND)
- Commit `43114cc` exists (FOUND in `git log --oneline`)
- All 7 plan-named tests + parametrize variants present and passing
- Full suite still green: 256 passed
- No `platformdirs` / `state.store.save` / `subprocess.run` references in the test file
