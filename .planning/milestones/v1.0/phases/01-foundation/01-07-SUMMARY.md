---
phase: 01-foundation
plan: 07
subsystem: observability
tags: [logging, structlog, observability, redaction, security]
requires:
  - 01-01 (scaffold: tmp_state_dir fixture, work_journal package, pyproject)
provides:
  - work_journal.obs.setup_logging(interactive, run_id)
  - work_journal.obs.bind_run_id(run_id)
  - work_journal.obs.get_logger(name)
  - work_journal.obs.log_dir() -> Path
  - work_journal.obs.REDACT_KEYS (frozenset)
  - structlog dual-sink contract (D-04) for every downstream subcommand
affects:
  - All Phase 1 plans 02-06 (auth, journal, state, notify, cli) call setup_logging() at run start
tech_stack:
  added: []
  patterns:
    - structlog.stdlib.ProcessorFormatter dual-rendering pattern (file=JSON, stdout=key=value)
    - TimedRotatingFileHandler for daily UTC rotation (D-05 -- 14-day retention)
    - Token redaction via custom structlog processor placed BEFORE the renderer (T-1-02 mitigation)
    - Module-level platformdirs lookup (NOT `from platformdirs import ...`) so test monkeypatches take effect
key_files:
  created:
    - src/work_journal/obs/__init__.py
    - src/work_journal/obs/logging.py
  modified:
    - tests/test_logging.py
decisions:
  - Stream handler explicitly routed to sys.stdout (not stderr default) to honor D-04 "stdout sink" wording and make `capsys.readouterr().out` assertions verifiable
  - log_dir() calls `platformdirs.user_log_dir(...)` at runtime rather than capturing the function via `from platformdirs import user_log_dir` -- keeps the existing tmp_state_dir fixture's monkeypatch effective without changing the fixture
  - cache_logger_on_first_use=False so the test suite (which calls setup_logging across multiple tests) sees fresh processor chains; harmless perf cost for a daily job
  - REDACT_KEYS is a frozenset (immutable) and includes `client_secret` in addition to the three OAuth token variants and both case-spellings of `Authorization` header
metrics:
  duration: ~7 min
  completed: 2026-05-08
  tasks: 1
  files_created: 2
  files_modified: 1
requirements:
  - OBS-01
  - OBS-02
---

# Phase 01 Plan 07: structlog Dual-Sink Logging Summary

Configured `structlog` per D-04 (JSON-line file + key=value stdout) with D-05 daily UTC rotation (14-day retention), and added a `_redact_secrets` processor that mitigates T-1-02 by scrubbing token-shaped keys to `***` *before* the renderer ever sees them. Every downstream Phase 1 subsystem will call `setup_logging(...)` once at run start; ops debugging now has a greppable JSON file and an eye-scannable stdout view for `bootstrap`/`doctor`.

## What Was Built

### `src/work_journal/obs/logging.py` (Task 1-07-01 — commit `ec88fed`)

**Public surface** (re-exported from `work_journal.obs`):

| Symbol | Purpose |
|--------|---------|
| `setup_logging(interactive: bool = False, run_id: str \| None = None)` | Idempotent. Creates the log dir, wires `TimedRotatingFileHandler` (always) + `StreamHandler(sys.stdout)` (when `interactive=True`), configures the structlog processor chain. If `run_id` is passed, binds it. |
| `bind_run_id(run_id: str)` | `structlog.contextvars.bind_contextvars(run_id=run_id)` — every subsequent record (across threads / async tasks in the same context) carries `run_id`. |
| `get_logger(name=None)` | Returns a `structlog.BoundLogger`. Pass `__name__` from caller modules. |
| `log_dir() -> Path` | Returns `Path(platformdirs.user_log_dir("work-journal"))` resolved at call time. |
| `REDACT_KEYS` | `frozenset({"access_token", "refresh_token", "id_token", "Authorization", "authorization", "client_secret"})` |
| `LOG_FILENAME` = `"work-journal.log"`, `BACKUP_COUNT` = `14` | Module constants the tests assert against. |

**File handler:** `TimedRotatingFileHandler(log_path, when="midnight", backupCount=14, encoding="utf-8", utc=True)`. Active file is `work-journal.log`; rotated files are `work-journal.log.YYYY-MM-DD`; anything older than 14 backups is auto-deleted by stdlib. Formatter is `structlog.stdlib.ProcessorFormatter(processor=structlog.processors.JSONRenderer())`.

**Stdout handler (interactive only):** `StreamHandler(stream=sys.stdout)` with `ProcessorFormatter(processor=structlog.dev.ConsoleRenderer(colors=False))`. Explicit `colors=False` avoids ANSI garbage when stdout is not a TTY (T-1-17 mitigation; relevant later in Task Scheduler context).

**Processor chain** (order matters — redaction MUST run before serialization):

