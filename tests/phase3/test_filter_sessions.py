"""Tests for Layer-1 filter — coding_session substantive floor (D-01)."""
from __future__ import annotations

from work_journal.filter.inclusion import filter_harvest


def test_trivial_session_dropped(make_fetch_result, sample_trivial_session):
    harvest = {"claude": make_fetch_result("claude", [sample_trivial_session])}
    report = filter_harvest(harvest)
    assert report.per_source["claude"].stats.kept_count == 0
    assert (
        report.per_source["claude"].stats.dropped_breakdown.get(
            "session_below_substantive_floor"
        )
        == 1
    )
    assert (
        report.dropped_layer1["claude"]["session_below_substantive_floor"] == 1
    )


def test_substantive_session_kept(make_fetch_result, make_activity_item):
    # D-04: prompt_count=1 BUT files_modified saves it
    item = make_activity_item(
        "coding_session",
        "claude",
        {
            "prompt_count": 1,
            "files_modified": ["x.py"],
            "commands_run": [],
            "project_path": "p",
            "intent": "wrote x in one shot",
        },
    )
    report = filter_harvest({"claude": make_fetch_result("claude", [item])})
    assert report.per_source["claude"].stats.kept_count == 1
    assert report.per_source["claude"].items[0] is item


def test_session_with_only_commands_kept(make_fetch_result, make_activity_item):
    item = make_activity_item(
        "coding_session",
        "claude",
        {
            "prompt_count": 1,
            "files_modified": [],
            "commands_run": ["git push"],
            "project_path": "p",
            "intent": "pushed branch",
        },
    )
    report = filter_harvest({"claude": make_fetch_result("claude", [item])})
    assert report.per_source["claude"].stats.kept_count == 1


def test_high_prompt_count_session_kept(make_fetch_result, make_activity_item):
    item = make_activity_item(
        "coding_session",
        "claude",
        {
            "prompt_count": 5,
            "files_modified": [],
            "commands_run": [],
            "project_path": "p",
            "intent": "explored an idea",
        },
    )
    report = filter_harvest({"claude": make_fetch_result("claude", [item])})
    assert report.per_source["claude"].stats.kept_count == 1


def test_filter_does_not_mutate_input(
    make_fetch_result, sample_substantive_session
):
    original = make_fetch_result("claude", [sample_substantive_session])
    original_len = len(original.items)
    report = filter_harvest({"claude": original})
    # Same object identity — keep-or-drop only, never copy/mutate
    assert report.per_source["claude"].items[0] is sample_substantive_session
    # Original list unchanged
    assert len(original.items) == original_len
