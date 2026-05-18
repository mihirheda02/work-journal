---
phase: 03-filter-summarize
plan: 01
type: execute
wave: 1
depends_on: []
files_modified:
  - src/work_journal/filter/__init__.py
  - src/work_journal/filter/inclusion.py
  - src/work_journal/filter/report.py
  - tests/phase3/__init__.py
  - tests/phase3/conftest.py
  - tests/phase3/test_filter_ado.py
  - tests/phase3/test_filter_sessions.py
  - tests/phase3/test_filter_report.py
  - tests/phase3/test_empty_day.py
autonomous: true
requirements: [FILT-01, FILT-05]
must_haves:
  truths:
    - "Layer-1 filter drops trivial coding sessions per D-01 (prompt_count<3 AND no files_modified AND no commands_run)"
    - "Layer-1 filter drops drive-by ADO PR approvals (no comments / words below threshold) — already trimmed at source layer; Layer-1 enforces cross-cutting floor"
    - "FilterReport carries per-source raw_count, kept_count, and dropped_breakdown for downstream rendering (SUMM-04 status header)"
    - "Empty-day flag (kept_total==0) is exposed so summarize layer can short-circuit before invoking Copilot CLI"
    - "ActivityItem instances are never mutated — frozen dataclass invariant preserved (keep-or-drop only)"
  artifacts:
    - path: "src/work_journal/filter/inclusion.py"
      provides: "filter_harvest(harvest_results) -> FilterReport"
      min_lines: 60
    - path: "src/work_journal/filter/report.py"
      provides: "FilterReport dataclass with per_source dict and is_empty_day property"
      min_lines: 25
    - path: "tests/phase3/conftest.py"
      provides: "Shared fixtures: sample ActivityItems for ado/claude/copilot, FetchResult builder"
      min_lines: 40
  key_links:
    - from: "src/work_journal/filter/inclusion.py"
      to: "src/work_journal/sources/base.py (ActivityItem, FetchResult, FetchStats)"
      via: "from work_journal.sources.base import ..."
      pattern: "from work_journal\\.sources\\.base import"
    - from: "src/work_journal/filter/inclusion.py"
      to: "structlog event namespace 'filter.drop'"
      via: "log.info('filter.drop', source=..., kind=..., reason=...)"
      pattern: "filter\\.drop"
---

<objective>
Build Layer-1 deterministic filter for Phase 3. Consumes the `dict[str, FetchResult]` shape that `sources/harvest.py` produces and returns a `FilterReport` carrying per-source kept items, raw/kept counts, and dropped-reason breakdown. Empty-day signal exposed for downstream short-circuit (FILT-05). Wave 0 test scaffolding lives here so Plans 02/03 can run their tests.

Purpose: All cross-cutting drops (substantive floors that span sources) live in one place; per-source drops already happened in Phase 2 (D-12, D-13). The FilterReport is the data contract that the renderer (Plan 02) and CLI (Plan 03) consume.

Output: `src/work_journal/filter/{__init__.py, inclusion.py, report.py}`, `tests/phase3/{__init__.py, conftest.py, test_filter_ado.py, test_filter_sessions.py, test_filter_report.py, test_empty_day.py}`.
</objective>

<execution_context>
@$HOME/.claude/get-shit-done/workflows/execute-plan.md
@$HOME/.claude/get-shit-done/templates/summary.md
</execution_context>

<context>
@.planning/phases/03-filter-summarize/03-CONTEXT.md
@.planning/phases/03-filter-summarize/03-PATTERNS.md
@.planning/phases/03-filter-summarize/03-VALIDATION.md
@src/work_journal/sources/base.py
@src/work_journal/sources/ado.py
@src/work_journal/sources/claude.py
@src/work_journal/sources/harvest.py
@src/work_journal/obs/__init__.py
@tests/sources/conftest.py
</context>

<interfaces>
From `src/work_journal/sources/base.py` (DO NOT mutate — frozen):
- `ActivityItem` — `@dataclass(frozen=True)` with fields `kind: ActivityKind`, `source: str`, `occurred_at: datetime`, `payload: dict[str, Any]`
- `ActivityKind` — Literal `"pr_authored" | "pr_review" | "work_item" | "coding_session"`
- `FetchResult(items: list[ActivityItem], stats: FetchStats)`
- `FetchStats(source_name, raw_count, kept_count, dropped_breakdown: dict[str,int], fetch_status: Literal["ok","failed"], error: str|None)`