1. `structlog.contextvars.merge_contextvars` — pulls `run_id` (and any future `bind_contextvars`) into every record
2. `structlog.processors.add_log_level`
3. `structlog.processors.TimeStamper(fmt="iso", utc=True)`
4. `_redact_secrets` ← **T-1-02 mitigation lives here**
5. `structlog.processors.StackInfoRenderer()`
6. `structlog.processors.format_exc_info`
7. `structlog.stdlib.ProcessorFormatter.wrap_for_formatter` (must be last — hands off to per-handler formatters)

### `tests/test_logging.py` (replaced placeholder; 11 tests)

| Test | Verifies |
|------|----------|
| `test_log_dir_under_localappdata` | OBS-01 path resolves through `platformdirs.user_log_dir` (proves the runtime lookup respects `tmp_state_dir`'s monkeypatch). |
| `test_rotating_file_handler_path` | OBS-02: `TimedRotatingFileHandler` attached, `backupCount=14`, `when="MIDNIGHT"`, `utc=True`, basename `work-journal.log`. |
| `test_setup_idempotent` | Second call to `setup_logging` does not duplicate handlers (`force=True` semantics). |
| `test_interactive_adds_stream_handler` | Interactive mode attaches a non-rotating `StreamHandler`. |
| `test_non_interactive_no_stream_handler` | Default mode does NOT attach any plain stdout handler. |
| `test_redact_keys_includes_token_variants` | `REDACT_KEYS` covers the five required keys. |
| `test_redact_replaces_values_with_stars` | `_redact_secrets` replaces values for token-shaped keys with `"***"` and leaves unrelated keys alone. |
| `test_redact_no_op_when_no_secret_keys` | Pure event_dicts pass through unchanged. |
| `test_end_to_end_json_file_log_redacts` | **Real `log.info("got_token", access_token="DO-NOT-LEAK-12345", user="alice")` writes a JSON record where the literal token never appears and `access_token == "***"` while `user == "alice"`.** |
| `test_interactive_renders_keyvalue_to_stdout` | Stdout sink renders `hello_world ... foo=bar n=42` (D-04 verifies the renderer is wired, not just attached). |
| `test_bind_run_id_appears_in_records` | After `bind_run_id("run-xyz-123")`, the literal `run-xyz-123` shows up in subsequent file records. |

## Key Decisions

- **Module-level `platformdirs` lookup, not name import.** `from platformdirs import user_log_dir` would freeze the function at import time and bypass the existing `tmp_state_dir` fixture's `monkeypatch.setattr("platformdirs.user_log_dir", ...)`. The plan's action snippet used the frozen import; switched to `import platformdirs` + `platformdirs.user_log_dir("work-journal")` so the fixture works without modification (Rule 3 — auto-fix blocking issue).
- **Stream sink routed to `sys.stdout` explicitly.** `logging.StreamHandler()` defaults to `sys.stderr`; D-04 says stdout. Without the explicit `stream=sys.stdout`, `capsys.readouterr().out` saw an empty string and the W4/D-04 acceptance test failed. Routing to stdout matches the decision and makes the dual-sink contract testable end-to-end (Rule 1 — bug fix).
- **`cache_logger_on_first_use=False`.** With caching enabled, repeated `setup_logging` calls in tests yielded loggers bound to a stale processor chain. Disabling the cache costs nothing for a once-a-day job and makes the test suite deterministic.
- **Redaction processor runs before the renderer.** Position #4 in the processor chain — after timestamp/level so those keys are never accidentally redacted, before any serializer so the secret value is gone before bytes leave the process.
- **`REDACT_KEYS` is frozen.** Hardcoded set on a module constant means downstream code can read it for documentation but cannot mutate it (defense in depth — a misbehaving caller cannot weaken the redaction contract).

## Verification

| Command | Result |
|---------|--------|
| `uv run pytest tests/test_logging.py -v` | 11 passed in 0.19s |
| `uv run pytest -q` (regression) | 17 passed in 0.20s — Plans 01-01 stub tests still green |
| `grep -c TimedRotatingFileHandler src/work_journal/obs/logging.py` | 2 |
| `grep -c 'BACKUP_COUNT = 14' src/work_journal/obs/logging.py` | 1 |
| `grep -c 'when="midnight"' src/work_journal/obs/logging.py` | 1 |
| `grep -c 'utc=True' src/work_journal/obs/logging.py` | 3 |
| `grep -c 'def _redact_secrets' src/work_journal/obs/logging.py` | 1 |
| `grep -c JSONRenderer src/work_journal/obs/logging.py` | 1 |
| `grep -c ConsoleRenderer src/work_journal/obs/logging.py` | 1 |
| `grep -c 'colors=False' src/work_journal/obs/logging.py` | 1 |
| `grep -c user_log_dir src/work_journal/obs/logging.py` | 3 |

Plan-level success criteria — all satisfied:

- [x] OBS-01: `Path(platformdirs.user_log_dir("work-journal")) / "work-journal.log"` is the active file path
- [x] OBS-02: `TimedRotatingFileHandler(when="midnight", backupCount=14, utc=True)`
- [x] D-04: dual sinks — JSON file + stdout key=value (when interactive)
- [x] D-05: daily UTC rotation; 14 backups retained (stdlib auto-prunes)
- [x] T-1-02: `_redact_secrets` proven by `test_end_to_end_json_file_log_redacts` — literal `DO-NOT-LEAK-12345` never reaches disk
- [x] `bind_run_id(run_id)` propagates via `structlog.contextvars` to every subsequent record

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 — Blocking] Replaced `from platformdirs import user_log_dir` with module-level access.**
- **Found during:** First test run.
- **Issue:** The plan's action snippet wrote `from platformdirs import user_log_dir` at the top of `obs/logging.py` and called the bare `user_log_dir(...)` inside `log_dir()`. The existing `tmp_state_dir` fixture in `tests/conftest.py` monkeypatches `platformdirs.user_log_dir`; that monkeypatch does NOT affect the local name already bound at import time. Tests would write to the real `%LOCALAPPDATA%/work-journal/logs/` instead of `tmp_path/logs`.
- **Fix:** `import platformdirs` and call `platformdirs.user_log_dir("work-journal")` inside `log_dir()` so attribute lookup goes through the (monkeypatched) module each call.
- **Files modified:** `src/work_journal/obs/logging.py`
- **Commit:** `ec88fed`

