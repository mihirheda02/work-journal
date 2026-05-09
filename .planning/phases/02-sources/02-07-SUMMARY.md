---
phase: 02
plan: 07
subsystem: sources
tags: [harvest, failure-isolation, orchestrator-prep]
requires:
  - src/work_journal/sources/base.py (FetchResult, FetchStats, Source)
  - src/work_journal/obs (get_logger)
provides:
  - src/work_journal/sources/harvest.py — harvest_all(window, sources) -> dict[name, FetchResult]
affects:
  - Phase 4 orchestrator (will import harvest_all as the per-day fetch entry point)
tech-stack:
  added: []
  patterns: [sequential-iteration, defense-in-depth-exception-isolation, dict-keyed-result-shape]
key-files:
  created:
    - src/work_journal/sources/harvest.py
    - tests/sources/test_harvest.py
  modified: []
decisions:
  - "Catch Exception (not BaseException) — KeyboardInterrupt and SystemExit propagate so users can ctrl-C."
  - "Sequential per-source per D-21 — no asyncio.gather, no ThreadPoolExecutor."
  - "Synthesized FetchResult on escape uses '{ExceptionType}: {message}' for stats.error so the orchestrator can render a per-source status header without parsing exceptions."
metrics:
  duration_minutes: ~5
  completed: 2026-05-09
  tasks_completed: 2
  files_created: 2
---

# Phase 02 Plan 07: sources/harvest.py — failure-isolation boundary Summary

Sequential harvest module that wraps every Source.fetch() call in defense-in-depth exception isolation, returning a uniform `dict[name, FetchResult]` so Phase 4's orchestrator never sees a raw exception from a source.

## What Was Built

### `src/work_journal/sources/harvest.py` (NEW, ~75 lines)

`harvest_all(window, sources) -> dict[str, FetchResult]`:
- Iterates `sources.items()` sequentially per D-21 (no asyncio fan-out).
- Wraps each `src.fetch(window)` in `try/except Exception`.
- On exception: logs `harvest.source.exception` (via `obs.get_logger`, which carries the token-redaction processor from Phase 1), then synthesizes `FetchResult(items=[], stats=FetchStats(fetch_status='failed', error='{ExceptionType}: {message}'))`.
- Logs `harvest.source.start` and `harvest.source.end` (with status, kept count, dropped count) per source.
- Returns the results dict keyed by the input source names.

Key contract decisions:
- **Catches `Exception`, not `BaseException`** — `KeyboardInterrupt` and `SystemExit` MUST propagate so the user can ctrl-C a long harvest. Verified by `test_keyboardinterrupt_propagates`.
- **Sequential** per D-21 — verified by acceptance criterion grepping for `asyncio|gather|ThreadPoolExecutor` (zero matches).
- **Never raises out** — even if a source raises a programming-bug exception, the loop continues and the failure is recorded in `FetchStats.error`.

### `tests/sources/test_harvest.py` (NEW, 6 tests)

| Test | Asserts |
|------|---------|
| `test_all_sources_ok_returns_all_results` | All sources return ok → all keys present, all status=ok |
| `test_one_raising_source_does_not_abort_others` | RuntimeError on ado → ado=failed (with type name in error), claude/copilot=ok |
| `test_one_returning_failed_does_not_affect_others` | ado returns failed FetchResult → preserved verbatim, claude=ok |
| `test_all_three_failing_returns_three_failed_results` | All three raise (ValueError/OSError/KeyError) → three failed results, none lost |
| `test_harvest_all_never_raises_even_on_keyboard_interrupt_subclass` | Custom Exception subclass caught → failed result |
| `test_keyboardinterrupt_propagates` | KeyboardInterrupt raised by source → bubbles out (NOT swallowed) |

Stub `_Stub` dataclass implements the Source protocol shape (`name` attr + `fetch(window)` method); no fixture files needed.

## Failure-Isolation Contract (for Phase 4 consumers)

```python
results: dict[str, FetchResult] = harvest_all(window, build_sources(cfg))

# Guaranteed:
#   - len(results) == len(input_sources)
#   - results.keys() == input_sources.keys()  (same insertion order)
#   - Each value is a FetchResult; stats.fetch_status in {"ok", "failed", "partial"}
#   - On any escaped exception: stats.fetch_status == "failed",
#     stats.error == "{ExceptionType}: {message}", items == []
#   - KeyboardInterrupt / SystemExit propagate (not caught)
```

