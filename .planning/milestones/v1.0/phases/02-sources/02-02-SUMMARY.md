---
phase: 02
plan: 02
subsystem: sources/_http
tags: [http, retry, pagination, ado, security]
requires: [exceptions.WorkJournalError, obs.get_logger, httpx, tenacity]
provides: [get_with_retry, paginate_ado, paginate_graph, TransientHTTPError, PermanentHTTPError, DEFAULT_TIMEOUT, MAX_RETRIES]
affects: [phase-02-plan-03-ado, phase-v2-graph-sources]
tech-stack:
  added: []
  patterns: [tenacity-retry-with-custom-wait, header-driven-pagination, defense-in-depth-token-redaction]
key-files:
  created:
    - src/work_journal/sources/__init__.py
    - src/work_journal/sources/_http.py
    - tests/sources/__init__.py
    - tests/sources/conftest.py
    - tests/sources/test_http.py
    - tests/sources/fixtures/__init__.py
    - tests/sources/fixtures/ado_pr_paginated_page1.json
    - tests/sources/fixtures/ado_pr_paginated_page2.json
  modified: []
decisions:
  - "Custom `_wait_strategy` (not `wait_exponential_jitter`) so Retry-After takes precedence over exponential backoff."
  - "Continuation token threaded through `params` dict (not URL string concatenation) so callers' existing query args are preserved."
  - "PermanentHTTPError message truncates 4xx response body at 200 chars to prevent token-echo leakage."
  - "Graph paginator is a runtime `NotImplementedError` stub (not a missing function) so the v2 re-entry point is discoverable in `git grep`."
metrics:
  duration: "~10 min"
  completed: 2026-05-08
  tasks_completed: 1
  tests_passing: 14
---

# Phase 02 Plan 02: Shared HTTP Wrapper Summary

Single `httpx`-based GET wrapper with `tenacity`-driven retry, Retry-After parsing, and ADO `x-ms-continuationtoken` header pagination — funneling every HTTP-bearing source through one module per D-20/D-21.

## Public API

| Symbol               | Kind      | Purpose                                                                                              |
| -------------------- | --------- | ---------------------------------------------------------------------------------------------------- |
| `get_with_retry`     | function  | GET with tenacity retry on transient failures; Authorization passed by caller, never logged.         |
| `paginate_ado`       | generator | Yields items from an ADO list endpoint, following `x-ms-continuationtoken` until absent or page_cap. |
| `paginate_graph`     | generator | **STUB** — raises `NotImplementedError` (v2 deferral, kept for future Graph plug-in).                |
| `TransientHTTPError` | exception | Retryable: 429 / 5xx / network. Carries optional `retry_after_sec`.                                  |
| `PermanentHTTPError` | exception | Not retryable: 4xx other than 429. Carries `status`. Body preview truncated to 200 chars.            |
| `DEFAULT_TIMEOUT`    | constant  | `httpx.Timeout(connect=10, read=60, write=10, pool=10)`.                                             |
| `MAX_RETRIES`        | constant  | `5`.                                                                                                 |
| `DEFAULT_PAGE_CAP`   | constant  | `100`.                                                                                               |

## Retry Policy Parameters

- **Retryable exception types**: `TransientHTTPError`, `httpx.TransportError`.
- **Stop**: `stop_after_attempt(5)` — hard cap, then re-raise.
- **Wait** (custom `_wait_strategy`):
  - If last `TransientHTTPError` carried `retry_after_sec` → `min(60.0, retry_after_sec)`.
  - Else → `random.uniform(0, min(30, 2**attempt))` (full-jitter exponential capped at 30s).
- **Reraise**: True (do not wrap in `RetryError`).
- **Pagination cap**: `DEFAULT_PAGE_CAP=100` requests per `paginate_ado` call; on hit, logs `paginate_ado.page_cap_hit` and returns.

## v2 Stub Note

`paginate_graph(...)` raises `NotImplementedError` with a message referencing
`.planning/phases/02-sources/02-CONTEXT.md` Pivot 2026-05-08 (M365 Graph sources
deferred). The function is intentionally kept in the module so the future v2
phase plugs Graph sources back in without redesigning the wrapper. Discoverable
via `git grep paginate_graph`.

