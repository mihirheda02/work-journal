"""ADO source tests (work_journal.sources.ado).

Coverage map -> requirements:
  ADO-01 PRs authored        : test_pr_authored_*, test_user_descriptor_*
  ADO-02 PR reviews          : test_pr_review_*
  ADO-03 Work items via WIQL : test_work_items_via_wiql_then_comments
  ADO-04 Pagination          : test_continuation_token_drives_pagination
  Whole-source failure mode  : test_fetch_status_failed_on_auth_expired
"""
from __future__ import annotations

import re

import httpx
import pytest

pytest.importorskip("work_journal.sources.ado")
respx = pytest.importorskip("respx")

from work_journal.exceptions import AuthExpired  # noqa: E402
from work_journal.sources.ado import AdoSource  # noqa: E402

ORG = "testorg"
UID = "user-guid"
REPO_ID = "repo-guid"

CONNECTION_DATA = {
    "authenticatedUser": {"id": UID, "providerDisplayName": "Test User"}
}


@pytest.fixture(autouse=True)
def _patch_token(monkeypatch):
    """Stub az_token.get_token so we never shell out to `az` during tests."""
    monkeypatch.setattr(
        "work_journal.sources.ado.az_token.get_token",
        lambda resource: "fake-bearer-token",
    )


def _mock_connection_data(respx_mock):
    respx_mock.get(re.compile(rf"https://dev\.azure\.com/{ORG}/_apis/connectionData.*")).mock(
        return_value=httpx.Response(200, json=CONNECTION_DATA)
    )


def _mock_empty_pr_authored(respx_mock):
    """Return empty PR list for the three creator-mode queries."""
    respx_mock.get(
        re.compile(
            rf"https://dev\.azure\.com/{ORG}/_apis/git/pullrequests.*creatorId.*"
        )
    ).mock(return_value=httpx.Response(200, json={"count": 0, "value": []}))


def _mock_empty_pr_reviewed(respx_mock):
    respx_mock.get(
        re.compile(
            rf"https://dev\.azure\.com/{ORG}/_apis/git/pullrequests.*reviewerId.*"
        )
    ).mock(return_value=httpx.Response(200, json={"count": 0, "value": []}))


def _mock_empty_wiql(respx_mock):
    respx_mock.post(re.compile(rf"https://dev\.azure\.com/{ORG}/_apis/wit/wiql.*")).mock(
        return_value=httpx.Response(200, json={"workItems": []})
    )


# ---------------------------------------------------------------------------
# ADO-01: PR-authored
# ---------------------------------------------------------------------------


def test_pr_authored_fetched_with_creator_filter(respx_mock, load_fixture, frozen_window):
    """ADO-01: PRs authored by user fetched via creatorId filter; deduped across
    queryTimeRangeType in (created, updated, closed)."""
    fixture = load_fixture("ado_pr_authored.json")
    _mock_connection_data(respx_mock)
    # Same fixture for all three queryTimeRangeType modes -> dedup yields exactly 2.
    respx_mock.get(
        re.compile(
            rf"https://dev\.azure\.com/{ORG}/_apis/git/pullrequests.*creatorId.*"
        )
    ).mock(return_value=httpx.Response(200, json=fixture))
    _mock_empty_pr_reviewed(respx_mock)
    _mock_empty_wiql(respx_mock)

    src = AdoSource(org=ORG)
    result = src.fetch(frozen_window)

    assert result.stats.fetch_status == "ok", result.stats.error
    pr_items = [i for i in result.items if i.kind == "pr_authored"]
    assert len(pr_items) == 2
    pr_ids = sorted(i.payload["pr_id"] for i in pr_items)
    assert pr_ids == [101, 102]
    # Verify the request URL carried the creatorId filter (not reviewerId).
    creator_calls = [
        call
        for call in respx_mock.calls
        if "creatorId" in str(call.request.url)
    ]
    assert len(creator_calls) >= 1
    sample = str(creator_calls[0].request.url)
    assert UID in sample
    assert "api-version=7.1" in sample


