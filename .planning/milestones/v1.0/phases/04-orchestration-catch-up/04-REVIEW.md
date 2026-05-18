---
status: issues_found
phase: 04-orchestration-catch-up
depth: standard
files_reviewed: 14
created: 2026-05-13
findings:
  blocker: 4
  warning: 14
  info: 9
  total: 27
---

# Phase 4: Code Review Report

**Reviewed:** 2026-05-13
**Depth:** standard
**Status:** issues_found

## Summary

Phase 4's orchestrator is well-structured and tests are reasonably thorough — they exercise real `partition_by_local_day`, real `append_day`, and the full abort taxonomy. However, several real defects are present:

1. A **mutation-then-failure ordering bug** in `run_catchup` that advances `state.last_successful_run_utc` in memory *before* `state_save_fn` is called; if save fails, the in-memory state is ahead of disk and the caller sees a misleading watermark.
2. The **idempotent-skip path skips state advancement** entirely when the writer's substring header check is fooled by hand-edited files lacking trailing newlines.
3. **Single-source `AuthExpired` aborts the entire run** even though D-02 says single-source failures should be isolated. Whether a Phase 2 `Source.fetch` is allowed to raise `AuthExpired` (vs returning `fetch_status="failed"`) is ambiguous.
4. `_header_already_present` swallows non-hydration `OSError` and proceeds to a path that wastes a 30s Copilot subprocess call before the same error fires again.

Plus several smaller findings around dead code, log-arg duplication, OneDrive errno-22 handling, double-fire notifications, and test fragility.

---

## BLOCKER Issues

### CR-01: `run_catchup` mutates `state` before `state_save_fn` succeeds — caller sees watermark ahead of disk

**File:** `src/work_journal/orchestrator.py:383-423`

`state.last_successful_run_utc = chunk_end_utc` (line 384) happens before `state_save_fn(state)` is attempted (line 386). When `state_save` raises `OSError` (the abort branch at 387-423), the in-memory `RunState` object has already been mutated to a watermark that was **never persisted**. The caller in `cli/run.py` holds the exact same object (passed by reference), so `notify_failure` (which receives `state` as an argument at line 402) potentially reports a watermark that disagrees with what the next `state.load()` will return from disk.

**Fix:**
```python
prev_watermark = state.last_successful_run_utc
state.last_successful_run_utc = chunk_end_utc
try:
    state_save_fn(state)
except OSError as exc:
    state.last_successful_run_utc = prev_watermark  # roll back in-memory advance
    aborted_exc = RunAborted(...)
    ...
```

### CR-02: Idempotent-skip path interaction with substring header check fragile to hand-edited files

**File:** `src/work_journal/orchestrator.py:117-128, 197-210`; `src/work_journal/journal/writer.py:76`

Line 124 reads `return f"\n{header_line}\n" in f"\n{text}"`. Match requires a newline AFTER the header. The writer always appends a trailing newline, so this is unlikely in practice — but if a user hand-edits the file and trims trailing whitespace (e.g., a file ending with `## 2026-05-13` exactly), idempotency silently breaks and the day is re-summarized + duplicated. Same fragility exists in writer.py:76.

**Fix:** Either normalize `text + "\n"` before the substring check (in both orchestrator and writer), or use `re.search(rf"^{re.escape(header_line)}$", text, re.MULTILINE)`.

### CR-03: `AuthExpired` raised by a single source kills the whole run regardless of other sources' success

**File:** `src/work_journal/orchestrator.py:311-343`, `src/work_journal/sources/harvest.py`

D-02 says "per-source failures stay isolated in FetchResult". `AuthExpired` is caught explicitly and re-raised at line 343, fully bypassing isolation. The orchestrator assumes `harvest_all` either swallows `AuthExpired` into a `failed` `FetchStats` or only `run_copilot_fn` raises it. **Verify `harvest_all` actually catches `AuthExpired` from individual `Source.fetch` calls.** If it propagates, the entire daily entry is lost even when other sources succeed.

**Fix:** Add a test exercising "ADO source raises AuthExpired during fetch, Claude source succeeds" — current tests only stub `run_copilot_fn`. If harvest does NOT catch it, wrap the harvest call.

### CR-04: `_header_already_present` swallows non-hydration `OSError` and returns `False` — silently re-summarizes a day on EACCES/EBUSY

**File:** `src/work_journal/orchestrator.py:117-128, 197-210`

Lines 121-123 catch `OSError` with `e.errno != 22` and return `False` — meaning "header not present, proceed to harvest+copilot+append". The orchestrator wastes 30s of Copilot subprocess on a path that will hit the same OSError in the writer. Worse, `outcome` is hard-coded `"written"` at line 207 even when `append_day_fn` returns `False`.

