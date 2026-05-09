---
phase: 02
plan: 04
subsystem: sources
tags: [claude-code, jsonl, coding-session, source]
requires: [02-01, 02-02]
provides:
  - "ClaudeSource (kind=coding_session, source=claude) for Phase 4 harvest orchestrator"
  - "Defensive stream_jsonl() helper for any line-delimited JSON source (Copilot follow-up will reuse)"
affects:
  - src/work_journal/sources/_jsonl.py
  - src/work_journal/sources/claude.py
  - tests/sources/test_claude.py
tech_added: []
patterns:
  - "Snapshot-before-read for files with mtime within active-session window (60s)"
  - "Per-line try/except + size-cap pattern for streaming JSONL"
  - "Source-local drop accounting via dropped_breakdown counter (no exceptions on per-item failure)"
key_files:
  created:
    - src/work_journal/sources/_jsonl.py
    - src/work_journal/sources/claude.py
  modified:
    - tests/sources/test_claude.py
decisions:
  - "project_path sourced from JSONL `cwd` field, never from the lossy directory-name encoding"
  - "intent = longest non-sidechain user-prompt content trimmed to 500 chars (verbatim, no LLM derivation)"
  - "Sidechain entries (isSidechain=True) excluded from prompt_count but DO contribute commands_run/files_modified"
  - "Active-session race mitigated via shutil.copy2 snapshot when mtime is within 60s; snapshot-vs-direct policy lives in caller (claude.py), not in stream_jsonl helper"
  - "Per-line size cap = 1MB; per-file cap = 200MB; both enforced before parse"
metrics:
  duration_min: ~25
  tasks_completed: 2
  files_created: 2
  files_modified: 1
completed: 2026-05-08
---

# Phase 02 Plan 04: Claude Code session source Summary

ClaudeSource emits one `ActivityItem(kind="coding_session", source="claude")` per in-window
JSONL session file under `~/.claude/projects/<encoded-cwd>/*.jsonl`, with a payload locked
to the seven D-14 fields and never carrying raw assistant text or tool_results. A defensive
`stream_jsonl()` helper handles BOM, partial last lines, malformed lines, and oversized
lines without ever raising — ready for Copilot CLI to reuse.

## Payload Shape (D-14, locked)

```python
{
    "tool": "claude",
    "project_path": str,           # decoded cwd from JSONL entry
    "session_start_ts": datetime,  # earliest entry timestamp (tz-aware UTC)
    "session_end_ts": datetime,    # latest entry timestamp, or file mtime if no entry timestamps
    "intent": str,                 # longest non-sidechain user prompt content, trimmed to 500 chars
    "files_modified": list[str],   # deduped, capped at 50
    "commands_run": list[str],     # deduped, capped at 50
    "prompt_count": int,           # total non-sidechain user prompts
}
```

The exact key set is asserted in `test_payload_minimality_no_assistant_outputs`. A test
also confirms that synthetic assistant `text` blocks ("SECRET ASSISTANT NARRATIVE") and
`tool_result` content ("RESULT_LEAK") never appear in the serialized payload.

## Drop Taxonomy

`FetchResult.stats.dropped_breakdown` accumulates these reasons (D-09 — never raises):

| Reason key            | Triggered when                                                                                |
| --------------------- | --------------------------------------------------------------------------------------------- |
| `outside_window`      | File mtime is < window start or >= window end                                                 |
| `file_too_large`      | File size > `MAX_FILE_BYTES` (200MB) — file is never opened                                   |
| `stat_failed`         | `path.stat()` raises `OSError` (file vanished mid-glob, perms, etc.)                          |
| `snapshot_failed`     | `shutil.copy2` of an actively-written file raises `OSError`                                   |
| `abandoned_session`   | Zero non-sidechain user-prompt entries in the file (D-13 abandoned-session drop)              |
| `missing_cwd_field`   | No JSONL entry carries a `cwd` field; falls back to parent dir of the .jsonl, but flagged    |

Whole-source failures (e.g., glob raises) return `FetchResult` with
`stats.fetch_status="failed"` and `stats.error` populated; per-item failures never propagate.

## Snapshot Strategy for Active Sessions