From `src/work_journal/sources/claude.py` payload shape for `coding_session`:
- `prompt_count: int`
- `files_modified: list[str]`
- `commands_run: list[str]`
- `project_path: str`
- `intent: str` (truncated 500 chars)
</interfaces>

<tasks>

<task type="auto">
  <name>Task 1: Wave 0 test scaffolding (tests/phase3/ + conftest fixtures)</name>
  <read_first>
    - tests/sources/conftest.py (analog — copy fixture style)
    - tests/sources/test_claude.py (analog — fixture usage)
    - src/work_journal/sources/base.py (ActivityItem, FetchResult, FetchStats shape)
  </read_first>
  <files>tests/phase3/__init__.py, tests/phase3/conftest.py</files>
  <action>
Create `tests/phase3/__init__.py` (empty).

Create `tests/phase3/conftest.py` with these pytest fixtures (mirror `tests/sources/conftest.py` style — `from __future__ import annotations`, `import datetime as dt`, `from datetime import timezone`):

1. `frozen_window` — returns `(start_utc, end_utc)` tuple for 2026-05-08 UTC day.
2. `make_activity_item` — factory function fixture: `make_activity_item(kind, source, payload, occurred_at=None)` returning a frozen `ActivityItem`. Default `occurred_at` is start of frozen_window.
3. `make_fetch_result` — factory: `make_fetch_result(source_name, items, dropped=None, status="ok")` returning a `FetchResult` whose `FetchStats.raw_count = len(items) + sum(dropped.values())` and `kept_count = len(items)`.
4. `sample_substantive_session` — a `coding_session` ActivityItem with `payload={"prompt_count": 8, "files_modified": ["a.py","b.py"], "commands_run": ["pytest"], "project_path": "work-journal", "intent": "fix retry"}`.
5. `sample_trivial_session` — a `coding_session` with `payload={"prompt_count": 1, "files_modified": [], "commands_run": [], "project_path": "scratch", "intent": "asked a question"}` (must be dropped by D-01).
6. `sample_pr_authored` — `pr_authored` item with `payload={"pr_id": 12345, "title": "fix x", "url": "https://dev.azure.com/.../12345"}`.
7. `sample_pr_review_substantive` — `pr_review` with `payload={"pr_id": 12340, "total_words_by_user": 45, "threads": [...]}`.
8. `sample_work_item` — `work_item` with `payload={"work_item_id": 999, "title": "ship feature"}`.
9. `mock_copilot_subprocess` — fixture returning a `monkeypatch` helper that swaps `work_journal.summarize.copilot.subprocess.run` to a `lambda *a, **kw: subprocess.CompletedProcess(args=a[0], returncode=0, stdout='```json\\n{"prompt_version":"daily_v1","bullets":[]}\\n```\\n', stderr="")`. (Stub — real wiring used by Plan 02 tests; declare here so signature is known.)

Imports: `from work_journal.sources.base import ActivityItem, FetchResult, FetchStats`.
  </action>
  <verify>
    <automated>python -m pytest tests/phase3/conftest.py --collect-only -q</automated>
  </verify>
  <acceptance_criteria>
    - `grep -c '^def\|^@pytest.fixture' tests/phase3/conftest.py` >= 9 (9 fixtures)
    - `grep -q 'sample_trivial_session' tests/phase3/conftest.py`
    - `grep -q 'mock_copilot_subprocess' tests/phase3/conftest.py`
    - `python -m pytest tests/phase3/ --collect-only -q` exits 0 (no collection errors)
  </acceptance_criteria>
  <done>tests/phase3/conftest.py defines all 9 fixtures and pytest can collect tests in tests/phase3/ without import errors.</done>
</task>

<task type="auto" tdd="true">
  <name>Task 2: FilterReport dataclass (filter/report.py + filter/__init__.py)</name>
  <read_first>
    - src/work_journal/sources/base.py (FetchResult / FetchStats analog)
    - .planning/phases/03-filter-summarize/03-CONTEXT.md (D-09, D-14, D-15 — status-header data points and empty-day trigger)
  </read_first>
  <behavior>
    - `FilterReport(per_source: dict[str, FetchResult], dropped_layer1: dict[str, dict[str,int]])` is constructable
    - `FilterReport.kept_total` returns sum of `kept_count` across all per_source FetchResult.stats
    - `FilterReport.is_empty_day` returns True iff `kept_total == 0`
    - `FilterReport.status_line()` returns one-line italic markdown matching D-09 shape: `_ADO: <raw> raw → <kept> substantive | Sessions: <raw> → <kept> substantive_` (sessions = claude+copilot combined)
    - Test (test_filter_report.py): empty input -> is_empty_day True, status_line contains "0→0" or "0 → 0" form
  </behavior>
  <files>src/work_journal/filter/__init__.py, src/work_journal/filter/report.py, tests/phase3/test_filter_report.py</files>
  <action>
