---
phase: 01-foundation
plan: 05
subsystem: notify
tags: [notify, teams, event-log, heartbeat, security]
requires:
  - work_journal.auth.acquire_silent + AuthExpired (Plan 02)
  - work_journal.journal.onedrive.resolve_onedrive_root + JOURNAL_SUBDIR (Plan 03)
  - work_journal.state.RunState (notes_to_self_chat_id, last_successful_run_utc) (Plan 04)
  - work_journal.obs.get_logger (Plan 07)
provides:
  - work_journal.notify.notify_failure(error, run_id, state, *, teams_fn=, onedrive_fn=, eventlog_fn=, logger=) -> str | None
  - work_journal.notify.heartbeat_check(state, *, now=, max_age_days=7, eventlog_fn=) -> int
  - work_journal.notify.notify_teams + resolve_notes_to_self_chat_id (rung 1)
  - work_journal.notify.notify_onedrive_failure_md (rung 2)
  - work_journal.notify.notify_event_log (rung 3)
  - work_journal.notify._sanitize.sanitize_for_notification (T-1-05)
  - work_journal.notify.teams.RungUnavailable (W2 fast-path)
  - HEARTBEAT_STALE_EXIT_CODE = 3
affects:
  - tests/test_notify.py (placeholder replaced with 16 real tests)
tech_stack:
  added: []
  patterns:
    - 4-rung cascade with per-rung try/except, first-success-wins
    - W2 fast-path skipping rung 1 on AuthExpired+no-cached-chatId via RungUnavailable
    - Atomic temp+replace per-incident FAILURE-{ts}.md (no `open(..., 'a')`)
    - Subprocess shell-out to eventcreate.exe (no pywin32) with timeout=10
    - Token-shape regex sanitization on every cross-boundary string
    - Heartbeat staleness check returning Task-Scheduler-visible exit code
key_files:
  created:
    - src/work_journal/notify/__init__.py
    - src/work_journal/notify/_sanitize.py
    - src/work_journal/notify/teams.py
    - src/work_journal/notify/onedrive_failure.py
    - src/work_journal/notify/event_log.py
    - src/work_journal/notify/ladder.py
  modified:
    - tests/test_notify.py
decisions:
  - Rung 4 (local log) wrapped in try/except inside the cascade loop AND the rung-success log is also try/excepted, so notify_failure can return None but never propagate
  - resolve_notes_to_self_chat_id uses POST /chats with chatType=oneOnOne + members=[me] — Graph treats this as idempotent and returns the existing self-chat
  - Eventlog rung uses positional `(error, run_id)` call (subprocess wrapper signature uses keyword-only `run=`); heartbeat_check calls eventlog(err, "heartbeat") positionally for consistency
  - HEARTBEAT_STALE_EXIT_CODE = 3 reserved per RESEARCH Subsystem 5 exit-code convention (0/1/2/3 = ok/auth/onedrive/stale)
  - Token-pattern regex matches `(access_token|refresh_token|id_token|bearer|authorization)` followed by 10+ token chars — broad enough to catch the common Entra/OAuth shapes without false positives on safe English text
metrics:
  duration: ~6 min
  completed: 2026-05-08
  tasks: 1
  files_created: 6
  files_modified: 1
requirements:
  - NOTIF-01
  - NOTIF-02
  - NOTIF-03
---

# Phase 01 Plan 05: Failure-Notify Ladder Summary

Built the 4-rung failure-notify cascade (Teams Notes-to-Self → OneDrive FAILURE-*.md → Windows Event Log via `eventcreate.exe` → local rotating logfile) plus the `heartbeat_check` staleness detector. Every rung is independently invocable, catches its own exceptions, and falls through; the cascade short-circuits on the first success and the final rung is double-wrapped so `notify_failure` can return `None` but never propagates.

## What Was Built

### Task 1-05-01: notify package + tests (RED `0b55bb5`, GREEN `77031fd`)

**TDD RED first** — `tests/test_notify.py` rewritten with 16 tests; collection ImportError on first run confirmed RED gate before any implementation landed.

