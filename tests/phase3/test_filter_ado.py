"""Tests for Layer-1 filter — ADO pass-through (no Layer-1 drops for ADO kinds)."""
from __future__ import annotations

from work_journal.filter.inclusion import filter_harvest
from work_journal.sources.base import FetchResult, FetchStats


def test_pr_authored_passes_through(make_fetch_result, sample_pr_authored):
    report = filter_harvest({"ado": make_fetch_result("ado", [sample_pr_authored])})
    assert report.per_source["ado"].stats.kept_count == 1
    assert report.per_source["ado"].items[0] is sample_pr_authored


def test_pr_review_passes_through(make_fetch_result, sample_pr_review_substantive):
    report = filter_harvest(
        {"ado": make_fetch_result("ado", [sample_pr_review_substantive])}
    )
    assert report.per_source["ado"].stats.kept_count == 1


def test_work_item_passes_through(make_fetch_result, sample_work_item):
    report = filter_harvest({"ado": make_fetch_result("ado", [sample_work_item])})
    assert report.per_source["ado"].stats.kept_count == 1


def test_drive_by_already_dropped_at_source(make_fetch_result):
    # Source returned no kept items but recorded 3 drive-by drops
    fr = make_fetch_result("ado", [], dropped={"drive_by_no_comment": 3})
    report = filter_harvest({"ado": fr})
    assert report.per_source["ado"].stats.kept_count == 0
    # Source-level drops preserved in merged breakdown
    assert (
        report.per_source["ado"].stats.dropped_breakdown.get("drive_by_no_comment")
        == 3
    )
    # raw_count preserves source's view
    assert report.per_source["ado"].stats.raw_count == 3


def test_failed_source_passes_through_unchanged():
    failed = FetchResult(
        items=[],
        stats=FetchStats(
            source_name="ado",
            raw_count=0,
            kept_count=0,
            dropped_breakdown={},
            fetch_status="failed",
            error="HTTP 500",
        ),
    )
    report = filter_harvest({"ado": failed})
    out = report.per_source["ado"]
    assert out is failed
    assert out.stats.fetch_status == "failed"
    assert out.stats.error == "HTTP 500"