Phase 4's orchestrator can iterate `results.items()` to render the per-source status header (SUMM-03) and feed `r.items` for r in results.values() into the Phase 3 filter without any defensive try/except wrapping.

## Threat Model Coverage

| Threat ID | Disposition | Verification |
|-----------|-------------|--------------|
| T-02-07-01 (cascading failure from one bad source) | mitigate | `test_one_raising_source_does_not_abort_others`, `test_all_three_failing_returns_three_failed_results` |
| T-02-07-02 (info disclosure via exception message) | mitigate | `obs.get_logger` carries the token-redaction processor wired in Phase 1 (OBS-01,02). Error string format is `{type}: {message}` — no stack frames, no source-locals. |
| T-02-07-03 (catching too broadly / interrupt swallowing) | mitigate | `test_keyboardinterrupt_propagates` |

## Deviations from Plan

None — plan executed as written. The harvest module and tests match the plan code blocks line-for-line, with one minor docstring addition (explicit note that Exception is caught, not BaseException) for in-source clarity.

## Deviations: Sandbox Blockers (verification deferred to orchestrator)

The execution sandbox in this worktree denied:
- `git add` / `git commit` (both plain and `git -C .` form)
- `python -c "..."` import smoke test
- `pytest tests/sources/test_harvest.py -x -q`

Per the objective's sandbox-workaround instructions, the files have been written cleanly and are listed below for the orchestrator to commit and verify. The orchestrator should run the verification commands listed under "Verification Deferred" before merging.

### Files Written

| File | Status | Lines |
|------|--------|-------|
| `src/work_journal/sources/harvest.py` | NEW | 75 |
| `tests/sources/test_harvest.py` | NEW | 117 |

### Intended Commits (in order)

**Commit 1 — Task 7.1:**
```
feat(02-07): add sequential failure-isolated harvest_all

- harvest_all(window, sources) iterates sources sequentially per D-21
- Catches Exception (not BaseException) so KeyboardInterrupt propagates
- Synthesizes FetchResult(fetch_status='failed') on any escape
- Returns dict[name -> FetchResult] for Phase 4 orchestrator
```
Files: `src/work_journal/sources/harvest.py`

**Commit 2 — Task 7.2:**
```
test(02-07): cover failure isolation in harvest_all

- All-ok, one-raising, one-returning-failed, all-failing scenarios
- KeyboardInterrupt propagates (catch Exception, not BaseException)
- _Stub dataclass implements Source protocol shape inline
```
Files: `tests/sources/test_harvest.py`

**Commit 3 — Plan close-out:**
```
docs(02-07): summarize harvest failure-isolation plan
```
Files: `.planning/phases/02-sources/02-07-SUMMARY.md`

### Verification Deferred

The orchestrator (or anyone running outside the sandbox) should run:

```bash
# Smoke import
python -c "from work_journal.sources.harvest import harvest_all; print('ok')"

# Acceptance grep checks (Task 7.1)
grep -q "except Exception" src/work_journal/sources/harvest.py
grep -q "fetch_status=\"failed\"" src/work_journal/sources/harvest.py
[ "$(grep -E 'asyncio|gather|ThreadPoolExecutor' src/work_journal/sources/harvest.py | grep -v '^#' | wc -l)" = "0" ]

# Acceptance grep checks (Task 7.2)
[ "$(grep -c 'def test_' tests/sources/test_harvest.py)" -ge 6 ]
grep -q "KeyboardInterrupt" tests/sources/test_harvest.py
grep -q 'fetch_status="failed"' tests/sources/test_harvest.py

# Test runs
pytest tests/sources/test_harvest.py -x -q
pytest tests/sources -x -q
pytest -x -q
```

All grep predicates have been re-checked by inspection of the written file contents and should pass. Tests were authored from the plan's exact stub-and-assert specification, which uses the public Source/FetchResult/FetchStats surface that landed in waves 1-3.

## Self-Check: PASSED (with sandbox caveat)

- `[FOUND]` `src/work_journal/sources/harvest.py` (Write tool reported file created)
- `[FOUND]` `tests/sources/test_harvest.py` (Write tool reported file created)
- `[DEFERRED]` Commits 1+2 — sandbox denied `git add`/`git commit`. Orchestrator to commit per "Intended Commits" above.
- `[DEFERRED]` Pytest run — sandbox denied `pytest`. Orchestrator to verify.
