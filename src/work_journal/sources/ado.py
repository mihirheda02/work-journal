"""Azure DevOps source — PRs authored, PRs reviewed (with per-thread payload),
and work items via WIQL with user-authored comments.

Endpoints (api-version=7.1 pinned everywhere; rooted at https://dev.azure.com/{org}/):

  Resolve user descriptor (one-time, cached on the AdoSource instance):
    GET /_apis/connectionData?api-version=7.1
    -> authenticatedUser.id is the GUID we filter on as creatorId / reviewerId.

  ADO-01 PRs authored — three queries deduped on pullRequestId:
    GET /_apis/git/pullrequests
      ?searchCriteria.creatorId={uid}
      &searchCriteria.minTime={start_iso}&searchCriteria.maxTime={end_iso}
      &searchCriteria.queryTimeRangeType=created   (then updated, then closed)
      &$top=50&api-version=7.1

  ADO-02 PRs reviewed (D-17 + D-12):
    Same endpoint with searchCriteria.reviewerId={uid}, queryTimeRangeType=updated.
    Then for EACH PR:
      GET /_apis/git/repositories/{repo_id}/pullRequests/{pr_id}/threads?api-version=7.1
      GET /_apis/git/repositories/{repo_id}/pullRequests/{pr_id}/reviewers/{uid}?api-version=7.1
    Drops:
      - reviewer.vote == 0 (noVote): drop with reason "no_vote"
      - reviewer.vote != 0 AND no own comment threads: drop "drive_by_approval"

  ADO-03 work items:
    POST /_apis/wit/wiql?api-version=7.1
      body: {"query": "SELECT [System.Id] FROM WorkItems WHERE
                        ([System.CreatedBy]=@Me OR [System.ChangedBy]=@Me)
                        AND [System.ChangedDate] >= '{start_iso}'
                        AND [System.ChangedDate] <  '{end_iso}'"}
    For each batch (200) of returned ids:
      GET /_apis/wit/workItems?ids=...&$expand=fields&api-version=7.1
      GET /_apis/wit/workItems/{id}/comments?api-version=7.1-preview.4
    Filter comments to {createdBy.id == uid AND createdDate in window}.

All datetimes are ISO 8601 with explicit Z suffix.
Per Pitfall #11 windows are tz-aware UTC; this module NEVER calls datetime.now().

Per D-09 + D-12 source-local drops accumulate in stats.dropped_breakdown:
  reason keys (taxonomy): "no_vote", "drive_by_approval", "no_user_comments",
  "outside_window", "wiql_no_results".

Whole-source breakage (AuthExpired, every retry exhausted, malformed schema)
sets fetch_status='failed', items=[], error=str(exc). Never raises out of fetch().

Watermark integration: per phase context, sources do NOT call state_store from
inside fetch(); the orchestrator (Phase 4) is responsible for advancing the
source watermark after a successful fetch. AdoSource only exposes name="ado"
so the orchestrator can key off it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from dateutil.parser import isoparse

from work_journal.auth import az_token
from work_journal.auth.scopes import ADO_RESOURCE
from work_journal.exceptions import AuthExpired, WorkJournalError
from work_journal.obs import get_logger
from work_journal.sources._http import (
    DEFAULT_TIMEOUT,
    PermanentHTTPError,
    TransientHTTPError,
    get_with_retry,
    paginate_ado,
)
from work_journal.sources.base import ActivityItem, FetchResult, FetchStats

log = get_logger(__name__)

API_VERSION = "7.1"
WI_COMMENTS_API_VERSION = "7.1-preview.4"
# connectionData is documented as preview-only on dev.azure.com Cloud — strict
# tenants (e.g. msazure) reject api-version=7.1 with "must be supplied with
# the -preview flag". Stable dev.azure.com tenants accept either form.
CONNECTION_DATA_API_VERSION = "7.1-preview.1"
PR_TOP = 50
WI_BATCH = 200

# ADO reviewer vote enum:
#   10  = approved
#    5  = approvedWithSuggestions
#    0  = noVote
#   -5  = waitForAuthor
#   -10 = rejected
NO_VOTE = 0

_VOTE_LABELS: dict[int, str] = {
    10: "approved",
    5: "approvedWithSuggestions",
    0: "noVote",
    -5: "waitForAuthor",
    -10: "rejected",
}

_URL_RE = re.compile(r"https?://", re.IGNORECASE)
_RESOLVED_THREAD_STATUSES = {"fixed", "closed", "wontFix", "byDesign"}


def _iso_z(dt: datetime) -> str:
    """ISO 8601 with explicit Z suffix. Caller MUST pass tz-aware UTC."""
    if dt.tzinfo is None:
        raise ValueError("naive datetime passed to ADO source; expected tz-aware UTC")
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_dt(raw: str) -> datetime:
    """Parse an ADO ISO timestamp into tz-aware UTC."""
    dt = isoparse(raw)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _vote_label(vote: int) -> str:
    return _VOTE_LABELS.get(int(vote), f"unknown({vote})")


def _word_count(text: str) -> int:
    return len((text or "").split())


@dataclass
class AdoSource:
    """ADO source — emits pr_authored, pr_review, work_item ActivityItems.

    The `org` field is the Azure DevOps organization slug (e.g. "msazure"),
    sourced from config/env. All variable URL segments come from config or
    authenticated API responses; query params are URL-encoded by httpx.
    """

    org: str
    name: str = "ado"
    _user_id: str | None = field(default=None, repr=False)

    # ----- token / URL helpers -----

    def _headers(self) -> dict[str, str]:
        token = az_token.get_token(ADO_RESOURCE)
        return {"Authorization": f"Bearer {token}", "Accept": "application/json"}

    def _base_url(self) -> str:
        return f"https://dev.azure.com/{self.org}"

    def _resolve_user_id(self, client: httpx.Client) -> str:
        if self._user_id is not None:
            return self._user_id
        url = f"{self._base_url()}/_apis/connectionData"
        resp = get_with_retry(
            client,
            url,
            headers=self._headers(),
            params={"api-version": CONNECTION_DATA_API_VERSION},
        )
        body = resp.json()
        try:
            uid = body["authenticatedUser"]["id"]
        except (KeyError, TypeError) as exc:
            raise WorkJournalError(
                f"connectionData missing authenticatedUser.id: keys={list(body)}"
            ) from exc
        self._user_id = uid
        log.info("ado.user_descriptor_resolved", uid=uid)
        return uid

    # ----- public entry point -----

    def fetch(self, window: tuple[datetime, datetime]) -> FetchResult:
        start, end = window
        if start.tzinfo is None or end.tzinfo is None:
            raise ValueError("AdoSource.fetch requires tz-aware UTC window")
        dropped: dict[str, int] = {}
        items: list[ActivityItem] = []
        try:
            with httpx.Client(timeout=DEFAULT_TIMEOUT) as client:
                uid = self._resolve_user_id(client)
                items.extend(self._fetch_pr_authored(client, uid, start, end, dropped))
                items.extend(self._fetch_pr_reviewed(client, uid, start, end, dropped))
                items.extend(self._fetch_work_items(client, uid, start, end, dropped))
        except (
            AuthExpired,
            TransientHTTPError,
            PermanentHTTPError,
            httpx.HTTPError,
            WorkJournalError,
        ) as exc:
            log.error(
                "ado.fetch_failed",
                error=str(exc),
                error_type=type(exc).__name__,
            )
            return FetchResult(
                items=[],
                stats=FetchStats(
                    source_name=self.name,
                    raw_count=0,
                    kept_count=0,
                    dropped_breakdown=dropped,
                    fetch_status="failed",
                    error=str(exc),
                ),
            )

        raw_count = len(items) + sum(dropped.values())
        return FetchResult(
            items=items,
            stats=FetchStats(
                source_name=self.name,
                raw_count=raw_count,
                kept_count=len(items),
                dropped_breakdown=dropped,
                fetch_status="ok",
                error=None,
            ),
        )

    # ----- PR authored (ADO-01) -----

    def _fetch_pr_authored(
        self,
        client: httpx.Client,
        uid: str,
        start: datetime,
        end: datetime,
        dropped: dict[str, int],
    ) -> list[ActivityItem]:
        """Three-query dedup on pullRequestId; queryTimeRangeType in (created, updated, closed)."""
        url = f"{self._base_url()}/_apis/git/pullrequests"
        seen: set[int] = set()
        items: list[ActivityItem] = []
        # ADO API quirk: queryTimeRangeType=closed is invalid when status includes
        # Active (active PRs have no closedDate). Explicit status per mode:
        #   created/updated → all (we want every PR in window regardless of status)
        #   closed          → completed (abandoned is intentionally excluded — noisy)
        mode_status = {
            "created": "all",
            "updated": "all",
            "closed": "completed",
        }
        for mode in ("created", "updated", "closed"):
            params = {
                "searchCriteria.creatorId": uid,
                "searchCriteria.minTime": _iso_z(start),
                "searchCriteria.maxTime": _iso_z(end),
                "searchCriteria.queryTimeRangeType": mode,
                "searchCriteria.status": mode_status[mode],
                "$top": PR_TOP,
                "api-version": API_VERSION,
            }
            count_for_mode = 0
            for pr in paginate_ado(client, url, headers=self._headers(), params=params):
                pr_id = pr.get("pullRequestId")
                if pr_id is None or pr_id in seen:
                    continue
                seen.add(pr_id)
                items.append(self._build_pr_authored_item(pr))
                count_for_mode += 1
            log.info("ado.pr_authored.fetched", mode=mode, kept=count_for_mode)
        log.info("ado.pr_authored.total", count=len(items))
        return items

    def _build_pr_authored_item(self, pr: dict[str, Any]) -> ActivityItem:
        payload: dict[str, Any] = {
            "pr_id": pr["pullRequestId"],
            "pr_url": pr.get("_links", {}).get("web", {}).get("href"),
            "pr_title": pr.get("title"),
            "status": pr.get("status"),
            "repository": (pr.get("repository") or {}).get("name"),
            "creation_date": pr.get("creationDate"),
            "closed_date": pr.get("closedDate"),
        }
        return ActivityItem(
            kind="pr_authored",
            source=self.name,
            occurred_at=_parse_dt(pr["creationDate"]),
            payload=payload,
        )

    # ----- PR reviewed (ADO-02) -----

    def _fetch_pr_reviewed(
        self,
        client: httpx.Client,
        uid: str,
        start: datetime,
        end: datetime,
        dropped: dict[str, int],
    ) -> list[ActivityItem]:
        """One PR list (queryTimeRangeType=updated) + per-PR threads + per-PR reviewer vote.

        Drops: vote==0 -> 'no_vote'; vote!=0 AND no own-comment threads -> 'drive_by_approval'.
        """
        url = f"{self._base_url()}/_apis/git/pullrequests"
        params = {
            "searchCriteria.reviewerId": uid,
            "searchCriteria.minTime": _iso_z(start),
            "searchCriteria.maxTime": _iso_z(end),
            "searchCriteria.queryTimeRangeType": "updated",
            "searchCriteria.status": "all",
            "$top": PR_TOP,
            "api-version": API_VERSION,
        }
        items: list[ActivityItem] = []
        for pr in paginate_ado(client, url, headers=self._headers(), params=params):
            item = self._build_pr_review_item(client, uid, pr, start, end, dropped)
            if item is not None:
                items.append(item)
        log.info("ado.pr_review.kept", count=len(items))
        return items

    def _fetch_reviewer_vote(
        self,
        client: httpx.Client,
        repo_id: str,
        pr_id: int,
        uid: str,
        embedded_reviewers: list[dict[str, Any]] | None,
    ) -> int:
        """Resolve the user's vote on a PR.

        Prefer the `reviewers` array embedded in the PR-list payload (saves a
        round trip when present); fall back to the reviewer endpoint.
        """
        if embedded_reviewers:
            for r in embedded_reviewers:
                if r.get("id") == uid:
                    return int(r.get("vote", 0))
        url = (
            f"{self._base_url()}/_apis/git/repositories/{repo_id}"
            f"/pullRequests/{pr_id}/reviewers/{uid}"
        )
        try:
            resp = get_with_retry(
                client,
                url,
                headers=self._headers(),
                params={"api-version": API_VERSION},
            )
        except PermanentHTTPError as exc:
            # 404 here means the user is not a reviewer on this PR (ADO removed
            # them or list payload was stale). Treat as noVote.
            log.warning(
                "ado.pr_review.reviewer_lookup_failed",
                pr_id=pr_id,
                status=getattr(exc, "status", None),
            )
            return 0
        return int(resp.json().get("vote", 0))

    def _build_pr_review_item(
        self,
        client: httpx.Client,
        uid: str,
        pr: dict[str, Any],
        start: datetime,
        end: datetime,
        dropped: dict[str, int],
    ) -> ActivityItem | None:
        pr_id = pr["pullRequestId"]
        repo_id = (pr.get("repository") or {}).get("id")
        embedded = pr.get("reviewers")
        vote = self._fetch_reviewer_vote(client, repo_id, pr_id, uid, embedded)

        if vote == NO_VOTE:
            dropped["no_vote"] = dropped.get("no_vote", 0) + 1
            log.info("ado.pr_review.dropped", pr_id=pr_id, reason="no_vote")
            return None

        # Fetch threads, build per-thread payload restricted to user-authored comments.
        threads_url = (
            f"{self._base_url()}/_apis/git/repositories/{repo_id}"
            f"/pullRequests/{pr_id}/threads"
        )
        threads_resp = get_with_retry(
            client,
            threads_url,
            headers=self._headers(),
            params={"api-version": API_VERSION},
        )
        raw_threads = threads_resp.json().get("value", [])

        thread_payloads: list[dict[str, Any]] = []
        latest_user_comment: datetime | None = None
        for thread in raw_threads:
            if thread.get("isDeleted"):
                continue
            user_comments = [
                c
                for c in (thread.get("comments") or [])
                if (c.get("author") or {}).get("id") == uid
            ]
            if not user_comments:
                continue
            joined = " ".join(c.get("content") or "" for c in user_comments)
            total_words = sum(_word_count(c.get("content") or "") for c in user_comments)
            thread_payloads.append(
                {
                    "thread_id": thread.get("id"),
                    "is_resolved": thread.get("status") in _RESOLVED_THREAD_STATUSES,
                    "comment_count_by_user": len(user_comments),
                    "total_words_by_user": total_words,
                    "has_question_mark": "?" in joined,
                    "has_url": bool(_URL_RE.search(joined)),
                }
            )
            for c in user_comments:
                pub = c.get("publishedDate")
                if not pub:
                    continue
                try:
                    pub_dt = _parse_dt(pub)
                except (ValueError, TypeError):
                    continue
                if latest_user_comment is None or pub_dt > latest_user_comment:
                    latest_user_comment = pub_dt

        if not thread_payloads:
            # vote != noVote but no own comments -> drive-by approval.
            dropped["drive_by_approval"] = dropped.get("drive_by_approval", 0) + 1
            log.info("ado.pr_review.dropped", pr_id=pr_id, reason="drive_by_approval")
            return None

        payload = {
            "pr_id": pr_id,
            "pr_url": pr.get("_links", {}).get("web", {}).get("href"),
            "pr_title": pr.get("title"),
            "vote": _vote_label(vote),
            "threads": thread_payloads,
        }
        occurred_at = latest_user_comment or _parse_dt(pr["creationDate"])
        return ActivityItem(
            kind="pr_review",
            source=self.name,
            occurred_at=occurred_at,
            payload=payload,
        )

    # ----- Work items (ADO-03) -----

    def _fetch_work_items(
        self,
        client: httpx.Client,
        uid: str,
        start: datetime,
        end: datetime,
        dropped: dict[str, int],
    ) -> list[ActivityItem]:
        """WIQL POST -> ids -> batch GET workItems -> per-WI comments filter."""
        wiql_url = f"{self._base_url()}/_apis/wit/wiql"
        # Strict ADO tenants (e.g. msazure) configure [System.ChangedDate] as
        # date-only precision and reject WIQL comparisons that include a time
        # component. Use date-only strings that cover the full UTC window;
        # _build_work_item below applies strict-UTC-bounds filtering on
        # individual comments, so a slightly wider WIQL net is harmless.
        # WIQL string interpolation is bounded: only date strings derived
        # from caller-controlled tz-aware datetimes are interpolated.
        start_date = start.date().isoformat()
        # end is exclusive; the last in-window instant is just before `end`.
        end_date_inclusive = (end - timedelta(microseconds=1)).date().isoformat()
        query = (
            "SELECT [System.Id] FROM WorkItems WHERE "
            "([System.CreatedBy] = @Me OR [System.ChangedBy] = @Me) "
            f"AND [System.ChangedDate] >= '{start_date}' "
            f"AND [System.ChangedDate] <= '{end_date_inclusive}'"
        )
        try:
            resp = client.post(
                wiql_url,
                headers={**self._headers(), "Content-Type": "application/json"},
                params={"api-version": API_VERSION},
                json={"query": query},
                timeout=DEFAULT_TIMEOUT,
            )
        except httpx.HTTPError:
            raise
        if resp.status_code >= 400:
            # Surface ADO's error body so common WIQL issues (org-wide scope
            # restrictions, syntax) are debuggable in failed-fetch reports.
            body = resp.text[:500] if resp.text else ""
            raise PermanentHTTPError(
                f"WIQL POST returned {resp.status_code}: {body}",
                status=resp.status_code,
            )
        wi_refs = resp.json().get("workItems", []) or []
        if not wi_refs:
            dropped["wiql_no_results"] = dropped.get("wiql_no_results", 0) + 1
            log.info("ado.work_items.empty")
            return []

        items: list[ActivityItem] = []
        ids = [w["id"] for w in wi_refs if "id" in w]
        for batch_start in range(0, len(ids), WI_BATCH):
            batch_ids = ids[batch_start : batch_start + WI_BATCH]
            wi_url = f"{self._base_url()}/_apis/wit/workItems"
            wi_resp = get_with_retry(
                client,
                wi_url,
                headers=self._headers(),
                params={
                    "ids": ",".join(str(i) for i in batch_ids),
                    "$expand": "fields",
                    "api-version": API_VERSION,
                },
            )
            for wi in wi_resp.json().get("value", []):
                item = self._build_work_item(client, uid, wi, start, end, dropped)
                if item is not None:
                    items.append(item)
        log.info("ado.work_items.kept", count=len(items))
        return items

    def _build_work_item(
        self,
        client: httpx.Client,
        uid: str,
        wi: dict[str, Any],
        start: datetime,
        end: datetime,
        dropped: dict[str, int],
    ) -> ActivityItem | None:
        wi_id = wi["id"]
        fields = wi.get("fields", {}) or {}
        created_by = (fields.get("System.CreatedBy") or {})
        changed_by = (fields.get("System.ChangedBy") or {})
        # ADO sometimes returns identity fields as a dict {"id": ..., ...} and
        # sometimes as a "Display Name <email>" string. Only the dict form
        # carries an id we can compare against uid.
        user_is_creator = isinstance(created_by, dict) and created_by.get("id") == uid
        user_is_changer = isinstance(changed_by, dict) and changed_by.get("id") == uid

        comments_url = f"{self._base_url()}/_apis/wit/workItems/{wi_id}/comments"
        comments_resp = get_with_retry(
            client,
            comments_url,
            headers=self._headers(),
            params={"api-version": WI_COMMENTS_API_VERSION},
        )
        all_comments = comments_resp.json().get("comments", []) or []

        in_window_user_comments: list[dict[str, Any]] = []
        for c in all_comments:
            author = c.get("createdBy") or {}
            if author.get("id") != uid:
                continue
            created = c.get("createdDate")
            if not created:
                continue
            try:
                created_dt = _parse_dt(created)
            except (ValueError, TypeError):
                continue
            if start <= created_dt < end:
                in_window_user_comments.append({**c, "_parsed_dt": created_dt})

        user_authored_in_window = bool(in_window_user_comments)

        if not user_authored_in_window and not user_is_creator and not user_is_changer:
            dropped["no_user_comments"] = dropped.get("no_user_comments", 0) + 1
            log.info("ado.work_item.dropped", wi_id=wi_id, reason="no_user_comments")
            return None

        if user_authored_in_window:
            latest = max(in_window_user_comments, key=lambda c: c["_parsed_dt"])
            comment_text = latest.get("text") or ""
            comment_word_count = _word_count(comment_text)
            occurred_at = latest["_parsed_dt"]
        else:
            comment_text = ""
            comment_word_count = 0
            changed_raw = fields.get("System.ChangedDate")
            occurred_at = _parse_dt(changed_raw) if changed_raw else _parse_dt(
                fields.get("System.CreatedDate") or _iso_z(start)
            )

        payload = {
            "work_item_id": wi_id,
            "work_item_url": wi.get("url"),
            "title": fields.get("System.Title"),
            "work_item_type": fields.get("System.WorkItemType"),
            "state": fields.get("System.State"),
            "user_authored_comment_in_window": user_authored_in_window,
            "comment_word_count": comment_word_count,
            "comment_text_first_120_chars": comment_text[:120],
        }
        return ActivityItem(
            kind="work_item",
            source=self.name,
            occurred_at=occurred_at,
            payload=payload,
        )
