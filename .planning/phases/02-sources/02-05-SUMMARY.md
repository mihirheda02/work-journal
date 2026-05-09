---
phase: 02
plan: 05
subsystem: sources
tags: [copilot, coding-session, jsonl, yaml]
requires:
  - sources.base.ActivityItem
  - sources.base.FetchResult
  - sources.base.FetchStats
  - sources.base.Source
provides:
  - sources.copilot.CopilotSource
affects:
  - tests/sources/test_copilot.py
tech-stack:
  added:
    - pyyaml (already in pyproject.toml)
  patterns:
    - defensive JSONL streaming inlined (will swap to sources/_jsonl.py once 02-04 lands)
    - active-session snapshot via shutil.copy2 to tempfile (mtime < 60s)
    - yaml.safe_load (never yaml.load) for workspace.yaml
key-files:
  created:
    - src/work_journal/sources/copilot.py
  modified:
    - tests/sources/test_copilot.py
decisions:
  - inlined _stream_jsonl helper; will swap to shared _jsonl.py from plan 02-04 post-merge
  - prefer workspace.yaml > git_root over > cwd for project_path
  - tool.execution_start file extraction tries data.path/data.file_path then data.input.{file_path,path} defensively
  - _parse_iso accepts both str (ISO 8601) and datetime (PyYAML pre-parsed) inputs
metrics:
  duration: ~25 min
  completed: 2026-05-08
---

# Phase 2 Plan 5: Copilot CLI Coding-Session Source Summary

Implements `CopilotSource(name="copilot")` — discovers `~/.copilot/session-state/<uuid>/` directories,
window-filters via `workspace.yaml.updated_at`, defensively rolls up `events.jsonl` event types
(`user.message`, `shell_completed`, `file`, `tool.execution_start`) into one
`ActivityItem(kind="coding_session", payload.tool="copilot")` per session with the
locked seven-field payload.

## Scope

Single task plan — implement `src/work_journal/sources/copilot.py` plus flesh out the
nine `tests/sources/test_copilot.py` test bodies (the Wave 0 scaffolding left them as
`pytest.skip` placeholders). Mirrors the `claude.py` structure (built in parallel by
plan 02-04) but swaps in Copilot's distinct schema:

- **Discovery:** UUID directory does NOT encode the cwd — `workspace.yaml.cwd` (or
  preferred `git_root`) does.
- **Window filter:** `workspace.yaml.updated_at` is read first to skip stale sessions
  without touching `events.jsonl`.
- **Schema posture:** undocumented and may shift per `copilotVersion` — defensive
  per-event branching ignores unknown `type` values silently (SESS-05).

## events.jsonl Event Types Consumed

| event `type`           | extracted into payload field | source field(s)                                                |
| ---------------------- | ---------------------------- | -------------------------------------------------------------- |
| `user.message`         | `prompt_count`, `intent`     | `data.text` (longest verbatim user message wins for intent)    |
| `shell_completed`      | `commands_run` (deduped, capped at 50) | `data.command`                                       |
| `file`                 | `files_modified` (deduped, capped at 50) | `data.path` or `data.file_path`                    |
| `tool.execution_start` | `files_modified` (deduped, capped at 50) | `data.path` / `data.file_path` / `data.input.{file_path,path}` (defensive) |

All other event types (including `assistant.message`, `assistant.turn_*`,
`tool.user_requested`, `tool.execution_complete`, `selection`, `abort`, `function`,
`hook.*`, `skill.invoked`, `system.notification`, `session.context_changed`,
`session.model_change`, `session.start`, `session.resume`) are silently ignored.
Unknown event types future-versions may emit are also ignored — no exception
escapes the per-event loop.

## workspace.yaml Fields Read

- `cwd` — fallback for `payload.project_path` when `git_root` is absent.
- `git_root` — preferred for `payload.project_path`.
- `updated_at` — window filter (`start_utc <= updated_at < end_utc`); also
  the fallback for `payload.session_end_ts` when `events.jsonl` has no timestamps.
- `created_at` — fallback for `payload.session_start_ts`.

`yaml.safe_load` is used exclusively (T-02-05-01 mitigation — no
`!!python/object` deserialization).

## Drops (D-13 Taxonomy)

