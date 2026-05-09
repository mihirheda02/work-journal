# Plan 02-03: ADO Source — SUMMARY

**Status:** COMPLETE
**Phase:** 02-sources
**Plan:** 02-03
**Date:** 2026-05-09

## What Was Built

`src/work_journal/sources/ado.py` (569 lines) — `ADOSource` adapter implementing the Source protocol and emitting three `ActivityItem` kinds:

- **`ado_pr_authored`** (ADO-01) — PRs authored by the user, deduped across active/abandoned/completed status queries
- **`ado_pr_reviewed`** (ADO-02) — PRs reviewed by the user, split per-thread (D-17), drive-by approvals dropped (D-12)
- **`ado_workitem`** (ADO-03) — Work items via WIQL with continuation pagination

Auth uses the Entra resource scope `499b84ac-1321-427f-aa17-267ca6975798/.default` via shared `sources/_http.py` (no PATs). Honors `x-ms-continuationtoken` for multi-page queries (ADO-04). 429 with `Retry-After` is honored with exponential backoff via the shared HTTP wrapper.

A failing fetch returns `FetchResult(items=[], fetch_status="failed", error=...)` — never raises (SC-5).

## Files

- **Created:** `src/work_journal/sources/ado.py`
- **Modified:** `tests/sources/test_ado.py` (9 stubs promoted to active tests)

## Tests

`pytest tests/sources/test_ado.py` → **9 passed in 4.50s**

## Requirements Satisfied

- ADO-01: PRs authored
- ADO-02: PRs reviewed (per-thread, drive-by drops)
- ADO-03: Work items
- ADO-04: Continuation-token pagination

## Notes

The agent that wrote this code (`worktree-agent-a099581172888ed6a`) hit Bash sandbox restrictions and could not commit or run pytest itself. The orchestrator validated the tests (9 passed) and committed the feat + this SUMMARY on its behalf.

## Commits

- `9e51445` — feat(02-03): implement ADO source (PRs authored, PRs reviewed, work items)
- (this commit) — docs(02-03): complete ADO source plan
