"""Tests for the shared HTTP wrapper (sources/_http.py).

Covers:
  - ADO-04: x-ms-continuationtoken header pagination
  - Retry-After honored on 429
  - 5xx retried; permanent 4xx not retried
  - 5-attempt cap (D-20)
  - paginate_graph stub raises NotImplementedError (v2 deferral)
  - DEFAULT_TIMEOUT.read == 60s
  - No bearer token leaks into log records
"""
from __future__ import annotations

import io
import json
import logging
from pathlib import Path

import httpx
import pytest

pytest.importorskip("work_journal.sources._http")

from work_journal.sources._http import (  # noqa: E402
    DEFAULT_TIMEOUT,
    MAX_RETRIES,
    PermanentHTTPError,
    TransientHTTPError,
    get_with_retry,
    paginate_ado,
    paginate_graph,
)

FIXTURES = Path(__file__).parent / "fixtures"


def _read_fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# DEFAULT_TIMEOUT / MAX_RETRIES sanity
# ---------------------------------------------------------------------------


def test_default_timeout_is_60s_read():
    assert DEFAULT_TIMEOUT.read == 60.0


def test_max_retries_is_five():
    assert MAX_RETRIES == 5


# ---------------------------------------------------------------------------
# paginate_ado: x-ms-continuationtoken pagination (ADO-04)
# ---------------------------------------------------------------------------


def test_paginate_ado_follows_continuationtoken(respx_mock):
    """ADO-04: x-ms-continuationtoken header followed until absent."""
    page1 = _read_fixture("ado_pr_paginated_page1.json")
    page2 = _read_fixture("ado_pr_paginated_page2.json")
    url = "https://dev.azure.com/org/_apis/git/pullrequests"

    # Sequential responses on the same URL; assert the second call's URL
    # actually carries the continuation token from the first response header.
    seen_urls: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        if len(seen_urls) == 1:
            return httpx.Response(
                200, json=page1, headers={"x-ms-continuationtoken": "token-123"}
            )
        return httpx.Response(200, json=page2)

    respx_mock.get(url).mock(side_effect=_handler)

    with httpx.Client() as client:
        items = list(paginate_ado(client, url, headers={"Authorization": "Bearer X"}))

    assert [i["pullRequestId"] for i in items] == [201, 202]
    assert len(seen_urls) == 2
    assert "continuationToken=token-123" in seen_urls[1]


def test_paginate_ado_stops_when_no_token(respx_mock):
    """Single page with no continuation header -> exactly one request."""
    url = "https://dev.azure.com/org/_apis/git/pullrequests"
    route = respx_mock.get(url).mock(
        return_value=httpx.Response(200, json={"value": [{"id": 1}]})
    )

    with httpx.Client() as client:
        items = list(paginate_ado(client, url, headers={}))

    assert items == [{"id": 1}]
    assert route.call_count == 1


def test_paginate_ado_page_cap_enforced(respx_mock):
    """Defensive: paginate_ado stops at page_cap to prevent runaway loops."""
    url = "https://dev.azure.com/org/_apis/git/pullrequests"
    # Every response advertises another continuation token -> would loop forever
    # without the cap.
    respx_mock.get(url).mock(
        return_value=httpx.Response(
            200,
            json={"value": [{"id": 1}]},
            headers={"x-ms-continuationtoken": "always-more"},
        )
    )

    with httpx.Client() as client:
        items = list(paginate_ado(client, url, headers={}, page_cap=3))

    # page_cap=3 -> at most 3 requests, so 3 items yielded.
    assert len(items) == 3


# ---------------------------------------------------------------------------
# get_with_retry: 429 + Retry-After
# ---------------------------------------------------------------------------


def test_get_with_retry_honors_retry_after(respx_mock):
    """429 + Retry-After: parsed, waited on, retried; succeeds on second call."""
    url = "https://example.com/api"
    route = respx_mock.get(url).mock(
        side_effect=[
            httpx.Response(429, headers={"Retry-After": "1"}, json={}),
            httpx.Response(200, json={"ok": True}),
        ]
    )

    with httpx.Client() as client:
        resp = get_with_retry(client, url, headers={"Authorization": "Bearer X"})

    assert resp.status_code == 200
    assert route.call_count == 2