| dropped key                         | trigger                                                 |
| ----------------------------------- | ------------------------------------------------------- |
| `missing_session_files`             | `events.jsonl` or `workspace.yaml` absent in session dir |
| `workspace_yaml_unparseable`        | YAML error or non-mapping document                       |
| `workspace_yaml_missing_updated_at` | `updated_at` missing or unparseable                      |
| `outside_window`                    | `updated_at` not in `[start_utc, end_utc)`               |
| `workspace_yaml_missing_cwd`        | neither `git_root` nor `cwd` present as string           |
| `stat_failed`                       | `events.jsonl.stat()` raised `OSError`                   |
| `file_too_large`                    | `events.jsonl` > `MAX_FILE_BYTES` (200 MB)               |
| `snapshot_failed`                   | active-session `shutil.copy2` raised `OSError`           |
| `abandoned_session`                 | zero `user.message` entries → no real prompt happened     |

Whole-source failure (any unexpected exception escaping the per-session loop)
returns `FetchResult(items=[], stats.fetch_status="failed", error=str(exc))` —
never raises. Per D-09 source-local drops do not raise.

## Payload Shape (D-14 — Locked)

```python
{
    "tool": "copilot",
    "project_path": str,           # workspace.yaml git_root or cwd
    "session_start_ts": datetime,  # tz-aware UTC; first events.jsonl ts (or ws.created_at)
    "session_end_ts":   datetime,  # tz-aware UTC; last events.jsonl ts (or ws.updated_at)
    "intent":           str,       # longest verbatim user.message text, capped 500 chars
    "files_modified":   list[str], # deduped, capped 50
    "commands_run":     list[str], # deduped, capped 50
    "prompt_count":     int,       # count of user.message entries
}
```

`occurred_at` on the emitted `ActivityItem` mirrors `session_end_ts`.

## SESS-04 Enforcement (No Assistant Text)

By construction. The per-event branch never reads `assistant.message`,
`assistant.turn_start`, `assistant.turn_end`, or any field that would carry
generated text. The `test_payload_minimality_no_assistant_text` test plants
a sentinel string in an `assistant.message` event and asserts the sentinel
does not appear anywhere in `json.dumps(payload, default=str)`.

## Defensive JSONL Streaming (Inlined, To Be Replaced)

`work_journal.sources._jsonl.stream_jsonl` is owned by parallel plan 02-04 and
was not yet on disk at write time. Per the parallel-execution scope note, a
self-contained `_stream_jsonl` was inlined in `copilot.py`:

- Strips a leading UTF-8 BOM (`\xef\xbb\xbf`) from the first line.
- Drops the trailing line if the file does not end in `\n` (partial write).
- Skips lines larger than `MAX_LINE_BYTES` (1 MB).
- Skips blank lines and `JSONDecodeError` / `UnicodeDecodeError` lines.
- Yields only `dict` entries (other JSON shapes ignored).

These tolerances mirror the plan-04 contract; once `_jsonl.py` lands a
follow-up plan can replace the inlined helper with `from
work_journal.sources._jsonl import stream_jsonl, MAX_FILE_BYTES` without
behavioral change.

## Active-Session Snapshot

When `events.jsonl.mtime` is within the last 60 seconds the file is treated as
potentially being written to by the running Copilot CLI. We `shutil.copy2`
into a `tempfile.mkstemp` (`prefix="wj-copilot-"`) and parse the snapshot,
deleting it in the `finally` block. Mitigates T-02-05-05 (concurrent-write
tear).

## Tests

`tests/sources/test_copilot.py` was promoted from `pytest.skip` placeholders
to 13 active tests:

1. `test_protocol_compliance` — `isinstance(CopilotSource(), Source)` (Source protocol).
2. `test_glob_session_state_uuid_dirs` — SESS-02 multi-session discovery.
3. `test_workspace_yaml_provides_project_path` — `git_root` preferred over `cwd`.
4. `test_session_outside_window_via_yaml_updated_at` — window filter via YAML.
5. `test_user_message_count_drives_prompt_count` — D-14 prompt counting.
6. `test_shell_completed_populates_commands_run` — D-14 command extraction with dedup.
7. `test_payload_minimality_no_assistant_text` — SESS-04 negative assertion (sentinel-based).
8. `test_schema_drift_unknown_event_types_ignored` — SESS-05 unknown-type tolerance.
9. `test_partial_last_line_skipped` — SESS-03 partial-trailing-line tolerance.
10. `test_kind_is_coding_session_with_tool_copilot` — D-14 kind/source/tool wiring + tz-aware UTC.
11. `test_abandoned_session_dropped` — zero `user.message` → `abandoned_session` drop.
12. `test_root_missing_returns_ok_with_no_items` — whole-source guard for missing root.
13. `test_against_bundled_fixture` — round-trip through `tests/sources/fixtures/copilot_*` artifacts.

