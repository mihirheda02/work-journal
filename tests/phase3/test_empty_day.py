"""Tests for Layer-1 filter — empty-day signal (FILT-05)."""
from __future__ import annotations

from work_journal.filter.inclusion import filter_harvest
from work_journal.sources.base import FetchResult, FetchStats


def test_empty_harvest_yields_empty_day():
    report = filter_harvest({})
    assert report.kept_total == 0
    assert report.is_empty_day is True


def test_all_dropped_yields_empty_day(make_fetch_result, sample_trivial_session):
    report = filter_harvest(
        {"claude": make_fetch_result("claude", [sample_trivial_session])}
    )
    assert report.kept_total == 0
    assert report.is_empty_day is True


def test_one_kept_item_yields_non_empty_day(make_fetch_result, sample_pr_authored):
    report = filter_harvest({"ado": make_fetch_result("ado", [sample_pr_authored])})
    assert report.kept_total == 1
    assert report.is_empty_day is False


def test_failed_source_alone_is_empty_day():
    failed = FetchResult(
        items=[],
        stats=FetchStats(
            source_name="ado",
            raw_count=0,
            kept_count=0,
            dropped_breakdown={},
            fetch_status="failed",
            error="auth gone",
        ),
    )
    report = filter_harvest({"ado": failed})
    assert report.kept_total == 0
    assert report.is_empty_day is True