Create `src/work_journal/filter/__init__.py` — empty package marker.

Create `src/work_journal/filter/report.py`:

```python
from __future__ import annotations
from dataclasses import dataclass, field
from work_journal.sources.base import FetchResult

@dataclass(frozen=True)
class FilterReport:
    per_source: dict[str, FetchResult]   # source_name -> filtered FetchResult
    dropped_layer1: dict[str, dict[str, int]]  # source_name -> {reason: count} added by Layer-1

    @property
    def kept_total(self) -> int:
        return sum(r.stats.kept_count for r in self.per_source.values())

    @property
    def is_empty_day(self) -> bool:
        return self.kept_total == 0

    def status_line(self) -> str:
        # D-09: combine claude+copilot under "Sessions"; ADO standalone.
        ado = self.per_source.get("ado")
        claude = self.per_source.get("claude")
        copilot = self.per_source.get("copilot")
        ado_raw = ado.stats.raw_count if ado else 0
        ado_kept = ado.stats.kept_count if ado else 0
        sess_raw = (claude.stats.raw_count if claude else 0) + (copilot.stats.raw_count if copilot else 0)
        sess_kept = (claude.stats.kept_count if claude else 0) + (copilot.stats.kept_count if copilot else 0)
        return f"_ADO: {ado_raw}→{ado_kept} substantive | Sessions: {sess_raw}→{sess_kept} substantive_"
```

Create `tests/phase3/test_filter_report.py` — tests:
- `test_empty_report_is_empty_day` — empty per_source -> `is_empty_day is True`
- `test_kept_total_sums_across_sources` — three sources with kept counts 2, 0, 1 -> kept_total == 3
- `test_status_line_contains_ado_and_sessions` — assert "ADO" and "Sessions" both substrings; assert raw→kept counts present
- `test_status_line_combines_claude_and_copilot` — claude kept=2, copilot kept=1 -> status_line contains "Sessions: 3→3" (or "→3 substantive")
  </action>
  <verify>
    <automated>python -m pytest tests/phase3/test_filter_report.py -x -q</automated>
  </verify>
  <acceptance_criteria>
    - `grep -q 'class FilterReport' src/work_journal/filter/report.py`
    - `grep -q 'is_empty_day' src/work_journal/filter/report.py`
    - `grep -q 'def status_line' src/work_journal/filter/report.py`
    - `python -m pytest tests/phase3/test_filter_report.py -x -q` exits 0 with 4 tests passing
  </acceptance_criteria>
  <done>FilterReport defined; all 4 unit tests pass.</done>
</task>

<task type="auto" tdd="true">
  <name>Task 3: Layer-1 filter (filter/inclusion.py + tests)</name>
  <read_first>
    - src/work_journal/sources/ado.py (lines 200-230 — drop-with-reason accumulator and FetchStats rebuild)
    - src/work_journal/sources/claude.py (lines 219-251 — coding_session payload shape)
    - src/work_journal/sources/harvest.py (lines 49-70 — per-source iteration)
    - .planning/phases/03-filter-summarize/03-CONTEXT.md (D-01, D-04 — substantive floor for coding_session)
    - src/work_journal/obs/__init__.py
  </read_first>
  <behavior>
    - `filter_harvest(harvest_results: dict[str, FetchResult]) -> FilterReport` accepts harvest dict shape
    - For each `coding_session` ActivityItem: drop iff `payload.get("prompt_count", 0) < 3 AND not payload.get("files_modified") AND not payload.get("commands_run")` — log `event="filter.drop", source=..., kind="coding_session", reason="session_below_substantive_floor"` and increment `dropped["session_below_substantive_floor"]`
    - For non-`coding_session` items: KEEP all (per Phase 2 D-12/D-13 source-local drops already ran; cross-cutting word-count thresholds for PR-review and work-item already enforced at source layer per D-19)
    - Items NEVER mutated (frozen dataclass)
    - Output FetchResult per source: `items` is the kept subset; `stats.raw_count` preserved from input (kept + new layer-1 drops + original source drops summed); `stats.kept_count = len(kept_items)`; `stats.dropped_breakdown` is `original_dropped | layer1_dropped` merged dict
    - Test: trivial session dropped, substantive session kept, PR/WI items pass through, empty input -> empty FilterReport with is_empty_day True
    - Failed-source FetchResult (`fetch_status="failed"`) passes through unchanged (no items to filter; preserve error)
  </behavior>
  <files>src/work_journal/filter/inclusion.py, tests/phase3/test_filter_sessions.py, tests/phase3/test_filter_ado.py, tests/phase3/test_empty_day.py</files>
  <action>