**Fix:**
```python
except OSError as e:
    if e.errno == _ONEDRIVE_HYDRATING_ERRNO and attempt < _HEADER_READ_RETRIES:
        last_err = e
        continue
    if e.errno != _ONEDRIVE_HYDRATING_ERRNO:
        log.warning("orchestrator.header_check_failed", errno=e.errno, error=str(e))
    return False
```
And: `outcome = "written" if written else "idempotent_skip"` instead of hard-coded.

---

## WARNING Issues

- **WR-01** Dead code in `_header_already_present` post-loop branch (orchestrator.py:125-128). Drop it.
- **WR-02** Empty-`chunks` early return at orchestrator.py:277-293 only triggered by same-second re-run. Comment says "degenerate window" — clarify trigger.
- **WR-03** `outcome="written"` hard-coded regardless of `append_day_fn` return at orchestrator.py:197-210. Branch on `written`.
- **WR-04** `import msvcrt` at writer.py:17 blocks POSIX import — orchestrator tests can't collect on Linux/macOS CI. Document Windows-only or guard with `sys.platform`.
- **WR-05** Double-fire notification: orchestrator's `notify_failure_fn` + cli/__init__.py's `_safe_notify` on `RunAborted`. Skip top-level notify when `isinstance(error, RunAborted)`.
- **WR-06** `tests/test_orchestrator.py:444-481` uses `Path("/tmp-not-used")` — fragile across CI working directories. Use `tmp_path`.
- **WR-07** `tests/phase3/test_dry_run_cli.py:79-83` asserts `rc == 1` for invalid date but doesn't capture stderr to verify the error path. Add `assert "invalid --date" in capsys.readouterr().err`.
- **WR-08** First-ever-run `start_utc > now_utc` guard subtracts 1 second, producing a chunk that may land in *yesterday's* local-tz day. D-09 invariant breaks for clock-skew/test-injection cases. Pin `day` to `today_local` or skip with logged warning.
- **WR-09** `_to_jsonable` at cli/fetch.py:59-80 doesn't handle `set`/`frozenset`. Add a branch.
- **WR-10** Mixed positional/keyword call conventions for `notify_failure(error, run_id, state)`. Pick one.
- **WR-11** `load_dotenv_if_present` doesn't strip inline `# comment` from values. Document or strip.
- **WR-12** Orchestrator's `state` parameter shadows future `import state`. Rename to `run_state` if it becomes confusing.
- **WR-13** `_FakeSource.fetch` returns same response regardless of window — masks per-day window bugs. Assert `src.calls` matches expected per-day windows.
- **WR-14** Magic strings `"written"` / `"idempotent_skip"` / `"empty_written"` duplicated across orchestrator and cli/run.py. Use the `DayOutcome` Literal or constants.

---

## INFO Issues

- **IN-01** Inaccurate comment at orchestrator.py:127 ("Defensive — loop only exits via return or fall-through" — no fall-through possible).
- **IN-02** `cmd_doctor` prints `FAIL:` to stdout instead of stderr (doctor.py:90-95). Inconsistent with dry_run.py and run.py.
- **IN-03** `chr(92)` in `tests/test_orchestrator.py:80` — use `"\\\\"` raw string or named constant.
- **IN-04** `RunResult.days_processed` is a list with `field(default_factory=list)` in a `frozen=True` dataclass — frozen blocks reassignment but not in-place mutation.
- **IN-05** `tests/test_cli.py:427` assertion `captured["run_id"].endswith(captured["run_id"].split("-")[-1])` is tautological.
- **IN-06** `# noqa: BLE001` spread across orchestrator and cli for top-level safety nets — OK pattern, just noting.
- **IN-07** `tzlocal>=5.2` and `tzdata` have no upper bound; inconsistent with `httpx`/`tenacity` pinning.
- **IN-08** `_compute_window` returns 3-tuple `(start, end, first_ever_run)`; only `first_ever_run` is used for logging — could simplify.
- **IN-09** `cli/dry_run.py` and orchestrator both call `build_prompt` and discard the unused tuple element — narrow the API if only two callers exist.

---

**Bottom line:** CR-01 (state mutation before save) and CR-02 (idempotency-vs-watermark interaction) are correctness BLOCKERs that surface only on writer/state failures and could quietly mislead the user about run progress. CR-03 (AuthExpired isolation) depends on what `harvest_all` actually catches — verify before shipping. CR-04 (silent OSError swallow) wastes Copilot calls and masks real issues. Test suite is solid for happy-path SCs but under-tests the failure transitions on the watermark side.