def test_pr_authored_dedup_across_three_query_modes(respx_mock, frozen_window):
    """ADO-01: queryTimeRangeType x3 calls (created/updated/closed); deduped on pullRequestId."""
    _mock_connection_data(respx_mock)

    # Each mode returns overlapping PR ids; final dedup must yield exactly {101, 102, 103}.
    def _by_mode(request):
        url = str(request.url)
        if "queryTimeRangeType=created" in url:
            return httpx.Response(
                200,
                json={
                    "value": [
                        {
                            "pullRequestId": 101,
                            "title": "a",
                            "creationDate": "2026-05-08T01:00:00Z",
                            "_links": {"web": {"href": "u/101"}},
                            "repository": {"id": REPO_ID, "name": "r"},
                        }
                    ]
                },
            )
        if "queryTimeRangeType=updated" in url:
            return httpx.Response(
                200,
                json={
                    "value": [
                        {
                            "pullRequestId": 101,
                            "title": "a",
                            "creationDate": "2026-05-08T01:00:00Z",
                            "_links": {"web": {"href": "u/101"}},
                            "repository": {"id": REPO_ID, "name": "r"},
                        },
                        {
                            "pullRequestId": 102,
                            "title": "b",
                            "creationDate": "2026-05-08T02:00:00Z",
                            "_links": {"web": {"href": "u/102"}},
                            "repository": {"id": REPO_ID, "name": "r"},
                        },
                    ]
                },
            )
        if "queryTimeRangeType=closed" in url:
            return httpx.Response(
                200,
                json={
                    "value": [
                        {
                            "pullRequestId": 102,
                            "title": "b",
                            "creationDate": "2026-05-08T02:00:00Z",
                            "_links": {"web": {"href": "u/102"}},
                            "repository": {"id": REPO_ID, "name": "r"},
                        },
                        {
                            "pullRequestId": 103,
                            "title": "c",
                            "creationDate": "2026-05-08T03:00:00Z",
                            "_links": {"web": {"href": "u/103"}},
                            "repository": {"id": REPO_ID, "name": "r"},
                        },
                    ]
                },
            )
        return httpx.Response(200, json={"value": []})

    respx_mock.get(
        re.compile(
            rf"https://dev\.azure\.com/{ORG}/_apis/git/pullrequests.*creatorId.*"
        )
    ).mock(side_effect=_by_mode)
    _mock_empty_pr_reviewed(respx_mock)
    _mock_empty_wiql(respx_mock)

    src = AdoSource(org=ORG)
    result = src.fetch(frozen_window)
    assert result.stats.fetch_status == "ok", result.stats.error
    pr_items = [i for i in result.items if i.kind == "pr_authored"]
    pr_ids = sorted(i.payload["pr_id"] for i in pr_items)
    assert pr_ids == [101, 102, 103]
    # Each of the three modes must have been hit at least once.
    seen_modes = {
        m
        for m in ("created", "updated", "closed")
        for call in respx_mock.calls
        if f"queryTimeRangeType={m}" in str(call.request.url)
    }
    assert seen_modes == {"created", "updated", "closed"}


# ---------------------------------------------------------------------------
# ADO-02: PR-review
# ---------------------------------------------------------------------------