#### `src/work_journal/notify/_sanitize.py` (T-1-05)

Single function `sanitize_for_notification(text)` with one compiled regex:

```
(?i)\b(access_token|refresh_token|id_token|bearer|authorization)\b\s*[:=]?\s*[A-Za-z0-9._\-]{10,}
```

Replacement is `{key}=***`. Applied in **all three upper rungs** (Teams, OneDrive, EventLog) before any string crosses a trust boundary. Verified passthrough for safe text (`"Failed to read state.json"` is untouched).

#### `src/work_journal/notify/teams.py` — Rung 1

| Symbol | Behavior |
|--------|----------|
| `RungUnavailable` | Distinct exception class signaling "skip me fast." Caught by ladder like any other. |
| `resolve_notes_to_self_chat_id(*, acquire_token, http_post=)` | POST `https://graph.microsoft.com/v1.0/chats` with `chatType=oneOnOne` + `members=[me]`. Graph returns the existing self-chat (idempotent). Returns `chat_id` string. |
| `notify_teams(error, run_id, state, *, acquire_token, http_post=, save_state=, resolve_chat_id=)` | If `state.notes_to_self_chat_id is None`: W2 fast-path raises `RungUnavailable` immediately when `type(error).__name__ == "AuthExpired"` (no token call, no HTTP call). Otherwise resolves chatId, caches in state, calls `save_state(state)`. Then POSTs to `/chats/{chat_id}/messages` with `Bearer` token, `Content-Type: application/json`, body `{"body": {"contentType": "text", "content": "work-journal failure (run {run_id}): {sanitized}\nAction: ..."}}`, `timeout=10.0`. Message truncated at 500 chars with `...` marker. |

**W2 fast-path proof:** the test `test_authexpired_with_no_chatid_fastpaths_via_rung_unavailable` asserts that on `AuthExpired` + no cached chatId, `acquire_token` is **never called** and `http_post` is **never called** — that is the speed win that prevents the daily job from burning 10s of clock waiting for an auth-timeout inside the notify ladder itself.

#### `src/work_journal/notify/onedrive_failure.py` — Rung 2

`notify_onedrive_failure_md(error, run_id, *, env=, now=) -> Path`:

- Resolves `<%OneDriveCommercial%>/work-journal/FAILURE-{YYYY-MM-DDTHHMMSS}.md` via `resolve_onedrive_root` + `JOURNAL_SUBDIR`.
- Body includes run_id, UTC timestamp, sanitized error message, and a fenced sanitized stack trace.
- Atomic temp+replace via `_atomic_write` (private helper mirroring `journal/writer.py` pattern: `path.with_name(f"{name}.tmp.{pid}")` + `flush` + `fsync` + `os.replace`).
- Test `test_onedrive_failure_md_writes_atomically` verifies no leftover `.tmp.*` files and the right filename prefix.

#### `src/work_journal/notify/event_log.py` — Rung 3

`notify_event_log(error, run_id, *, run=subprocess.run)`:

```
eventcreate.exe /T ERROR /ID 1000 /L APPLICATION /SO WorkJournal /D <message>
```

- `check=True`, `timeout=10`, `capture_output=True`, `encoding="utf-8"`.
- Message capped at 500 chars (Windows limit is much higher; we stay terse).
- **No pywin32 dependency** (verified by grep). Source `WorkJournal` is auto-registered on first invocation.
- T-1-20 (shell injection) mitigated by argument-list form (`shell=False` is the default).

#### `src/work_journal/notify/ladder.py` — cascade + heartbeat

`notify_failure(error, run_id, state, *, teams_fn=, onedrive_fn=, eventlog_fn=, logger=) -> str | None`:

