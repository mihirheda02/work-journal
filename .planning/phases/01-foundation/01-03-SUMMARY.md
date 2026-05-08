---
phase: 01-foundation
plan: 03
subsystem: journal
tags: [journal, atomic-write, onedrive, idempotency, msvcrt-lock]
requires: [01-01]
provides:
  - work_journal.journal.append_day
  - work_journal.journal.resolve_onedrive_root
  - work_journal.journal.month_path
affects:
  - src/work_journal/journal/__init__.py
  - src/work_journal/journal/onedrive.py
  - src/work_journal/journal/writer.py
  - tests/test_journal.py
tech_stack:
  added: [msvcrt (stdlib), os.replace (stdlib atomic rename)]
  patterns: [read-splice-tmp-replace, line-anchored-idempotency, errno-22-retry]
key_files:
  created:
    - src/work_journal/journal/__init__.py
    - src/work_journal/journal/onedrive.py
    - src/work_journal/journal/writer.py
  modified:
    - tests/test_journal.py
decisions:
  - Use os.environ directly (case-insensitive on Windows) instead of dict(os.environ) for OneDrive env lookup
  - Lock file is sibling .md.lock (not .lock alone) to avoid colliding with other helpers
  - Idempotency check anchors with \n on both sides to defeat substring false-positives in code blocks
metrics:
  tasks_completed: 2
  files_created: 3
  files_modified: 1
  tests_added: 13
requirements_completed: [JOUR-01, JOUR-02, JOUR-03, JOUR-04, JOUR-05, JOUR-06]
---

# Phase 01 Plan 03: Atomic OneDrive Markdown Writer Summary

One-liner: Read-splice-tmp-replace journal writer for OneDrive with per-month msvcrt lock, FilesOnDemand errno-22 retry, line-anchored idempotency, and UTF-8/LF guarantees.

## What Was Built

Two modules and a test file under `src/work_journal/journal/`:

- `onedrive.py`: `resolve_onedrive_root(env=None) -> Path` (reads `%OneDriveCommercial%`, raises `OneDriveOffline` when unset or path missing) and `month_path(root, year, month) -> Path` (returns `<root>/work-journal/YYYY/MM.md` with explicit zero-padded format strings, mitigating T-1-03 path traversal). Year/month integers are bounds-checked.
- `writer.py`: `append_day(month_md, day, body_md) -> bool`. Returns True on append, False when the date header already exists. Uses an exclusive `msvcrt.locking` lock on a sibling `.md.lock` file, reads the existing file with up to 3 retries on `OSError errno 22`, splices a new section in memory, writes to a sibling `.tmp.{pid}` (UTF-8 no-BOM, LF endings, fsynced), then `os.replace` for atomic rename on the same volume.
- `__init__.py`: re-exports the public API.

## Atomic Write Contract (for downstream Plan 05 reuse)

1. `mkdir -p` the target's parent directory.
2. Acquire exclusive `msvcrt.LK_LOCK` on `<target>.lock`.
3. Read the existing file (errno-22 retry up to 3x, linear backoff `0.5 * (attempt+1)` seconds).
4. Idempotency: if `\n## YYYY-MM-DD\n` is already in the existing content (with a synthetic leading `\n` for first-line headers), return False without writing.
5. Splice the new section in memory (`\n{header}\n\n{body.rstrip()}\n` after existing content, with normalized trailing `\n`).
6. Write to `<target>.tmp.<pid>`, `flush()`, `os.fsync()`, close.
7. `os.replace(tmp, target)` — atomic on Windows when source and destination are on the same volume.
8. Release the lock in `finally` (swallowing OSError on already-released cleanup).

## Idempotency Rule

The check is `f"\n{header_line}\n" in f"\n{existing}"`. Synthetic leading `\n` ensures a header on the very first line is matched. The trailing `\n` requirement prevents false positives when the header text appears inline within prose or code blocks (verified by `test_idempotency_check_is_line_anchored`).