def test_pr_review_per_thread_payload(respx_mock, load_fixture, frozen_window):
    """ADO-02 + D-17: pr_review ActivityItem carries threads[] with
    comment_count_by_user, total_words_by_user, has_question_mark, has_url, is_resolved.
    """
    _mock_connection_data(respx_mock)
    _mock_empty_pr_authored(respx_mock)
    _mock_empty_wiql(respx_mock)

    # PR-list as reviewer: only PR 202 (substantive review) — vote=10.
    pr_list = {
        "value": [
            {
                "pullRequestId": 202,
                "title": "feat: substantive review",
                "creationDate": "2026-05-08T09:00:00Z",
                "_links": {
                    "web": {
                        "href": "https://dev.azure.com/org/proj/_git/repo/pullrequest/202"
                    }
                },
                "repository": {"id": REPO_ID, "name": "repo"},
                "reviewers": [{"id": UID, "vote": 10}],
            }
        ]
    }
    respx_mock.get(
        re.compile(
            rf"https://dev\.azure\.com/{ORG}/_apis/git/pullrequests.*reviewerId.*"
        )
    ).mock(return_value=httpx.Response(200, json=pr_list))

    threads_fixture = load_fixture("ado_pr_threads.json")
    respx_mock.get(
        re.compile(
            rf"https://dev\.azure\.com/{ORG}/_apis/git/repositories/{REPO_ID}/pullRequests/202/threads.*"
        )
    ).mock(return_value=httpx.Response(200, json=threads_fixture))

    src = AdoSource(org=ORG)
    result = src.fetch(frozen_window)
    assert result.stats.fetch_status == "ok", result.stats.error
    reviews = [i for i in result.items if i.kind == "pr_review"]
    assert len(reviews) == 1
    review = reviews[0]
    assert review.payload["pr_id"] == 202
    assert review.payload["vote"] == "approved"
    threads = review.payload["threads"]
    assert len(threads) == 2
    by_id = {t["thread_id"]: t for t in threads}
    # Thread 1: "Could you double-check ... See https://example.com/spec ..."
    assert by_id[1]["comment_count_by_user"] == 1
    assert by_id[1]["has_question_mark"] is True
    assert by_id[1]["has_url"] is True
    assert by_id[1]["is_resolved"] is False  # status="active"
    assert by_id[1]["total_words_by_user"] >= 8
    # Thread 2: "lgtm" — short, no ?, no url, status=fixed -> resolved.
    assert by_id[2]["comment_count_by_user"] == 1
    assert by_id[2]["has_question_mark"] is False
    assert by_id[2]["has_url"] is False
    assert by_id[2]["is_resolved"] is True
    assert by_id[2]["total_words_by_user"] == 1


def test_pr_review_drops_driveby_approval(respx_mock, frozen_window):
    """ADO-02 + D-12: vote != noVote AND user authored zero comment threads ->
    dropped with reason 'drive_by_approval'."""
    _mock_connection_data(respx_mock)
    _mock_empty_pr_authored(respx_mock)
    _mock_empty_wiql(respx_mock)

    pr_list = {
        "value": [
            {
                "pullRequestId": 301,
                "title": "feat: drive-by",
                "creationDate": "2026-05-08T09:00:00Z",
                "_links": {"web": {"href": "u/301"}},
                "repository": {"id": REPO_ID, "name": "repo"},
                "reviewers": [{"id": UID, "vote": 10}],  # approved but no comments
            }
        ]
    }
    respx_mock.get(
        re.compile(
            rf"https://dev\.azure\.com/{ORG}/_apis/git/pullrequests.*reviewerId.*"
        )
    ).mock(return_value=httpx.Response(200, json=pr_list))

    # Threads contain only OTHER users' comments — user authored none.
    threads = {
        "value": [
            {
                "id": 99,
                "status": "active",
                "isDeleted": False,
                "comments": [
                    {
                        "id": 1,
                        "author": {"id": "someone-else"},
                        "content": "nice",
                        "publishedDate": "2026-05-08T10:00:00Z",
                    }
                ],
            }
        ]
    }
    respx_mock.get(
        re.compile(
            rf"https://dev\.azure\.com/{ORG}/_apis/git/repositories/{REPO_ID}/pullRequests/301/threads.*"
        )
    ).mock(return_value=httpx.Response(200, json=threads))

    src = AdoSource(org=ORG)
    result = src.fetch(frozen_window)
    assert result.stats.fetch_status == "ok", result.stats.error
    assert [i for i in result.items if i.kind == "pr_review"] == []
    assert result.stats.dropped_breakdown.get("drive_by_approval") == 1


