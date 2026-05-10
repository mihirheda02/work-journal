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
    """Apply Layer-1 cross-cutting drops; return FilterReport for downstream layers.

    - Failed-source FetchResult is passed through unchanged (preserves error envelope).
    - coding_session items are dropped per D-01 substantive floor; other kinds pass through.
    - ActivityItem is frozen — items are kept or dropped, never mutated.
    """
    per_source: dict[str, FetchResult] = {}
    layer1_dropped_by_source: dict[str, dict[str, int]] = {}

    for source_name, result in harvest_results.items():
        # Failed-source short-circuit — preserve error envelope verbatim.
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
        # raw = kept + all drops (source-level + Layer-1). Take the max of the
        # source's reported raw_count and our own count to be defensive against
        # sources that may have already accounted for Layer-1-eligible items.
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
    return FilterReport(
        per_source=per_source, dropped_layer1=layer1_dropped_by_source
    )