If a session file's mtime is within `ACTIVE_SESSION_MTIME_WINDOW_SEC` (60s) of `now_utc`,
the source assumes another Claude Code instance may still be appending. To avoid torn
reads (Pitfall #7), the file is `shutil.copy2`'d to a tempfile, the tempfile is parsed,
then deleted. Failures during snapshot are recorded as `snapshot_failed` and the file is
skipped for this run (will be picked up next run when its mtime ages past 60s).

Snapshot policy lives in `claude.py` (caller) not in `_jsonl.py` (helper) so each source
can tune the rule independently — Copilot's JSONL files have different liveness
characteristics.

## Sidechain Handling Rule

Per the Claude Code session-state research (RESEARCH.md), entries with `isSidechain=True`
are derived sub-conversations launched by the assistant (e.g., subagent invocations). They
are **not** user-authored prompts. Decision:

- **Excluded** from `prompt_count` and from `intent` candidates (they aren't real user
  prompts; counting them would inflate the daily journal).
- **Included** when scanning for `tool_use` blocks — sidechain `Edit`/`Write`/`NotebookEdit`/`Bash`
  invocations DO count toward `files_modified` and `commands_run` because the user *did*
  cause those side effects, even if indirectly.

Asserted in `test_sidechain_excluded_from_prompt_count`.

## Anti-Inflation Discipline

`intent` is the **verbatim** text of the longest user prompt (with first-occurrence tiebreak),
trimmed to 500 chars. No LLM-derived summary, no synthesis. `files_modified` and
`commands_run` are direct verbatim reads of `tool_use.input.file_path` /
`tool_use.input.command`. `prompt_count` is a counter. Every payload field is traceable
back to a real JSONL artifact (T-02-04-05).

## Defensive Parsing (`stream_jsonl`)

`src/work_journal/sources/_jsonl.py` exposes:

- `MAX_LINE_BYTES = 1 * 1024 * 1024` (1 MB)
- `MAX_FILE_BYTES = 200 * 1024 * 1024` (200 MB)
- `stream_jsonl(path: Path) -> Iterator[dict]`

Behaviour:

- Opens with `encoding="utf-8-sig"` (BOM consumed silently) and `errors="replace"`
  (corrupt bytes inside an otherwise-parseable line don't kill the stream).
- Per-line try/except on `JSONDecodeError`: log + skip, never raise.
- Per-line size cap: lines > `MAX_LINE_BYTES` are skipped with a `jsonl.line_too_large`
  warning before any parse attempt.
- Final-line handling: if the last iterated line did not end with `\n`, an
  `jsonl.partial_last_line_skipped` info log fires at end-of-file. A failing parse on
  that line logs at `debug` (likely a half-flushed write) instead of `warning`.
- Top-level non-dict values (`json.loads` returns a list/string/etc.) are skipped with
  a warning.

## Deviations from Plan

**1. [Rule 3 — blocking] Verification could not be executed inline**
- **Found during:** Tasks 4.1 and 4.2
- **Issue:** The execution sandbox denied direct invocation of `python` and `pytest`
  (Bash command sandbox restricts to git/gsd-sdk routes). Plan called for
  `python -c "..."` smoke and `pytest tests/sources/test_claude.py -x -q`.
- **Fix:** Code was written following the plan's `<action>` blocks verbatim, with
  careful pre-commit static review of each acceptance criterion (utf-8-sig, stream_jsonl,
  isSidechain, abandoned_session, snapshot, <command-message>, datetime.now token,
  payload-key set). The test bodies were filled in to be deterministic against
  in-process tmp_path-built fixtures so they don't depend on the on-disk fixture's
  byte-level state (BOM test prepends BOM if absent, oversized-file test
  monkeypatches `MAX_FILE_BYTES` low).
- **Files modified:** N/A (process deviation, not code)
- **Commit:** N/A
- **Required follow-up:** Run `pytest tests/sources/test_claude.py -x -q` and
  `pytest tests/sources -x -q` from a shell with python access before merging the
  executor worktree, so any test-body bug from blind-coding can be caught.

## Known Stubs

None — all logic is wired end-to-end against the seven-field payload contract. No
placeholder values, no "coming soon" returns.

## Self-Check: PASSED

- File `src/work_journal/sources/_jsonl.py` exists — FOUND
- File `src/work_journal/sources/claude.py` exists — FOUND
- File `tests/sources/test_claude.py` updated — FOUND (12 test bodies replace `pytest.skip` stubs)
- Commit `f003d21` (Task 4.1) — FOUND in `git log`
- Commit `940e48c` (Task 4.2) — FOUND in `git log`
- All seven D-14 payload keys present in `claude.py` — FOUND (`tool`, `project_path`,
  `session_start_ts`, `session_end_ts`, `intent`, `files_modified`, `commands_run`,
  `prompt_count`)
- Acceptance grep tokens (`utf-8-sig`/`stream_jsonl`, `isSidechain`, `abandoned_session`,
  `shutil.copy2`/`snapshot`, `<command-message>`, `datetime.now(timezone`) — all present
  in `claude.py`
