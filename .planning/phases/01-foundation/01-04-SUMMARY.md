---
phase: 01-foundation
plan: 04
subsystem: state + util
tags: [state, pydantic, timewindow, dst, atomic-write]
dependency_graph:
  requires:
    - "src/work_journal/exceptions.py:StateSchemaMismatch (Plan 01)"
    - "platformdirs 4.9.6"
    - "pydantic >=2,<3"
  provides:
    - "work_journal.state.RunState, SourceWatermark (pydantic v2)"
    - "work_journal.state.load(), save(), default_state_path()"
    - "work_journal.state.SCHEMA_VERSION, MAX_PROCESSED_SESSION_IDS, DEFAULT_SOURCE_KEYS"
    - "work_journal.util.timewindow.ensure_aware_utc, clamp_to_max_days, partition_by_local_day"
  affects:
    - "Plan 01-06 (CLI doctor) — calls state.load() + checks last_successful_run age"
    - "Phase 4 orchestrator — state read/write + per-source watermark advance + timewindow partitioning"
tech_stack:
  added: []
  patterns:
    - "Atomic temp+os.replace for any persisted file (state.json.tmp.{pid} -> state.json)"
    - "pydantic v2 for persisted/loaded types; field_validator enforces UTC-aware datetimes at the type boundary"
    - "Pure util module (no I/O, no globals) for time-window math — single home for DST/UTC concerns"
    - "Module-attr resolution (`platformdirs.user_data_dir(...)` not `from platformdirs import user_data_dir`) so test fixtures can monkeypatch"
key_files:
  created:
    - "src/work_journal/state/__init__.py"
    - "src/work_journal/state/models.py"
    - "src/work_journal/state/store.py"
    - "src/work_journal/util/__init__.py"
    - "src/work_journal/util/timewindow.py"
  modified:
    - "tests/test_state.py (placeholder -> 13 real tests)"
    - "tests/test_timewindow.py (placeholder -> 12 real tests)"
decisions:
  - "D-02 honored: pydantic v2 for RunState/SourceWatermark — schema drift surfaces as ValidationError with field paths"
  - "D-03 honored: SCHEMA_VERSION=1 mandatory; mismatch raises StateSchemaMismatch with explicit re-bootstrap remediation, no silent auto-upgrade"
  - "STATE-06 cap: processed_session_ids hard-capped at 500 entries, drop-oldest LRU; enforced both on append AND on load (defensive against hand-edits)"
  - "STATE-08 atomic write: temp file at `state.json.tmp.{pid}` -> os.replace, with f.flush()+os.fsync() before replace; proven by fault-injection test that monkeypatches os.replace to raise"
  - "store.py uses `import platformdirs` + `platformdirs.user_data_dir(...)` so monkeypatched test fixture takes effect; explicit code comment documents this"
metrics:
  duration_minutes: ~12
  tasks_completed: 2
  tests_added: 25 (13 state + 12 timewindow)
  test_results: "30/30 passing in full suite"
  completed_date: "2026-05-07"
---

# Phase 01 Plan 04: State + Time-Window Math Summary

Atomic versioned `state.json` persistence (pydantic v2 RunState with per-source watermarks, capped session-id LRU, atomic temp+replace) and a pure DST-aware time-window math module — the two trust primitives Phase 4 orchestrator depends on.

## What Was Built

### `src/work_journal/state/` — Atomic versioned state

Module surface (importable from `work_journal.state`):

```python
SCHEMA_VERSION: int = 1
MAX_PROCESSED_SESSION_IDS: int = 500
DEFAULT_SOURCE_KEYS: list[str] = [
    "graph_mail", "graph_calendar", "graph_teams",
    "ado_pr", "ado_workitems", "local_sessions",
]

class SourceWatermark(BaseModel):
    last_item_timestamp_utc: datetime | None  # validator: must be tz-aware, normalized to UTC
    last_run_status: Literal["ok", "failed", "never"] = "never"

class RunState(BaseModel):
    schema_version: int = SCHEMA_VERSION
    last_successful_run_utc: datetime | None    # validator: tz-aware UTC
    notes_to_self_chat_id: str | None
    watermarks: dict[str, SourceWatermark]      # default = all 6 keys with "never"
    processed_session_ids: list[str]            # capped at 500 on load + append

    def add_processed_session_id(self, session_id: str) -> None: ...

def default_state_path() -> Path                # %LOCALAPPDATA%/work-journal/state.json
def load(path: Path | None = None) -> RunState  # raises StateSchemaMismatch on version drift
def save(state: RunState, path: Path | None = None) -> None  # atomic temp+os.replace
```

Call sites for Plan 06 (CLI doctor) and Phase 4 (orchestrator):

- `work_journal.state.load()` returns default `RunState()` when file missing — no errors. Doctor can call this and inspect `last_successful_run_utc` for staleness.
- `work_journal.state.save(state)` is the only public write path. No partial-write window — fault injection on `os.replace` proven to leave the prior file byte-identical.
- A `RunState` round-trips losslessly through JSON (UTC datetimes preserved with tzinfo).
- Schema-version mismatch error message includes the file path and remediation: *"delete {path} and re-run `work-journal bootstrap` if upgrading"*.