Create `src/work_journal/filter/inclusion.py`:

```python
"""Layer-1 deterministic filter (FILT-01..05).

Cross-cutting drops layered on top of Phase 2 source-local drops. Currently
enforces only the coding_session substantive floor (CONTEXT D-01); other
ActivityKinds pass through because their thresholds (PR-review words >=20,
work-item comment words >=15) are already enforced at the source layer
(Phase 2 D-19).

API: filter_harvest(harvest_results) -> FilterReport (keep-or-drop only;
ActivityItem is frozen — never mutated).
"""
from __future__ import annotations

from work_journal.filter.report import FilterReport
from work_journal.obs import get_logger
from work_journal.sources.base import ActivityItem, FetchResult, FetchStats

log = get_logger(__name__)


def _is_trivial_session(item: ActivityItem) -> bool:
    """D-01: drop coding_session iff prompt_count<3 AND no files_modified AND no commands_run."""
    if item.kind != "coding_session":
        return False
    p = item.payload
    return (
        p.get("prompt_count", 0) < 3
        and not p.get("files_modified")
        and not p.get("commands_run")
    )


def _bump(d: dict[str, int], reason: str) -> None:
    d[reason] = d.get(reason, 0) + 1


def filter_harvest(harvest_results: dict[str, FetchResult]) -> FilterReport:
    per_source: dict[str, FetchResult] = {}
    layer1_dropped_by_source: dict[str, dict[str, int]] = {}

    for source_name, result in harvest_results.items():
        # Failed-source short-circuit — preserve error envelope.
        if result.stats.fetch_status == "failed":
            per_source[source_name] = result
            layer1_dropped_by_source[source_name] = {}
            continue

        kept: list[ActivityItem] = []
        layer1_dropped: dict[str, int] = {}

        for item in result.items:
            if _is_trivial_session(item):
                _bump(layer1_dropped, "session_below_substantive_floor")
                log.info(
                    "filter.drop",
                    source=source_name,
                    kind=item.kind,
                    reason="session_below_substantive_floor",
                )
                continue
            kept.append(item)

        merged_dropped = {**result.stats.dropped_breakdown, **layer1_dropped}
        # Sum new drops into raw_count if source didn't already include them
        new_raw = len(kept) + sum(merged_dropped.values())
        per_source[source_name] = FetchResult(
            items=kept,
            stats=FetchStats(
                source_name=result.stats.source_name,
                raw_count=max(result.stats.raw_count, new_raw),
                kept_count=len(kept),
                dropped_breakdown=merged_dropped,
                fetch_status="ok",
                error=None,
            ),
        )
        layer1_dropped_by_source[source_name] = layer1_dropped

    log.info(
        "filter.summary",
        kept_total=sum(r.stats.kept_count for r in per_source.values()),
        sources=list(per_source.keys()),
    )
    return FilterReport(per_source=per_source, dropped_layer1=layer1_dropped_by_source)
```

Create `tests/phase3/test_filter_sessions.py`:
- `test_trivial_session_dropped` — input has 1 trivial session (claude); after filter, kept_count==0 and dropped_breakdown contains `session_below_substantive_floor: 1`
- `test_substantive_session_kept` — single-shot session (prompt_count=1 BUT files_modified=["x.py"]) is KEPT (D-04 — files_modified saves it)
- `test_session_with_only_commands_kept` — prompt_count=1, no files, commands_run=["git push"] -> KEPT
- `test_high_prompt_count_session_kept` — prompt_count=5, no files, no commands -> KEPT
- `test_filter_does_not_mutate_input` — pass an item, assert it is the SAME object (`is` check) in the kept list; assert original FetchResult.items list is unchanged length

