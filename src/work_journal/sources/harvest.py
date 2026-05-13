"""Sequential, failure-isolated harvest across all registered sources.

Per D-21: sequential per-source, sequential within source. No asyncio fan-out.
Per D-06: Source.fetch contract is non-raising; this module is defense in depth —
if a source DOES raise (programming bug, unhandled exception), we catch it,
log it, and return a synthesized FetchResult(fetch_status='failed') so the
orchestrator (Phase 4) sees a uniform shape regardless.

Per ROADMAP Success Criterion 5: one failing source does not abort the loop.
"""
from __future__ import annotations

from datetime import datetime

from work_journal.obs import get_logger
from work_journal.sources.base import FetchResult, FetchStats, Source

log = get_logger(__name__)


def _failed_result(name: str, exc: BaseException) -> FetchResult:
    return FetchResult(
        items=[],
        stats=FetchStats(
            source_name=name,
            raw_count=0,
            kept_count=0,
            dropped_breakdown={},
            fetch_status="failed",
            error=f"{type(exc).__name__}: {exc}",
        ),
    )


def harvest_all(
    window: tuple[datetime, datetime],
    sources: dict[str, Source],
) -> dict[str, FetchResult]:
    """Run every source.fetch(window) sequentially. Never raises out.

    Returns a dict keyed by source name (matching the input dict) so the
    orchestrator can render per-source status and continue regardless of
    any individual failure.

    We catch ``Exception`` (NOT ``BaseException``) so ``KeyboardInterrupt``
    and ``SystemExit`` still propagate — the user must always be able to
    ctrl-C out of a long harvest.
    """
    results: dict[str, FetchResult] = {}
    for name, src in sources.items():
        log.info("harvest.source.start", source=name)
        try:
            result = src.fetch(window)
        except Exception as exc:  # noqa: BLE001 — defense in depth on Source.fetch contract
            log.error(
                "harvest.source.exception",
                source=name,
                error=str(exc),
                error_type=type(exc).__name__,
            )
            result = _failed_result(name, exc)
        log.info(
            "harvest.source.end",
            source=name,
            status=result.stats.fetch_status,
            kept=result.stats.kept_count,
            dropped=sum(result.stats.dropped_breakdown.values()),
            dropped_breakdown=dict(result.stats.dropped_breakdown),
        )
        results[name] = result
    return results