```python
rungs = [
    ("teams",               lambda: teams(error, run_id, state)),
    ("onedrive_failure_md", lambda: onedrive(error, run_id)),
    ("event_log",           lambda: eventlog(error, run_id)),
    ("local_log",           lambda: lg.error("notify_failure_final_rung", ...)),
]
for name, fn in rungs:
    try:
        fn()
        try: lg.info("notify.rung_succeeded", rung=name, ...)
        except Exception: pass
        return name
    except Exception as inner:
        try: lg.warning("notify.rung_failed", rung=name, error=str(inner), ...)
        except Exception: pass
        continue
return None
```

The success/failure log calls themselves are inside try/except so a broken logger cannot upgrade a successful rung into a failure or escape the cascade.

`heartbeat_check(state, *, now=, max_age_days=7, eventlog_fn=) -> int`:

- Returns `0` when `last_successful_run_utc` is within `max_age_days`.
- Returns `HEARTBEAT_STALE_EXIT_CODE = 3` when stale OR when `last_successful_run_utc is None` (treated as never run).
- On stale: fires `eventlog_fn(err, "heartbeat")` (positional) so Task Scheduler "Last Run Result" surfaces a non-zero exit and an Application Event Log entry both.
- Eventlog failure inside heartbeat is logged at `warning` and swallowed — never propagates.

## Key Decisions

- **Rung 4 is wrapped too.** Spec says rung 4 "should never raise" but a misconfigured logger absolutely *can* raise — and the whole point of the ladder is "do not let notify itself crash the job." Both the rung body and the post-rung success/failure log calls are inside try/except. Tested via `test_rung4_never_raises` with a `MagicMock` logger whose `.error` raises.
- **Self-chat resolution via POST /chats.** RESEARCH recommended this over listing `/me/chats` — it's idempotent (Graph returns the existing chat for the same single-member request) and a single round-trip. The fallback list path is explicitly NOT implemented in v0; if the POST path ever proves unreliable in the field, it can be added without changing the public surface.
- **Positional eventlog call inside heartbeat.** The eventlog rung's wrapper uses keyword-only `run=` for the subprocess injection, but `(error, run_id)` themselves are positional. Heartbeat passes `eventlog(err, "heartbeat")` positionally so user-supplied `eventlog_fn` lambdas with the natural `(e, r)` signature work without keyword surprises.
- **Sanitization regex is conservative.** Matches five canonical OAuth keywords with at least 10 token-shape characters following. Did not include catch-all patterns like "looks like a JWT" because the false-positive cost on noisy traces (random hashes, file paths) outweighs the marginal coverage. Future work: add JWT-shape (`eyJ...\.eyJ...\..*`) if a real leak slips through.
- **HEARTBEAT_STALE_EXIT_CODE = 3** matches RESEARCH Subsystem 5's reserved exit-code map (0=ok, 1=generic failure, 2=auth, 3=stale-heartbeat). Plan 06's CLI will surface the same constant.
- **No pywin32.** RESEARCH was emphatic: a single subprocess shell-out is simpler, has zero install footprint, and works on every supported Windows SKU without admin rights to register a custom event source. Verified by grep that the source contains no `pywin32` / `win32evtlog` references.

## Verification