def test_pr_review_drops_novote(respx_mock, frozen_window):
    """ADO-02 + D-12: vote == 0 (noVote) -> dropped with reason 'no_vote'."""
    _mock_connection_data(respx_mock)
    _mock_empty_pr_authored(respx_mock)
    _mock_empty_wiql(respx_mock)

    pr_list = {
        "value": [
            {
                "pullRequestId": 401,
                "title": "feat: novote",
                "creationDate": "2026-05-08T09:00:00Z",
                "_links": {"web": {"href": "u/401"}},
                "repository": {"id": REPO_ID, "name": "repo"},
                "reviewers": [{"id": UID, "vote": 0}],
            }
        ]
    }
    respx_mock.get(
        re.compile(
            rf"https://dev\.azure\.com/{ORG}/_apis/git/pullrequests.*reviewerId.*"
        )
    ).mock(return_value=httpx.Response(200, json=pr_list))

    src = AdoSource(org=ORG)
    result = src.fetch(frozen_window)
    assert result.stats.fetch_status == "ok", result.stats.error
    assert [i for i in result.items if i.kind == "pr_review"] == []
    assert result.stats.dropped_breakdown.get("no_vote") == 1


# ---------------------------------------------------------------------------
# ADO-03: Work items
# ---------------------------------------------------------------------------


def test_work_items_via_wiql_then_comments(respx_mock, load_fixture, frozen_window):
    """ADO-03: WIQL returns work item IDs; per-WI /comments fetched and filtered
    to user-authored entries inside the window."""
    _mock_connection_data(respx_mock)
    _mock_empty_pr_authored(respx_mock)
    _mock_empty_pr_reviewed(respx_mock)

    wiql = load_fixture("ado_wiql_response.json")
    respx_mock.post(re.compile(rf"https://dev\.azure\.com/{ORG}/_apis/wit/wiql.*")).mock(
        return_value=httpx.Response(200, json=wiql)
    )

    # Batch GET workItems?ids=5001,5002 — return fields including a System.CreatedBy
    # whose id matches UID, so the work items are kept regardless of comment filter.
    wi_batch = {
        "value": [
            {
                "id": 5001,
                "url": "https://dev.azure.com/org/_apis/wit/workItems/5001",
                "fields": {
                    "System.Title": "Investigate db timeout",
                    "System.WorkItemType": "Bug",
                    "System.State": "Active",
                    "System.CreatedBy": {"id": UID, "displayName": "Test User"},
                    "System.ChangedBy": {"id": UID, "displayName": "Test User"},
                    "System.ChangedDate": "2026-05-08T09:00:00Z",
                },
            },
            {
                "id": 5002,
                "url": "https://dev.azure.com/org/_apis/wit/workItems/5002",
                "fields": {
                    "System.Title": "Other",
                    "System.WorkItemType": "Task",
                    "System.State": "Active",
                    "System.CreatedBy": {"id": UID},
                    "System.ChangedBy": {"id": UID},
                    "System.ChangedDate": "2026-05-08T08:00:00Z",
                },
            },
        ]
    }
    respx_mock.get(
        re.compile(rf"https://dev\.azure\.com/{ORG}/_apis/wit/workItems\?.*ids=.*")
    ).mock(return_value=httpx.Response(200, json=wi_batch))

    comments_fixture = load_fixture("ado_wi_comments.json")
    respx_mock.get(
        re.compile(rf"https://dev\.azure\.com/{ORG}/_apis/wit/workItems/5001/comments.*")
    ).mock(return_value=httpx.Response(200, json=comments_fixture))
    # 5002 has no user comments in window
    respx_mock.get(
        re.compile(rf"https://dev\.azure\.com/{ORG}/_apis/wit/workItems/5002/comments.*")
    ).mock(return_value=httpx.Response(200, json={"comments": []}))

    src = AdoSource(org=ORG)
    result = src.fetch(frozen_window)
    assert result.stats.fetch_status == "ok", result.stats.error
    wis = [i for i in result.items if i.kind == "work_item"]
    assert len(wis) == 2
    by_id = {i.payload["work_item_id"]: i for i in wis}
    # 5001: user authored a comment in window -> word count > 0 and 120-char preview
    assert by_id[5001].payload["user_authored_comment_in_window"] is True
    assert by_id[5001].payload["comment_word_count"] > 0
    assert "Investigated" in by_id[5001].payload["comment_text_first_120_chars"]
    # 5002: user did not author comment in window but is creator -> kept, zero word count
    assert by_id[5002].payload["user_authored_comment_in_window"] is False
    assert by_id[5002].payload["comment_word_count"] == 0
    assert by_id[5002].payload["comment_text_first_120_chars"] == ""