Create `tests/phase3/test_filter_ado.py`:
- `test_pr_authored_passes_through` — PR-authored item -> kept (Layer-1 has no drops for this kind)
- `test_pr_review_passes_through` — substantive PR-review (already source-filtered) -> kept
- `test_work_item_passes_through` — work_item -> kept
- `test_drive_by_already_dropped_at_source` — comment: source returned FetchResult with `dropped_breakdown={"drive_by_no_comment": 3}` and items=[]; after filter, those drops are preserved in merged dropped_breakdown
- `test_failed_source_passes_through_unchanged` — input FetchResult with `fetch_status="failed"` and `error="500"` is returned identical (same object or equal)

Create `tests/phase3/test_empty_day.py`:
- `test_empty_harvest_yields_empty_day` — `filter_harvest({})` -> FilterReport with kept_total==0 and is_empty_day True
- `test_all_dropped_yields_empty_day` — single trivial session in claude -> after filter, kept_total==0 and is_empty_day True
- `test_one_kept_item_yields_non_empty_day` — one PR-authored item -> is_empty_day False
- `test_failed_source_alone_is_empty_day` — only a failed FetchResult present -> kept_total==0 and is_empty_day True (failed source has no items)
  </action>
  <verify>
    <automated>python -m pytest tests/phase3/test_filter_sessions.py tests/phase3/test_filter_ado.py tests/phase3/test_empty_day.py -x -q</automated>
  </verify>
  <acceptance_criteria>
    - `grep -q 'def filter_harvest' src/work_journal/filter/inclusion.py`
    - `grep -q 'session_below_substantive_floor' src/work_journal/filter/inclusion.py`
    - `grep -q 'event="filter.drop"\|"filter.drop"' src/work_journal/filter/inclusion.py`
    - `grep -v '^#' src/work_journal/filter/inclusion.py | grep -c 'item\.payload\s*=' ` returns 0 (no mutation)
    - `python -m pytest tests/phase3/test_filter_sessions.py tests/phase3/test_filter_ado.py tests/phase3/test_empty_day.py -x -q` exits 0 with all tests passing
    - Full suite still green: `python -m pytest -x -q` exits 0
  </acceptance_criteria>
  <done>filter_harvest implemented; all 13 unit tests pass; full project test suite remains green.</done>
</task>

</tasks>

<threat_model>
## Trust Boundaries

| Boundary | Description |
|----------|-------------|
| Phase 2 fetcher → Layer-1 filter | ActivityItem.payload is dict from external sources (ADO REST, local JSONL). Already validated/parsed at source layer; Layer-1 only reads, never executes. |

## STRIDE Threat Register

| Threat ID | Category | Component | Disposition | Mitigation Plan |
|-----------|----------|-----------|-------------|-----------------|
| T-3-01-01 | Tampering | filter/inclusion.py — payload dict access | accept | `payload.get("prompt_count", 0)` and `not payload.get("files_modified")` are read-only dict operations; no eval/exec. ActivityItem is frozen (`@dataclass(frozen=True)`) — invariant enforced at type level. |
| T-3-01-02 | Information Disclosure | structlog `event="filter.drop"` events | mitigate | Log only `source`, `kind`, `reason` — never log `payload` contents (mirrors `cli/fetch.py:19` T-02-06-03 mitigation). Citation strings (PR IDs, project paths) emitted only in summary line, not per-drop. |
| T-3-01-03 | Denial of Service | Iterating large items lists | accept | Source layer caps payloads (Phase 2 LIST_CAP — `cli/fetch.py:64`). Layer-1 is O(n) over already-bounded input. |
</threat_model>

<verification>
- Filter is pure (no IO, no subprocess): `grep -E 'open\(|subprocess|requests|httpx' src/work_journal/filter/inclusion.py` returns 0
- ActivityItem immutability respected: `grep -E '\.payload\s*\[' src/work_journal/filter/inclusion.py` returns only read-style accesses (no assignment)
- `python -m pytest tests/phase3 -x -q` passes
- Full suite: `python -m pytest -x -q` passes
</verification>

<success_criteria>
- All 5 covered requirements (FILT-01..05) verifiable via tests in tests/phase3/
- FilterReport API stable for Plan 02 (renderer) and Plan 03 (CLI) consumption
- Wave 0 test scaffolding lets Plans 02/03 write their tests without re-doing fixture work
</success_criteria>

<output>
After completion, create `.planning/phases/03-filter-summarize/03-01-SUMMARY.md` recording: filter API signature, FilterReport contract, list of drop reasons added to the namespace, test counts.
</output>
