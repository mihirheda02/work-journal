"""HTTP wrapper test stubs (work_journal.sources._http).

Covers ADO-04 pagination, retry behaviors (Retry-After + 5xx + perm-4xx + retry cap),
default timeouts, and the v1 NotImplementedError stub for paginate_graph (M365 sources
deferred to v2 per pivot 2026-05-08).
"""
from __future__ import annotations

import pytest

pytest.importorskip("work_journal.sources._http")

import httpx  # noqa: E402

from work_journal.sources._http import (  # noqa: E402
    DEFAULT_TIMEOUT,
    PermanentHTTPError,
    TransientHTTPError,
    get_with_retry,
    paginate_ado,
    paginate_graph,
)


def test_paginate_ado_follows_continuationtoken(respx_mock, load_fixture):
    """ADO-04: x-ms-continuationtoken header followed until absent.

    respx route 1 -> page1 body + header `x-ms-continuationtoken: token-123`.
    respx route 2 -> page2 body, no continuation header.
    All items from both pages must be yielded in order.
    """
    pytest.skip("Wave 1 — _http.py implementation pending")


def test_paginate_ado_page_cap_enforced(respx_mock):
    """Defensive: paginate_ado stops at page_cap to prevent runaway loops on a
    misbehaving server that always returns a continuation token."""
    pytest.skip("Wave 1 — _http.py implementation pending")


def test_get_with_retry_honors_retry_after(respx_mock):
    """Retry-After header from a 429 response must be parsed and waited on."""
    pytest.skip("Wave 1 — _http.py implementation pending")


def test_get_with_retry_5xx_retried(respx_mock):
    """5xx responses are TransientHTTPError and eligible for retry."""
    pytest.skip("Wave 1 — _http.py implementation pending")


def test_get_with_retry_perm_4xx_not_retried(respx_mock):
    """403/404 responses are PermanentHTTPError; the underlying call MUST happen
    exactly once (no retry)."""
    pytest.skip("Wave 1 — _http.py implementation pending")


def test_get_with_retry_5_retry_cap(respx_mock):
    """Per D-20: stop after 5 attempts even if errors keep being transient."""
    pytest.skip("Wave 1 — _http.py implementation pending")


def test_paginate_graph_is_stub_until_v2():
    """v1 narrows to ADO + Sessions; paginate_graph is a documented
    NotImplementedError stub until M365 sources land in v2."""
    with pytest.raises(NotImplementedError, match=r"v2|graph"):
        next(paginate_graph(client=httpx.Client(), url="https://example", headers={}))


def test_default_timeout_is_60s_read():
    """Read timeout default is 60s. Connect/write may differ."""
    assert DEFAULT_TIMEOUT.read == 60.0


def test_transient_and_permanent_error_classes_exist():
    """The retry logic distinguishes transient vs permanent failures via these classes."""
    assert issubclass(TransientHTTPError, Exception)
    assert issubclass(PermanentHTTPError, Exception)


def test_get_with_retry_callable():
    """Sanity: get_with_retry is importable and callable."""
    assert callable(get_with_retry)