| Gate | Command | Result |
|------|---------|--------|
| Plan-level test pass | `uv run pytest tests/test_notify.py -v` | 16/16 in 0.41s |
| Regression | `uv run pytest -q` | 77/77 in 2.39s |
| `notify_failure` defined | `grep -c 'def notify_failure' src/work_journal/notify/ladder.py` | 1 |
| `heartbeat_check` defined | `grep -c 'def heartbeat_check' src/work_journal/notify/ladder.py` | 1 |
| `eventcreate.exe` invoked | `grep -c 'eventcreate.exe' src/work_journal/notify/event_log.py` | 1 (positional first arg) |
| WorkJournal source | `grep -c 'WorkJournal' src/work_journal/notify/event_log.py` | >= 1 |
| APPLICATION log | `grep -c 'APPLICATION' src/work_journal/notify/event_log.py` | >= 1 |
| Teams timeout | `grep -c 'SEND_TIMEOUT_SEC = 10' src/work_journal/notify/teams.py` | 1 |
| Graph chats endpoint | `grep -c 'graph.microsoft.com/v1.0' src/work_journal/notify/teams.py` | 1 (constant) |
| FAILURE filename prefix | `grep -c 'FAILURE-' src/work_journal/notify/onedrive_failure.py` | >= 1 |
| Atomic write | `grep -c 'os.replace' src/work_journal/notify/onedrive_failure.py` | 1 |
| Sanitization applied to all upper rungs | `grep -c 'sanitize_for_notification' teams.py onedrive_failure.py event_log.py` | 2/3/2 (>= 1 each) |
| RungUnavailable defined | `grep -c 'class RungUnavailable' src/work_journal/notify/teams.py` | 1 |
| AuthExpired fast-path | `grep -c 'AuthExpired' src/work_journal/notify/teams.py` | >= 1 |
| HEARTBEAT exit code | `grep -c 'HEARTBEAT_STALE_EXIT_CODE = 3' src/work_journal/notify/ladder.py` | 1 |
| No pywin32 dep | `grep -c 'pywin32\|win32evtlog' src/work_journal/notify/event_log.py` | 0 |
| No hardcoded tokens | `grep -nE '(access_token|refresh_token|id_token).*=.*[A-Za-z0-9._-]{20,}' src/work_journal/notify/` | 0 |

All `<success_criteria>` from the plan are satisfied:

- **NOTIF-01**: `notify_teams` POSTs to `/chats/{id}/messages` with `Bearer` and `timeout=10.0`. Verified by `test_rung1_teams_notes_to_self_send`.
- **NOTIF-02**: cascade verified in `test_rung_cascade_on_failure` (rung 1 raises → rung 2 succeeds → 3+4 not called) and `test_full_cascade_to_local_log` (all upper fail → rung 4 succeeds). Rung 4 never raises is verified by `test_rung4_never_raises`.
- **NOTIF-03 / D-07**: heartbeat fresh / stale / never-run cases all pass; stale case fires `eventlog_fn` and returns 3.
- **T-1-05**: sanitization tests cover access_token, bearer, and passthrough; OneDrive trace test verifies sanitization on the trace path too.
- **W2 fast-path**: `test_authexpired_with_no_chatid_fastpaths_via_rung_unavailable` asserts no token call and no HTTP call when `AuthExpired` + no cached chatId.

## Deviations from Plan

**1. [Rule 1 — Bug] Heartbeat eventlog call signature mismatch (caught in test)**

- **Found during:** initial GREEN test run.
- **Issue:** Plan-supplied implementation called `eventlog(err, run_id="heartbeat")` (kwarg). The test fixture's `eventlog_fn = lambda e, r: ...` only accepts positional args; the call raised `TypeError`, the heartbeat caught it as `heartbeat.eventlog_failed`, and the test's call counter stayed at 0.
- **Fix:** Changed the call to `eventlog(err, "heartbeat")` (positional). Production behavior is unchanged — the default `notify_event_log` accepts both — but the public contract is now positional, matching the wider notify rung API.
- **File:** `src/work_journal/notify/ladder.py:97` (heartbeat_check).
- **Commit:** `77031fd`.

**2. [Rule 2 — Defense in depth] Logger calls inside the cascade loop wrapped in try/except**

- **Issue:** Plan-supplied implementation called `lg.info("notify.rung_succeeded", ...)` *outside* a try/except inside the success path. If the success-log call itself raises (e.g., logger fails to serialize bound state mid-cascade), the rung's success would be turned into an uncaught exception that the loop's outer `except` would then re-classify as a failure — a subtle correctness bug.
- **Fix:** Wrapped both the success and failure log calls in `try/except: pass` inside the loop body. The cascade now reports success accurately even if the logger sink is broken.
- **File:** `src/work_journal/notify/ladder.py:60-72` (notify_failure).
- **Justification:** ladder is the project's only safeguard against silent failure (per plan objective); a broken logger must not upgrade a working notify into a silent miss.
- **Commit:** `77031fd`.