## FilesOnDemand Retry Policy

Only `OSError.errno == 22` (Invalid argument, raised when reading a hydrating placeholder) is retried. Up to 3 attempts total with linear backoff (`0.5s`, `1.0s`). Other OSErrors propagate to the caller and will be handled by the future failure-notify ladder.

## Lock-File Location Convention

`<month_md>.lock` (i.e., `2026/05.md.lock`) — sibling to the month file, opened in `a+b` mode for `msvcrt.locking` compatibility (binary required). Released in a `finally` block.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] OneDrive env-var lookup broken on Windows when using `dict(os.environ)`**
- Found during: Task 1 verification — 2 of 6 tests failed
- Issue: Windows env var names are case-insensitive on `os.environ` lookup, but `dict(os.environ)` stores them UPPER-CASED, so `dict(os.environ).get("OneDriveCommercial")` returned None even when the var was set
- Fix: Switched `resolve_onedrive_root` to read from `os.environ` directly when no override dict is provided; for caller-supplied dicts, use a case-insensitive scan
- Files modified: `src/work_journal/journal/onedrive.py`
- Commit: b7932e0

**2. [Rule 3 - Blocking] Package `__init__.py` imports `append_day` before Task 2 implements it**
- Found during: Task 1 setup
- Issue: The plan's Task 1 action creates `__init__.py` that re-exports `append_day` from `writer.py`, but `writer.py` doesn't exist until Task 2; without a stub, importing `work_journal.journal.onedrive` would fail because Python loads the package's `__init__.py` first
- Fix: Created a placeholder `writer.py` in Task 1 with a `NotImplementedError`-raising `append_day` shim; replaced with the real implementation in Task 2
- Files modified: `src/work_journal/journal/writer.py`
- Commit: b7932e0 (placeholder), 3257b4a (real implementation)

**3. [Rule 1 - Bug] Acceptance grep gates tripped by docstring/comment text**
- Found during: Task 2 grep verification
- Issue: The gate `grep -c "open(...,'a')" returns 0` and `grep -c 'utf-8-sig' returns 0` both failed because the literals appeared inside a docstring and a comment that explicitly explained what we DON'T do
- Fix: Reworded the docstring/comment to remove the literal forbidden tokens while preserving the explanation
- Files modified: `src/work_journal/journal/writer.py`
- Commit: 3257b4a

## Tests

13 tests in `tests/test_journal.py`, all passing:

- JOUR-06 root discovery (3): env set, env unset, env points to nonexistent path
- JOUR-01 path layout (3): format, zero-padding, invalid month rejection
- JOUR-01..05 writer (7): atomic write, idempotent same-date, kill-mid-write fault injection, monthly filename via writer, UTF-8/no-BOM/LF, FilesOnDemand errno-22 retry, line-anchored idempotency

Full test suite (`uv run pytest -q`): 19 passed.

## Threat Mitigations Verified

- T-1-03 (path traversal): `month_path` uses `f"{year:04d}"`/`f"{month:02d}"` and rejects out-of-range month/year with `ValueError`
- T-1-11 (partial-write on crash): `test_kill_mid_write_no_partial` simulates `os.replace` raising and asserts the original file is byte-identical
- T-1-12 (concurrent writer corruption): `msvcrt.LK_LOCK` exclusive lock acquired before any read/write
- T-1-13 (FilesOnDemand stuck hydrating): `test_onedrive_placeholder_handled` injects 2 `errno=22` failures and asserts the 3rd attempt succeeds

## Self-Check: PASSED

- src/work_journal/journal/__init__.py: FOUND
- src/work_journal/journal/onedrive.py: FOUND
- src/work_journal/journal/writer.py: FOUND
- tests/test_journal.py: FOUND
- Commit b7932e0: FOUND
- Commit 3257b4a: FOUND
- All 13 plan tests + 6 prior-plan tests passing (19 total)
