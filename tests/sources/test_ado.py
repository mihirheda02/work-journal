"""ADO source test stubs (work_journal.sources.ado).

Coverage map -> requirements:
  ADO-01 PRs authored        : test_pr_authored_*, test_user_descriptor_*
  ADO-02 PR reviews          : test_pr_review_*
  ADO-03 Work items via WIQL : test_work_items_via_wiql_then_comments
  ADO-04 Pagination          : test_continuation_token_drives_pagination
  Whole-source failure mode  : test_fetch_status_failed_on_auth_expired
"""
from __future__ import annotations

import pytest

pytest.importorskip("work_journal.sources.ado")


def test_pr_authored_fetched_with_creator_filter(respx_mock, load_fixture, frozen_window):
    """ADO-01: PRs authored by user fetched via creatorId filter; deduped across
    queryTimeRangeType in (created, updated, closed)."""
    pytest.skip("Wave 2 — ado.py implementation pending")


def test_pr_authored_dedup_across_three_query_modes(respx_mock, frozen_window):
    """ADO-01: queryTimeRangeType x3 calls (created/updated/closed); deduped on pullRequestId."""
    pytest.skip("Wave 2 — ado.py implementation pending")


def test_pr_review_per_thread_payload(respx_mock, load_fixture, frozen_window):
    """ADO-02 + D-17: pr_review ActivityItem carries threads[] with
    comment_count_by_user, total_words_by_user, has_question_mark, has_url, is_resolved."""
    pytest.skip("Wave 2 — ado.py implementation pending")


def test_pr_review_drops_driveby_approval(respx_mock, frozen_window):
    """ADO-02 + D-12: vote != noVote AND user authored zero comment threads ->
    dropped with reason 'drive_by_approval'."""
    pytest.skip("Wave 2 — ado.py implementation pending")


def test_pr_review_drops_novote(respx_mock, frozen_window):
    """ADO-02 + D-12: vote == 0 (noVote) -> dropped with reason 'no_vote'."""
    pytest.skip("Wave 2 — ado.py implementation pending")


def test_work_items_via_wiql_then_comments(respx_mock, load_fixture, frozen_window):
    """ADO-03: WIQL returns work item IDs; per-WI /comments fetched and filtered
    to user-authored entries inside the window."""
    pytest.skip("Wave 2 — ado.py implementation pending")


def test_continuation_token_drives_pagination(respx_mock, load_fixture, frozen_window):
    """ADO-04: paginate_ado used to exhaustion via x-ms-continuationtoken header."""
    pytest.skip("Wave 2 — ado.py implementation pending")


def test_fetch_status_failed_on_auth_expired(respx_mock, frozen_window):
    """Whole-source breakage -> FetchStats.fetch_status='failed', items=[],
    error captured."""
    pytest.skip("Wave 2 — ado.py implementation pending")


def test_user_descriptor_resolved_from_connectiondata(respx_mock, frozen_window):
    """ADO-01/02 require an authenticatedUser.id; resolved at first call via
    /_apis/connectionData."""
    pytest.skip("Wave 2 — ado.py implementation pending")
