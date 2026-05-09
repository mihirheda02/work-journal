"""Failure isolation tests for harvest_all (ROADMAP Success Criterion 5)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

import pytest

from work_journal.sources.base import ActivityItem, FetchResult, FetchStats
from work_journal.sources.harvest import harvest_all


def _ok(name: str, items: list[ActivityItem] | None = None) -> FetchResult:
    items = items or []
    return FetchResult(
        items=items,
        stats=FetchStats(
            source_name=name, raw_count=len(items), kept_count=len(items),
            dropped_breakdown={}, fetch_status="ok", error=None,
        ),
    )


def _failed(name: str, error: str) -> FetchResult:
    return FetchResult(
        items=[],
        stats=FetchStats(
            source_name=name, raw_count=0, kept_count=0,
            dropped_breakdown={}, fetch_status="failed", error=error,
        ),
    )


@dataclass
class _Stub:
    name: str
    result: FetchResult | None = None
    raises: type[BaseException] | None = None

    def fetch(self, window):
        if self.raises is not None:
            raise self.raises("boom")
        assert self.result is not None
        return self.result


@pytest.fixture
def window():
    return (
        datetime(2026, 5, 8, 0, 0, tzinfo=timezone.utc),
        datetime(2026, 5, 9, 0, 0, tzinfo=timezone.utc),
    )


def test_all_sources_ok_returns_all_results(window):
    sources = {
        "ado": _Stub("ado", result=_ok("ado")),
        "claude": _Stub("claude", result=_ok("claude")),
        "copilot": _Stub("copilot", result=_ok("copilot")),
    }
    results = harvest_all(window, sources)
    assert set(results.keys()) == {"ado", "claude", "copilot"}
    assert all(r.stats.fetch_status == "ok" for r in results.values())


def test_one_raising_source_does_not_abort_others(window):
    sources = {
        "ado": _Stub("ado", raises=RuntimeError),
        "claude": _Stub("claude", result=_ok("claude")),
        "copilot": _Stub("copilot", result=_ok("copilot")),
    }
    results = harvest_all(window, sources)
    assert results["ado"].stats.fetch_status == "failed"
    assert "RuntimeError" in (results["ado"].stats.error or "")
    assert results["claude"].stats.fetch_status == "ok"
    assert results["copilot"].stats.fetch_status == "ok"


def test_one_returning_failed_does_not_affect_others(window):
    sources = {
        "ado": _Stub("ado", result=_failed("ado", "auth gone")),
        "claude": _Stub("claude", result=_ok("claude")),
    }
    results = harvest_all(window, sources)
    assert results["ado"].stats.fetch_status == "failed"
    assert results["ado"].stats.error == "auth gone"
    assert results["claude"].stats.fetch_status == "ok"


def test_all_three_failing_returns_three_failed_results(window):
    sources = {
        "ado": _Stub("ado", raises=ValueError),
        "claude": _Stub("claude", raises=OSError),
        "copilot": _Stub("copilot", raises=KeyError),
    }
    results = harvest_all(window, sources)
    assert len(results) == 3
    assert all(r.stats.fetch_status == "failed" for r in results.values())


def test_harvest_all_never_raises_even_on_keyboard_interrupt_subclass(window):
    """Defense in depth: harvest_all catches BaseException-level surprises.
    Note: Per the harvest.py implementation we catch Exception, NOT BaseException —
    KeyboardInterrupt should still propagate so users can ctrl-C. This test verifies
    the bound: a regular Exception subclass is caught."""
    class WeirdError(Exception):
        pass
    sources = {"ado": _Stub("ado", raises=WeirdError)}
    results = harvest_all(window, sources)
    assert results["ado"].stats.fetch_status == "failed"


def test_keyboardinterrupt_propagates(window):
    """User must be able to ctrl-C out of a long harvest — we catch Exception, not BaseException."""
    sources = {"ado": _Stub("ado", raises=KeyboardInterrupt)}
    with pytest.raises(KeyboardInterrupt):
        harvest_all(window, sources)