# ---------------------------------------------------------------------------
# ADO-04: Pagination via x-ms-continuationtoken
# ---------------------------------------------------------------------------


def test_continuation_token_drives_pagination(respx_mock, load_fixture, frozen_window):
    """ADO-04: paginate_ado used to exhaustion via x-ms-continuationtoken header."""
    _mock_connection_data(respx_mock)
    _mock_empty_pr_reviewed(respx_mock)
    _mock_empty_wiql(respx_mock)

    page1 = load_fixture("ado_pr_paginated_page1.json")
    page2 = load_fixture("ado_pr_paginated_page2.json")

    def _by_token(request):
        url = str(request.url)
        if "continuationToken=" in url:
            return httpx.Response(200, json=page2)
        return httpx.Response(
            200,
            json=page1,
            headers={"x-ms-continuationtoken": "next-page-token"},
        )

    respx_mock.get(
        re.compile(
            rf"https://dev\.azure\.com/{ORG}/_apis/git/pullrequests.*creatorId.*"
        )
    ).mock(side_effect=_by_token)

    src = AdoSource(org=ORG)
    result = src.fetch(frozen_window)
    assert result.stats.fetch_status == "ok", result.stats.error
    pr_items = [i for i in result.items if i.kind == "pr_authored"]
    pr_ids = sorted(i.payload["pr_id"] for i in pr_items)
    # 201 from page1 + 202 from page2 (deduped across the three creator-mode calls).
    assert pr_ids == [201, 202]
    # Verify at least one paginated request carried the continuation token.
    paged_calls = [
        c for c in respx_mock.calls if "continuationToken=" in str(c.request.url)
    ]
    assert paged_calls, "expected at least one paginated call carrying continuationToken"


# ---------------------------------------------------------------------------
# Whole-source breakage
# ---------------------------------------------------------------------------


def test_fetch_status_failed_on_auth_expired(respx_mock, frozen_window, monkeypatch):
    """Whole-source breakage -> FetchStats.fetch_status='failed', items=[],
    error captured."""

    def _boom(resource):
        raise AuthExpired("az login required: AADSTS70043 The refresh token has expired")

    monkeypatch.setattr("work_journal.sources.ado.az_token.get_token", _boom)

    src = AdoSource(org=ORG)
    result = src.fetch(frozen_window)
    assert result.stats.fetch_status == "failed"
    assert result.items == []
    assert "az login" in (result.stats.error or "")


def test_user_descriptor_resolved_from_connectiondata(respx_mock, frozen_window):
    """ADO-01/02 require an authenticatedUser.id; resolved at first call via
    /_apis/connectionData."""
    _mock_connection_data(respx_mock)
    _mock_empty_pr_authored(respx_mock)
    _mock_empty_pr_reviewed(respx_mock)
    _mock_empty_wiql(respx_mock)

    src = AdoSource(org=ORG)
    result = src.fetch(frozen_window)
    assert result.stats.fetch_status == "ok", result.stats.error
    # The user_id is cached on the instance after the first fetch.
    assert src._user_id == UID
    # connectionData was hit (exactly once thanks to the cache).
    cd_calls = [
        c for c in respx_mock.calls if "/_apis/connectionData" in str(c.request.url)
    ]
    assert len(cd_calls) == 1