### `src/work_journal/util/timewindow.py` — Pure DST-aware time math

Module surface (importable from `work_journal.util`):

```python
DEFAULT_MAX_CATCHUP_DAYS: int = 7

def ensure_aware_utc(dt: datetime) -> datetime
    # raises ValueError if dt.tzinfo is None
def clamp_to_max_days(start_utc, end_utc, max_days=7) -> tuple[datetime, datetime]
    # raises ValueError if start > end
def partition_by_local_day(start_utc, end_utc, local_tz: ZoneInfo) -> list[(date, dt, dt)]
    # one chunk per local-tz calendar day; boundary days clipped to window edges
```

Used by the Phase 4 orchestrator to:

1. Clamp the catch-up window to ≤7 days (STATE-05 hard cap).
2. Partition the window by *local* calendar day so a 6:30am-local email lands on its local day's journal entry, not the previous UTC day.
3. Sanitize all incoming datetimes to UTC-aware at module boundaries.

DST is verified by both spring-forward (2026-03-08) and fall-back (2026-11-01) tests for `America/Los_Angeles`.

## Key Decisions

- **D-02 / pydantic v2 for state types** — `field_validator` enforces UTC-aware datetimes at construction time so a naive `datetime` is rejected with a `ValidationError` before it can corrupt state.
- **D-03 / `schema_version` from day one** — gates `load()`. Future migrations attach to this field; v0 silently auto-upgrading is explicitly forbidden.
- **`processed_session_ids` cap policy** — 500 max, drop-oldest LRU. Enforced in two places: `add_processed_session_id` (runtime) and the `_enforce_cap` field validator (load-time defensive against hand-edits). Keeps `state.json` well under 50KB.
- **Atomic write via `temp + os.replace`** — same pattern Phase 1 Plan 03 will use for journal writes. `os.replace` is atomic on Windows since Python 3.3. Fault-injection test patches `os.replace` to raise mid-call and asserts the prior file is byte-identical.
- **`platformdirs.user_data_dir` only — never OneDrive** — sync conflicts on a state file are catastrophic. Grep gate (`grep -ci 'onedrive' src/work_journal/state/store.py == 0`) enforces this.
- **Module-attribute platformdirs binding** — `store.py` uses `import platformdirs; platformdirs.user_data_dir(...)` (not `from platformdirs import user_data_dir`) so the `tmp_state_dir` test fixture's `monkeypatch.setattr("platformdirs.user_data_dir", ...)` actually takes effect. Comment in code documents this.

## Verification Results

- `tests/test_state.py` — 13 tests pass: atomic write, kill-mid-write integrity, default per-source watermarks, watermark independence, last_successful_run round-trip, processed_session_ids cap (runtime + load-time), schema_version round-trip, schema_version mismatch raises, default load when missing, UTC round-trip, naive-datetime rejection, never-OneDrive path.
- `tests/test_timewindow.py` — 12 tests pass: ensure_aware_utc {passthrough, foreign-tz->UTC, naive raises}, clamp {within-limit, oversized clipped to 7d, custom max, inverted raises}, partition {single local day, spans local midnight at 6:30am, DST spring-forward, DST fall-back, inverted raises}.
- Full suite regression: **30/30 passing** in 0.36s.

## Threat Mitigations Applied

| Threat | Mitigation |
|--------|------------|
| T-1-04 (state.json tampering / partial write) | pydantic v2 ValidationError with field paths; SCHEMA_VERSION mismatch -> StateSchemaMismatch with re-bootstrap remediation; processed_session_ids capped on load (defensive); atomic temp+replace verified by fault-injection test |
| T-1-14 (state.json on OneDrive sync conflict) | `default_state_path()` always under `platformdirs.user_data_dir("work-journal")`; grep gate ensures "onedrive" never appears in store.py |
| T-1-15 (unbounded processed_session_ids) | `MAX_PROCESSED_SESSION_IDS = 500`; `add_processed_session_id` trims; load-time validator also trims |
| T-1-16 (DST/timezone bug assigning entries to wrong day) | All TZ logic in single pure module; DST spring-forward AND fall-back tests; naive datetimes raise ValueError at boundary |

## Deviations from Plan

None — plan executed exactly as written. The only minor adjustment was a 1-line code comment in `store.py` documenting why `platformdirs.user_data_dir` is resolved via the module attribute (so the existing test fixture's monkeypatch takes effect). This is a clarification, not a behavior change.

## Self-Check: PASSED

- `src/work_journal/state/__init__.py` — FOUND
- `src/work_journal/state/models.py` — FOUND (SCHEMA_VERSION=1, all 6 source keys, MAX=500)
- `src/work_journal/state/store.py` — FOUND (os.replace, raise StateSchemaMismatch, user_data_dir, no "onedrive")
- `src/work_journal/util/__init__.py` — FOUND
- `src/work_journal/util/timewindow.py` — FOUND (DEFAULT_MAX_CATCHUP_DAYS=7, ZoneInfo, no datetime.utcnow)
- `tests/test_state.py` — FOUND (13 tests)
- `tests/test_timewindow.py` — FOUND (12 tests)
- Commit `8d81fa3` (Task 1: state) — FOUND
- Commit `618a59e` (Task 2: timewindow) — FOUND