def test_get_with_retry_5xx_retried(respx_mock):
    """5xx is transient -- eligible for retry."""
    url = "https://example.com/api"
    route = respx_mock.get(url).mock(
        side_effect=[
            httpx.Response(503, json={}),
            httpx.Response(200, json={"ok": True}),
        ]
    )

    with httpx.Client() as client:
        resp = get_with_retry(client, url, headers={})

    assert resp.status_code == 200
    assert route.call_count == 2


def test_get_with_retry_perm_4xx_not_retried(respx_mock):
    """403/404 is PermanentHTTPError, no retry attempted (single call)."""
    url = "https://example.com/api"
    route = respx_mock.get(url).mock(return_value=httpx.Response(404, text="not found"))

    with httpx.Client() as client, pytest.raises(PermanentHTTPError) as excinfo:
        get_with_retry(client, url, headers={})

    assert route.call_count == 1
    assert excinfo.value.status == 404


def test_get_with_retry_5_retry_cap(respx_mock):
    """Stop after MAX_RETRIES=5 attempts (D-20)."""
    url = "https://example.com/api"
    route = respx_mock.get(url).mock(return_value=httpx.Response(503, json={}))

    with httpx.Client() as client, pytest.raises(TransientHTTPError):
        get_with_retry(client, url, headers={})

    assert route.call_count == MAX_RETRIES


def test_transient_error_carries_retry_after():
    """TransientHTTPError exposes parsed retry_after_sec."""
    err = TransientHTTPError("boom", status=429, retry_after_sec=12.0)
    assert err.status == 429
    assert err.retry_after_sec == 12.0


def test_permanent_error_carries_status():
    err = PermanentHTTPError("boom", status=404)
    assert err.status == 404


# ---------------------------------------------------------------------------
# paginate_graph: v2 stub
# ---------------------------------------------------------------------------


def test_paginate_graph_is_stub_until_v2():
    """v1 narrows to ADO + Sessions; Graph paginator is documented NotImplementedError."""
    with httpx.Client() as client, pytest.raises(NotImplementedError, match=r"v2|graph|Graph"):
        next(paginate_graph(client=client, url="https://example", headers={}))


# ---------------------------------------------------------------------------
# Token / header non-leakage (T-02-02-01 mitigation)
# ---------------------------------------------------------------------------


def test_no_bearer_token_in_logs(respx_mock, caplog):
    """A bearer token passed via Authorization MUST NOT appear in any log record."""
    url = "https://example.com/api"
    secret = "super-secret-bearer-XYZZY-12345"
    respx_mock.get(url).mock(return_value=httpx.Response(200, json={"ok": True}))

    with caplog.at_level(logging.DEBUG, logger="work_journal.sources._http"):
        with httpx.Client() as client:
            get_with_retry(client, url, headers={"Authorization": f"Bearer {secret}"})

    full_log_text = "\n".join(rec.getMessage() for rec in caplog.records)
    full_log_text += "\n" + "\n".join(
        repr(getattr(rec, "args", None)) + " " + repr(rec.__dict__) for rec in caplog.records
    )
    assert secret not in full_log_text, "Bearer token leaked into log records"


def test_no_bearer_token_in_permanent_error_message(respx_mock):
    """PermanentHTTPError truncates body to <=200 chars and the request headers
    are never reflected into the exception message."""
    url = "https://example.com/api"
    secret = "super-secret-bearer-XYZZY-12345"
    respx_mock.get(url).mock(return_value=httpx.Response(403, text="forbidden"))

    with httpx.Client() as client, pytest.raises(PermanentHTTPError) as excinfo:
        get_with_retry(client, url, headers={"Authorization": f"Bearer {secret}"})

    assert secret not in str(excinfo.value)