**2. [Rule 1 — Bug] Stream handler explicitly routed to `sys.stdout`.**
- **Found during:** `test_interactive_renders_keyvalue_to_stdout` initially failed — the assertion looked for `hello_world` in `captured.out` but got it in `captured.err`.
- **Issue:** D-04 mandates a "stdout sink"; `logging.StreamHandler()` defaults to `sys.stderr`, which is the wrong sink and breaks the testable contract.
- **Fix:** `logging.StreamHandler(stream=sys.stdout)`. Added `import sys`. Documented with an inline comment citing D-04.
- **Files modified:** `src/work_journal/obs/logging.py`
- **Commit:** `ec88fed`

### Test-File Hardening (not deviations from intent)

Each test wraps `setup_logging`-using bodies in `try/finally _close_root_handlers()`. Without the cleanup, `TimedRotatingFileHandler` keeps the log file open across tests, and `tmp_state_dir`'s tear-down on Windows hits `PermissionError` when removing `tmp_path`. The cleanup also clears `structlog.contextvars` so `bind_run_id` from one test does not leak into the next. This is a Windows test-isolation safeguard, not a behavior change to the production path.

## Auth Gates

None — purely local code with no network or external dependency at test time.

## Known Stubs

None. Every function in `obs/logging.py` is fully wired and exercised by tests; downstream Phase 1 plans (02-06) and Phase 2+ subsystems consume the public surface as documented.

## Threat Flags

None. The plan's threat model (T-1-02 token leakage, T-1-17 ANSI in non-TTY logs, T-1-18 unwritable log dir) was implemented per the dispositions:

- **T-1-02 (mitigate):** `_redact_secrets` proven end-to-end — `assert "DO-NOT-LEAK-12345" not in content` is the load-bearing assertion.
- **T-1-17 (mitigate):** `ConsoleRenderer(colors=False)` — verified by `grep -c 'colors=False'` returning 1.
- **T-1-18 (accept):** `log_dir().mkdir(parents=True, exist_ok=True)` will surface `OSError` if the directory cannot be created — Task Scheduler retry on next trigger is the documented response.

No new security-relevant surface introduced beyond what the plan declared.

## Pattern Reference for Downstream Plans

Plans 05 (notify) and 06 (cli) — and Phase 2+ orchestrators — should call:

```python
from work_journal.obs import setup_logging, bind_run_id, get_logger

# At process start (cli/main.py or pipeline/run.py):
setup_logging(interactive=is_tty(), run_id=str(uuid4()))
log = get_logger(__name__)
log.info("run_started")
```

`bind_run_id` is implicitly called by `setup_logging(run_id=...)`; downstream code never needs to call it explicitly unless a sub-process or worker wants to override.

## Self-Check: PASSED

Verified post-write:

- `src/work_journal/obs/__init__.py` — FOUND
- `src/work_journal/obs/logging.py` — FOUND
- `tests/test_logging.py` — FOUND (modified, 11 tests collected and passing)
- Commit `ec88fed` (task 1-07-01) — FOUND in `git log`
- `uv run pytest tests/test_logging.py` → 11 passed
- `uv run pytest -q` → 17 passed (no Plan 01-01 regressions)
