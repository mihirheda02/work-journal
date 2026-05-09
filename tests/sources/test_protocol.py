"""Source protocol contract tests.

Any fetcher under work_journal.sources.* must satisfy these invariants.
The module imports skip cleanly if work_journal.sources.base does not yet exist
(Wave 0 lands tests-first; implementation is Wave 1+).
"""
from __future__ import annotations

import pytest

pytest.importorskip("work_journal.sources.base")

from work_journal.sources.base import (  # noqa: E402
    ActivityItem,
    FetchResult,
    FetchStats,
    Source,
)


def test_fetch_result_dataclass_shape():
    """FetchResult wraps items + FetchStats; FetchStats carries source_name + status + counts."""
    fs = FetchStats(
        source_name="x",
        raw_count=0,
        kept_count=0,
        dropped_breakdown={},
        fetch_status="ok",
        error=None,
    )
    fr = FetchResult(items=[], stats=fs)
    assert fr.items == []
    assert fr.stats.fetch_status == "ok"
    assert fr.stats.source_name == "x"


def test_activity_item_kind_enum_locked_to_v1_four_kinds():
    """v1 (post-pivot 2026-05-08) ships exactly 4 kinds.

    Allowed: pr_authored, pr_review, work_item, coding_session.
    Forbidden (deferred to v2): email_sent, email_reply, meeting, teams_message.
    """
    import typing

    hints = typing.get_type_hints(ActivityItem)
    kind_type = hints["kind"]
    args = typing.get_args(kind_type)
    assert set(args) == {
        "pr_authored",
        "pr_review",
        "work_item",
        "coding_session",
    }, args


def test_activity_item_is_frozen():
    """Per D-07: ActivityItem is a frozen dataclass — must reject attribute mutation."""
    import dataclasses
    import datetime
    from dataclasses import is_dataclass

    assert is_dataclass(ActivityItem)
    item = ActivityItem(
        kind="pr_authored",
        source="ado",
        occurred_at=datetime.datetime.now(datetime.timezone.utc),
        payload={},
    )
    with pytest.raises(dataclasses.FrozenInstanceError):
        item.kind = "work_item"  # type: ignore[misc]


def test_source_protocol_is_importable():
    """The Source protocol must be exposed from work_journal.sources.base."""
    assert Source is not None