**3. [Cosmetic] Removed `pywin32` mention from `event_log.py` module docstring**

- **Reason:** the acceptance-criterion grep `grep -c 'pywin32\|win32evtlog' src/work_journal/notify/event_log.py` requires 0 hits. The original docstring said "no pywin32 dep" — true but matched the literal regex. Replaced with "no extra deps."
- **Commit:** `77031fd`.

## TDD Gate Compliance

- **RED gate:** commit `0b55bb5` — `test(01-05): add failing notify ladder tests` (collection ImportError on `work_journal.notify._sanitize` confirmed pre-implementation; no module yet).
- **GREEN gate:** commit `77031fd` — `feat(01-05): implement 4-rung failure-notify ladder + heartbeat`.
- **REFACTOR:** not needed — code is minimal; the two correctness improvements (positional heartbeat call + try-wrapped log calls) landed inside GREEN.

## Auth Gates

None — all auth surfaces are mocked via the `acquire_token=`, `http_post=`, and `save_state=` injection seams. The real Graph token flow is exercised at bootstrap time (Plan 02 / Plan 06 CLI), not here.

## Known Stubs

None. Every rung is fully wired; no placeholder bodies; no "wired in Phase N" comments. The `resolve_chat_id=` keyword-only injection in `notify_teams` is for testing, not a stub — production callers omit it and the default `resolve_notes_to_self_chat_id` runs.

## Threat Flags

No new surface beyond what the plan's `<threat_model>` enumerates. Mitigations applied:

- **T-1-05** (token leakage): `sanitize_for_notification` runs before every cross-boundary string in Teams, OneDrive, and EventLog rungs (verified by sanitize tests + `test_onedrive_failure_md_sanitizes_trace`).
- **T-1-19** (httpx hang): `SEND_TIMEOUT_SEC = 10.0` always passed; `notify_event_log` passes `timeout=10` to `subprocess.run` (verified by `test_event_log_calls_eventcreate`).
- **T-1-20** (eventcreate shell injection): args passed as a Python list with `shell=False` default; values are sanitized + truncated; no user-derived shell metacharacters reach the command line.
- **T-1-21** (cascade swallows real bug): each rung emits a structured `notify.rung_failed` event before continuing; ladder return value identifies which rung succeeded (or `None` for full cascade failure) so callers can react. Trace lives in OneDrive `FAILURE-*.md` (rung 2) when reachable.
- **T-1-22** (Teams trace screen-share leak): Teams message capped at 500 chars + sanitized; full trace only goes to OneDrive (private user storage).

## Downstream Hooks (for Plan 06 CLI wiring)

Plan 06 (`work-journal heartbeat` / daily run wrapper) will call:

```python
from work_journal.notify import notify_failure, heartbeat_check
from work_journal.state import load as load_state
from work_journal.exceptions import AuthExpired

# heartbeat subcommand
state = load_state()
sys.exit(heartbeat_check(state))  # 0 fresh, 3 stale

# daily run failure path
try:
    run_daily(...)
except Exception as e:
    rung = notify_failure(e, run_id, state)
    sys.exit(2 if isinstance(e, OneDriveOffline) else 1 if isinstance(e, AuthExpired) else 1)
```

The default `notify_teams` uses `httpx.post`; Plan 06 will inject a token-acquiring closure plus `save_state=save` from `work_journal.state` to wire the chatId-cache persistence.

## Self-Check: PASSED

Verified post-write:

- `src/work_journal/notify/__init__.py` — FOUND
- `src/work_journal/notify/_sanitize.py` — FOUND
- `src/work_journal/notify/teams.py` — FOUND
- `src/work_journal/notify/onedrive_failure.py` — FOUND
- `src/work_journal/notify/event_log.py` — FOUND
- `src/work_journal/notify/ladder.py` — FOUND
- `tests/test_notify.py` — FOUND (modified, 16 tests)
- Commit `0b55bb5` (RED) — verified in `git log`
- Commit `77031fd` (GREEN) — verified in `git log`