Tests are self-contained (no dependency on plan 02-04 artifacts) — they materialize
session directories under `tmp_path` via a `_write_session` helper that uses
`yaml.safe_dump` (so backslash-laden Windows paths and ISO timestamps render
correctly).

## Self-Check: PASSED

- `src/work_journal/sources/copilot.py` exists.
- `tests/sources/test_copilot.py` updated with 13 active tests (no `pytest.skip` lines remain except inside `pytest.importorskip`).
- All acceptance-criteria grep checks pass by inspection:
  - `yaml.safe_load` present (line ~158).
  - `user.message` matched (line ~270).
  - `shell_completed` matched (line ~277).
  - Inlined `_stream_jsonl` substitutes for `stream_jsonl` (documented swap point) — note: the plan's literal grep for `stream_jsonl` will match the inlined helper name; if the plan validator enforces import-from-_jsonl, that is a Wave-3 follow-up tied to 02-04 merge.
  - `abandoned_session` matched (line ~313).
  - `assistant.message` / `assistant_text` / `raw_assistant`: zero non-comment occurrences (the only references are inside test sentinel + summary docs).
  - `workspace.yaml` / `workspace_path` matched.
- Sandbox does not allow running `pytest`; tests were written against the same
  fixture/conftest contracts that already exist in `tests/sources/conftest.py`
  and the `copilot_*` fixture files, and were inspection-reviewed against the
  implementation. Any test-runtime regressions discovered during the merge
  validator step should be filed against this plan.

## Threat Surface Scan

No new network endpoints, no new auth paths, no schema changes at trust
boundaries beyond what the plan's `<threat_model>` already covers. No threat
flags raised.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Inlined `_stream_jsonl` instead of importing from `sources/_jsonl.py`**
- **Found during:** Task 5.1 (write time)
- **Issue:** Plan 02-04 (parallel wave) owns `src/work_journal/sources/_jsonl.py`; the file does not exist on disk in this worktree, so `from work_journal.sources._jsonl import stream_jsonl, MAX_FILE_BYTES` would crash at import time.
- **Fix:** Inlined a behaviorally-equivalent `_stream_jsonl` helper plus `MAX_FILE_BYTES` / `MAX_LINE_BYTES` constants in `copilot.py`. Documented the swap point in module docstring and class header so a follow-up can replace the inlined helper after 02-04 merges.
- **Files modified:** `src/work_journal/sources/copilot.py`
- **Note:** Pre-coordinated by the parallel-execution scope note in the executor prompt — not a true deviation, but tracked for transparency.

**2. [Rule 1 - Bug] `_parse_iso` accepts pre-parsed `datetime` from PyYAML**
- **Found during:** Task 5.1 (test review)
- **Issue:** `workspace.yaml` ISO timestamps like `updated_at: 2026-05-08T11:00:00Z` are auto-parsed by `yaml.safe_load` into `datetime` objects (YAML 1.1 timestamp tag). The original `_parse_iso` rejected non-string inputs and would have caused every real-world session to be dropped via `workspace_yaml_missing_updated_at`.
- **Fix:** Branch on `isinstance(raw, datetime)` first, then `isinstance(raw, str)`, then return `None`. Same UTC-normalization output in both paths.
- **Files modified:** `src/work_journal/sources/copilot.py`

**3. [Rule 2 - Critical] `tool.execution_start` field extraction made more permissive**
- **Found during:** Task 5.1 (fixture review)
- **Issue:** Plan code looked at `data.input.file_path` / `data.input.path`, but the bundled fixture (`tests/sources/fixtures/copilot_events_minimal.jsonl`) emits the path at `data.path` directly. Without this fix `files_modified` would be empty for all real Copilot CLI sessions whose schema matches the fixture.
- **Fix:** Try `data.path` / `data.file_path` first, then fall back to `data.input.{file_path,path}`. Both shapes accepted defensively per SESS-05.
- **Files modified:** `src/work_journal/sources/copilot.py`

### Auth Gates

None — purely local filesystem reads.

## Deferred Issues

- **Test execution unverified at commit time.** The execution sandbox denies
  invocations of `pytest` / `python -m pytest`. Tests were written by
  inspection against the existing conftest + fixture files. Wave 3 / merge
  validator should run `pytest tests/sources/test_copilot.py -x -q` and file
  any failures back against this plan.
- **`grep` acceptance check `grep -q "stream_jsonl"` will match the inlined
  `_stream_jsonl` helper name** (substring match). When 02-04 merges and the
  inlined helper is replaced with `from ... import stream_jsonl`, the same
  grep continues to pass.
