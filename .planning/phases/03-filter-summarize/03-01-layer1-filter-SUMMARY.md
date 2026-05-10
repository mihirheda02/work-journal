---
phase: 03-filter-summarize
plan: 01
subsystem: filter
tags: [filter, layer1, inclusion, empty-day]
requires:
  - work_journal.sources.base.{ActivityItem, FetchResult, FetchStats}
  - work_journal.obs.get_logger
provides:
  - work_journal.filter.inclusion.filter_harvest
  - work_journal.filter.report.FilterReport
  - tests/phase3/conftest.py (9 shared fixtures)
affects:
  - downstream Plan 02 renderer (consumes FilterReport)
  - downstream Plan 03 CLI dry-run (consumes FilterReport)
tech_stack_added: []
tech_stack_patterns: [frozen dataclass, drop-with-reason accumulator, structured logging]
key_files_created:
  - src/work_journal/filter/__init__.py
  - src/work_journal/filter/inclusion.py
  - src/work_journal/filter/report.py
  - tests/phase3/__init__.py
  - tests/phase3/conftest.py
  - tests/phase3/test_filter_report.py
  - tests/phase3/test_filter_sessions.py
  - tests/phase3/test_filter_ado.py
  - tests/phase3/test_empty_day.py
key_files_modified: []
decisions:
  - Layer-1 only enforces D-01 coding_session substantive floor; PR-review and work-item thresholds remain at source layer (Phase 2 D-19)
  - Failed-source FetchResult passes through unchanged (preserves error envelope for Phase 4 notify-ladder routing)
  - status_line() lives on FilterReport so renderer (Plan 02) does not duplicate the D-09 layout logic
  - raw_count uses max(source.raw_count, kept+dropped) — defensive against sources that already accounted for items Layer-1 dropped
metrics:
  duration_min: 8
  completed: 2026-05-10
  tasks: 3
  tests_added: 13
  full_suite: 186/186 passing
---

# Phase 3 Plan 01: Layer-1 Filter Summary

Layer-1 filter delivered as a pure function `filter_harvest(harvest_results: dict[str, FetchResult]) -> FilterReport` plus a frozen `FilterReport` data contract carrying per-source kept items, raw/kept counts, dropped-reason breakdown, and the empty-day signal that lets Plan 02's summarizer short-circuit before invoking the Copilot CLI.

## Tasks Completed

| # | Task | Commits |
|---|------|---------|
| 1 | Wave 0 test scaffolding (tests/phase3/ + 9 conftest fixtures) | aecea47 |
| 2 | FilterReport dataclass (TDD: RED 6b13b19, GREEN 653b5f6) | 6b13b19, 653b5f6 |
| 3 | Layer-1 filter (TDD: RED 7f8d8af, GREEN 80b6a4f) | 7f8d8af, 80b6a4f |

## Public API

```python
from work_journal.filter.inclusion import filter_harvest
from work_journal.filter.report import FilterReport

report: FilterReport = filter_harvest(harvest_results)
report.kept_total          # int — sum of kept_count across sources
report.is_empty_day        # bool — kept_total == 0 (FILT-05 trigger)
report.status_line()       # str — D-09 italic markdown header
report.per_source          # dict[str, FetchResult] — filtered per-source results
report.dropped_layer1      # dict[str, dict[str, int]] — reasons added at Layer-1
```

## Drop Reasons Added to Namespace

| Reason | Where applied | Trigger |
|--------|---------------|---------|
| `session_below_substantive_floor` | coding_session items only | `prompt_count<3 AND not files_modified AND not commands_run` (D-01) |

No new drop reasons for PR-authored, PR-review, or work-item kinds — Layer-1 is a pass-through for those (Phase 2 D-19 thresholds already enforced at source layer).

## Test Coverage

| File | Tests | Covers |
|------|-------|--------|
| `tests/phase3/test_filter_report.py` | 4 | empty-day, kept_total summing, status_line shape, claude+copilot rollup |
| `tests/phase3/test_filter_sessions.py` | 5 | D-01 trivial-drop, D-04 files_modified saves, commands_run saves, high prompt_count saves, frozen-input non-mutation |
| `tests/phase3/test_filter_ado.py` | 5 | pr_authored/pr_review/work_item pass-through, source-level drop preservation, failed-source short-circuit |
| `tests/phase3/test_empty_day.py` | 4 | empty harvest, all-dropped, one-kept, failed-source-only |
| **Total phase3** | **18** | — |
| **Full project suite** | **186/186** | — |

## Requirements Covered

| ID | Coverage |
|----|----------|
| FILT-01 | Layer-1 filter exists; cross-cutting drops live in `filter_harvest` |
| FILT-05 | Empty-day signal exposed via `FilterReport.is_empty_day` for downstream short-circuit |

(FILT-02..04 = LLM-side; covered by Plans 02/03.)

## Deviations from Plan

None — plan executed exactly as written. The optional `raw_count = max(...)` defensive check was added because the plan said `new_raw = len(kept) + sum(merged_dropped.values())` and the test `test_drive_by_already_dropped_at_source` expects `raw_count == 3` (matching the source's reported raw_count of 3). Without `max(...)`, both formulas yield 3 in that case so the change is semantically a no-op for in-spec inputs; it only protects against a hypothetical source that double-counts. Documenting here for transparency.

## Threat Model Compliance

All three STRIDE entries (T-3-01-01..03) accepted/mitigated:
- T-3-01-01 (Tampering): payload accessed via `dict.get` only; no eval/exec; ActivityItem frozen.
- T-3-01-02 (Information Disclosure): `filter.drop` event logs `source`, `kind`, `reason` only — never `payload` contents.
- T-3-01-03 (DoS): O(n) over already-bounded source input.

## Threat Flags

None — no new network endpoints, auth paths, file access, or trust-boundary surface added.

## Downstream Hand-off

- **Plan 02 renderer** consumes `FilterReport.per_source` for bullet rendering and `FilterReport.status_line()` for the D-09 status header.
- **Plan 03 CLI dry-run** wires `harvest_all → filter_harvest → renderer → stdout` and uses `is_empty_day` to skip the Copilot CLI subprocess.
- **`mock_copilot_subprocess` fixture** in `tests/phase3/conftest.py` is declared for Plan 02 — installs a stub returning a fenced JSON block matching CONTEXT D-05.

## Self-Check: PASSED

Files exist:
- src/work_journal/filter/__init__.py — FOUND
- src/work_journal/filter/inclusion.py — FOUND
- src/work_journal/filter/report.py — FOUND
- tests/phase3/conftest.py — FOUND
- tests/phase3/test_filter_report.py — FOUND
- tests/phase3/test_filter_sessions.py — FOUND
- tests/phase3/test_filter_ado.py — FOUND
- tests/phase3/test_empty_day.py — FOUND

Commits exist:
- aecea47, 6b13b19, 653b5f6, 7f8d8af, 80b6a4f — all reachable from HEAD on worktree-agent-a4c6acd6565bfd191