## Verification Results

- `pytest tests/sources/test_http.py -x -q` → **14 passed in 2.51s**.
- All acceptance-criteria probes (imports, `DEFAULT_TIMEOUT.read == 60.0`,
  `MAX_RETRIES == 5`, NotImplementedError on Graph stub, `x-ms-continuationtoken`
  + `Retry-After` literals present, zero token-logging matches) → pass.

## Threat Mitigations Applied (T-02-02-01..04)

| Threat ID  | Mitigation                                                                                                                                                              |
| ---------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| T-02-02-01 | `log.debug("http.get", url=..., params=...)` only — never `headers=`. `_classify` truncates 4xx body to 200 chars in `PermanentHTTPError`. obs/ token-redact is layer 2. |
| T-02-02-02 | `MAX_RETRIES=5`, per-request `read=60s`, `DEFAULT_PAGE_CAP=100`.                                                                                                        |
| T-02-02-03 | Continuation token sourced from response header of authenticated session — no broader surface than the bearer call itself; accepted.                                    |
| T-02-02-04 | `paginate_graph` raises with explicit v2 reference; cannot be silently bypassed.                                                                                        |

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Created Wave 0 test scaffolding inline**
- **Found during:** Task 2.1 verification setup.
- **Issue:** Plan acceptance criteria require `pytest tests/sources/test_http.py` to
  pass and explicitly state "the executor must FILL IN the test bodies that are
  placeholders in Wave 0; that work belongs to this task". Wave 0 (`02-00-PLAN.md`)
  had not yet executed in this worktree, so neither the test file nor the
  `tests/sources/` package nor the two `ado_pr_paginated_page*.json` fixtures existed.
- **Fix:** Created the minimal `tests/sources/__init__.py`, `tests/sources/conftest.py`
  (with `respx_mock`, `frozen_window`, `tmp_jsonl_factory`, `load_fixture`, plus an
  autouse `_fast_retries` fixture that neutralizes `random.uniform` and `time.sleep`
  so retry tests run instantly), the two paginated fixture files matching
  `02-00-PLAN.md`'s shape spec, and the full `test_http.py` with 14 passing tests.
- **Files added:** `tests/sources/{__init__,conftest,test_http}.py`,
  `tests/sources/fixtures/{__init__.py,ado_pr_paginated_page1.json,ado_pr_paginated_page2.json}`.
- **Commit:** `38f4ab9`.

**2. [Rule 1 - Bug] respx route matching by params disambiguates by side_effect, not param dict**
- **Found during:** Task 2.1 first test run.
- **Issue:** Initial test split the two pagination calls across two `respx_mock.get(url, params=...)` routes; the first route (no params) matched both calls, causing the test to loop until the page cap.
- **Fix:** Replaced with a single `respx_mock.get(url).mock(side_effect=_handler)` that returns page1 + token on call 1 and page2 (no token) on call 2; assertion now also verifies that the second request URL contains `continuationToken=token-123`.
- **Files modified:** `tests/sources/test_http.py`.

**3. [Rule 1 - Bug] Removed unused `wait_exponential_jitter` import flagged by ruff**
- **Found during:** Drafting of `_http.py`.
- **Issue:** Plan skeleton imported `wait_exponential_jitter` "for parity" but our custom `_wait_strategy` doesn't use it; ruff `F401` would fail.
- **Fix:** Dropped the unused import (the plan's own action notes call this out as acceptable: "You may drop the `wait_exponential_jitter` import if pylint/ruff complains — it's unused.").

### Auth Gates

None. No external network or token acquisition required for this plan.

## Self-Check: PASSED

- `src/work_journal/sources/_http.py` — FOUND
- `src/work_journal/sources/__init__.py` — FOUND
- `tests/sources/test_http.py` — FOUND
- `tests/sources/conftest.py` — FOUND
- `tests/sources/fixtures/ado_pr_paginated_page1.json` — FOUND
- `tests/sources/fixtures/ado_pr_paginated_page2.json` — FOUND
- Commit `38f4ab9` — FOUND on `worktree-agent-aa0c586509ca45641`.
- 14/14 tests pass.
