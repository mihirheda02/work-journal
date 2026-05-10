"""Shared fixtures for tests/phase3/ — Layer-1 filter + summarize.

Mirrors tests/sources/conftest.py style. Provides ActivityItem builders for
the four v1 ActivityKinds plus a Copilot CLI subprocess stub used by Plan 02
tests (declared here so the signature is known when those tests are written).
"""
from __future__ import annotations

import datetime as dt
import subprocess
from datetime import timezone
from typing import Any

import pytest

from work_journal.sources.base import ActivityItem, FetchResult, FetchStats


@pytest.fixture
def frozen_window():
    """Canonical (start, end) UTC tuple covering 2026-05-08."""
    start = dt.datetime(2026, 5, 8, 0, 0, tzinfo=timezone.utc)
    end = dt.datetime(2026, 5, 9, 0, 0, tzinfo=timezone.utc)
    return (start, end)


@pytest.fixture
def make_activity_item(frozen_window):
    """Factory for frozen ActivityItem instances.

    Default occurred_at is the start of frozen_window.
    """
    default_when = frozen_window[0]

    def _make(
        kind: str,
        source: str,
        payload: dict[str, Any],
        occurred_at: dt.datetime | None = None,
    ) -> ActivityItem:
        return ActivityItem(
            kind=kind,  # type: ignore[arg-type]
            source=source,
            occurred_at=occurred_at or default_when,
            payload=payload,
        )

    return _make


@pytest.fixture
def make_fetch_result():
    """Factory for FetchResult with derived FetchStats.

    raw_count = len(items) + sum(dropped.values())
    kept_count = len(items)
    """

    def _make(
        source_name: str,
        items: list[ActivityItem],
        dropped: dict[str, int] | None = None,
        status: str = "ok",
        error: str | None = None,
    ) -> FetchResult:
        dropped = dropped or {}
        return FetchResult(
            items=list(items),
            stats=FetchStats(
                source_name=source_name,
                raw_count=len(items) + sum(dropped.values()),
                kept_count=len(items),
                dropped_breakdown=dict(dropped),
                fetch_status=status,  # type: ignore[arg-type]
                error=error,
            ),
        )

    return _make


@pytest.fixture
def sample_substantive_session(make_activity_item):
    """coding_session that survives the D-01 substantive floor."""
    return make_activity_item(
        "coding_session",
        "claude",
        {
            "prompt_count": 8,
            "files_modified": ["a.py", "b.py"],
            "commands_run": ["pytest"],
            "project_path": "work-journal",
            "intent": "fix retry",
        },
    )


@pytest.fixture
def sample_trivial_session(make_activity_item):
    """coding_session that MUST be dropped by D-01 substantive floor."""
    return make_activity_item(
        "coding_session",
        "claude",
        {
            "prompt_count": 1,
            "files_modified": [],
            "commands_run": [],
            "project_path": "scratch",
            "intent": "asked a question",
        },
    )


@pytest.fixture
def sample_pr_authored(make_activity_item):
    return make_activity_item(
        "pr_authored",
        "ado",
        {
            "pr_id": 12345,
            "title": "fix x",
            "url": "https://dev.azure.com/org/proj/_git/repo/pullrequest/12345",
        },
    )


@pytest.fixture
def sample_pr_review_substantive(make_activity_item):
    return make_activity_item(
        "pr_review",
        "ado",
        {
            "pr_id": 12340,
            "total_words_by_user": 45,
            "threads": [{"comments": [{"content": "questioned the eviction policy"}]}],
        },
    )


@pytest.fixture
def sample_work_item(make_activity_item):
    return make_activity_item(
        "work_item",
        "ado",
        {"work_item_id": 999, "title": "ship feature"},
    )


@pytest.fixture
def mock_copilot_subprocess(monkeypatch):
    """Swap work_journal.summarize.copilot.subprocess.run with a canned stub.

    Returns a CompletedProcess emitting a fenced JSON block per CONTEXT D-05.
    Plan 02 tests use this fixture to exercise the post-validator without
    spawning a real copilot process.
    """

    def _install():
        canned_stdout = (
            "```json\n"
            '{"prompt_version":"daily_v1","bullets":[]}\n'
            "```\n"
        )

        def _fake_run(*args, **kwargs):
            return subprocess.CompletedProcess(
                args=args[0] if args else [],
                returncode=0,
                stdout=canned_stdout,
                stderr="",
            )

        monkeypatch.setattr(
            "work_journal.summarize.copilot.subprocess.run",
            _fake_run,
            raising=False,
        )
        return _fake_run

    return _install
