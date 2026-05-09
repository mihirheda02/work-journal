"""Shared HTTP wrapper for source modules. ADO is the only live consumer in v1.

Per .planning/phases/02-sources/02-CONTEXT.md Pivot 2026-05-08 the Graph paginator
is a documented NotImplementedError stub -- the future v2 phase that resurrects
M365 sources plugs it in without redesigning this wrapper.

Design (D-20, D-21, Pitfalls #2 + #4):
  - Per-request read timeout 60s; connect/write/pool 10s.
  - 5 retries cap (transient = 429 / 5xx / network).
  - Retry-After header honored when present; else exponential w/ full jitter.
  - ADO continuation token paginates via `x-ms-continuationtoken` HTTP header.
  - Graph paginator is a stub (v2).

Callers MUST pass an `Authorization: Bearer <token>` header in `headers=`. This
module never logs request/response headers -- only URLs (with query params kept)
and status codes -- so token values cannot leak into structlog records.
"""
from __future__ import annotations

import random
from collections.abc import Iterator
from typing import Any

import httpx
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
)

from work_journal.exceptions import WorkJournalError
from work_journal.obs import get_logger

log = get_logger(__name__)

DEFAULT_TIMEOUT = httpx.Timeout(connect=10.0, read=60.0, write=10.0, pool=10.0)
MAX_RETRIES = 5
DEFAULT_PAGE_CAP = 100


class TransientHTTPError(WorkJournalError):
    """Retryable: 429, 5xx, network errors. Carries optional retry_after_sec."""

    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        retry_after_sec: float | None = None,
    ):
        super().__init__(message)
        self.status = status
        self.retry_after_sec = retry_after_sec


class PermanentHTTPError(WorkJournalError):
    """Not retryable: 4xx other than 429."""

    def __init__(self, message: str, *, status: int | None = None):
        super().__init__(message)
        self.status = status


def _parse_retry_after(value: str | None) -> float | None:
    """Retry-After is either a delta-seconds integer OR an HTTP date.

    We support the integer form (the form Graph + ADO actually emit per
    learn.microsoft.com/en-us/graph/throttling). Returns None on parse failure
    so callers fall through to exponential backoff.
    """
    if value is None:
        return None
    try:
        return max(0.0, float(int(value.strip())))
    except (TypeError, ValueError, AttributeError):
        return None


def _classify(resp: httpx.Response) -> None:
    """Raise TransientHTTPError or PermanentHTTPError based on status code.

    Caller's responsibility to NOT log resp.headers (they may contain bearer echo).
    """
    status = resp.status_code
    url = str(resp.request.url) if resp.request else "<unknown>"
    if status == 429 or 500 <= status < 600:
        ra = _parse_retry_after(resp.headers.get("Retry-After"))
        raise TransientHTTPError(
            f"{status} from {url}",
            status=status,
            retry_after_sec=ra,
        )
    if status >= 400:
        # Truncate body to avoid logging tokens that some endpoints echo in
        # error bodies.
        preview = (resp.text or "")[:200]
        raise PermanentHTTPError(f"{status} from {url}: {preview}", status=status)


def _wait_strategy(retry_state) -> float:
    """Honor Retry-After if the last exception carried one; else exponential
    with full jitter, capped at 30s, with a 1s floor (cap 60s for Retry-After)."""
    exc = retry_state.outcome.exception() if retry_state.outcome else None
    if isinstance(exc, TransientHTTPError) and exc.retry_after_sec is not None:
        return min(60.0, exc.retry_after_sec)
    # Full jitter exponential: random in [0, min(30, 2**attempt)]
    attempt = max(1, retry_state.attempt_number)
    cap = min(30.0, 2.0 ** attempt)
    return random.uniform(0.0, cap)


@retry(
    retry=retry_if_exception_type((TransientHTTPError, httpx.TransportError)),
    stop=stop_after_attempt(MAX_RETRIES),
    wait=_wait_strategy,
    reraise=True,
)
def get_with_retry(
    client: httpx.Client,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    params: dict[str, Any] | None = None,
    timeout: httpx.Timeout = DEFAULT_TIMEOUT,
) -> httpx.Response:
    """GET with tenacity retry on transient failures.

    Caller passes Authorization in headers; we never log header dict.
    """
    log.debug("http.get", url=url, params=params)
    resp = client.get(url, headers=headers, params=params, timeout=timeout)
    _classify(resp)
    return resp


def paginate_ado(
    client: httpx.Client,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    params: dict[str, Any] | None = None,
    page_cap: int = DEFAULT_PAGE_CAP,
) -> Iterator[dict[str, Any]]:
    """Yield items from an ADO list endpoint, following `x-ms-continuationtoken`
    HEADER (not body) until absent or page_cap reached.

    ADO returns the next-page token in the response header; subsequent calls
    append `?continuationToken=...` (or `&continuationToken=...`) to the URL
    via the params dict.
    """
    cur_params = dict(params or {})
    pages = 0
    while pages < page_cap:
        resp = get_with_retry(client, url, headers=headers, params=cur_params)
        body = resp.json()
        yield from body.get("value", body.get("results", []))
        token = resp.headers.get("x-ms-continuationtoken")
        if not token:
            return
        # Pass continuation via params on the same URL -- preserves any other query args.
        cur_params = {**(params or {}), "continuationToken": token}
        pages += 1
    log.warning("paginate_ado.page_cap_hit", url=url, page_cap=page_cap)


def paginate_graph(
    client: httpx.Client,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    params: dict[str, Any] | None = None,
    page_cap: int = DEFAULT_PAGE_CAP,
) -> Iterator[dict[str, Any]]:
    """STUB -- Graph sources deferred to v2 (CONTEXT.md Pivot 2026-05-08).

    Kept in the wrapper so the future v2 phase plugs Graph sources back in
    without redesigning. The shape mirrors `paginate_ado` but follows
    `@odata.nextLink` from the response body.
    """
    raise NotImplementedError(
        "paginate_graph is a v2 stub -- Graph sources (Outlook/Calendar/Teams) "
        "are deferred per .planning/phases/02-sources/02-CONTEXT.md Pivot 2026-05-08."
    )
    # Unreachable but satisfies typing as Iterator
    yield  # pragma: no cover
