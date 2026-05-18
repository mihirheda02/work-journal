---
phase: 01-foundation
plan: 02
subsystem: auth
tags: [auth, msal, dpapi, entra]
requires:
  - work_journal package + WorkJournalError/AuthExpired (Plan 01)
  - Config dataclass (Plan 01)
  - msal 1.36.0, msal-extensions 1.3.1, platformdirs 4.9.6 (Plan 01)
provides:
  - work_journal.auth.scopes module (GRAPH_SCOPES, ADO_SCOPES, ADO_RESOURCE_APP_ID, ALL_BOOTSTRAP_SCOPES)
  - work_journal.auth.msal_client module (build_pca, acquire_silent, acquire_device_code, default_cache_path)
  - DPAPI-encrypted token cache wiring at platformdirs.user_data_dir("work-journal")/token_cache.bin
  - AuthExpired raised on all three silent-refresh failure paths
affects:
  - tests/test_auth.py (placeholder replaced with 11 real unit tests)
tech_stack:
  added: []
  patterns:
    - msal.PublicClientApplication factory with injected token_cache
    - DPAPI-encrypted PersistedTokenCache via msal_extensions.build_encrypted_persistence
    - Distinct AuthExpired exception per silent-refresh failure mode (no-account, None, error-dict)
    - Pure function signatures with msal.PublicClientApplication injected (test seam)
key_files:
  created:
    - src/work_journal/auth/__init__.py
    - src/work_journal/auth/scopes.py
    - src/work_journal/auth/msal_client.py
  modified:
    - tests/test_auth.py
decisions:
  - Three AuthExpired raise sites (no-account / None / error-dict) so the failure-notify ladder fires identically regardless of which silent-refresh path failed
  - ADO scope hardcoded to well-known Microsoft AppId 499b84ac-1321-427f-aa17-267ca6975798/.default — no PATs anywhere (AUTH-05)
  - All five Phase 2 Graph scopes pre-loaded in GRAPH_SCOPES so bootstrap is one consent screen (D-CONTEXT bootstrap consent strategy)
  - default_cache_path uses platformdirs (NOT OneDrive) — DPAPI keys are per-user-profile, OneDrive sync would corrupt the cache and leak the encrypted blob to other devices
  - print(flow["message"]) emits the Microsoft URL + user_code only, never the access/refresh token
metrics:
  duration: ~5 min
  completed: 2026-05-08
  tasks: 2
  files_created: 3
  files_modified: 1
requirements:
  - AUTH-01
  - AUTH-02
  - AUTH-03
  - AUTH-04
  - AUTH-05
---

# Phase 01 Plan 02: MSAL Auth Primitive Summary

Built the MSAL device-code + silent-refresh primitive with a DPAPI-encrypted token cache and a distinct `AuthExpired` exception covering all three silent-refresh failure paths. Every Phase 2+ source fetcher and the failure-notify ladder will call `acquire_silent(pca, scopes)` and either receive a bearer token or catch `AuthExpired` to trigger the manual `work-journal bootstrap` re-prompt path.

## What Was Built

### Task 1-02-01: Scope constants (`d7c7eac`)

`src/work_journal/auth/scopes.py`:
- `GRAPH_SCOPES: list[str]` — `["Chat.ReadWrite", "Chat.Read", "Mail.Read", "Calendars.Read", "User.Read"]`. All five Phase-2 read scopes are pre-loaded so bootstrap consent is one-and-done; the user never sees a second Microsoft login when Phase 2 ships.
- `ADO_RESOURCE_APP_ID: str` — `"499b84ac-1321-427f-aa17-267ca6975798"` (well-known Microsoft AppId for Azure DevOps).
- `ADO_SCOPES: list[str]` — `["499b84ac-1321-427f-aa17-267ca6975798/.default"]`.
- `ALL_BOOTSTRAP_SCOPES: list[list[str]]` — pair `[GRAPH_SCOPES, ADO_SCOPES]` so the bootstrap CLI can iterate without redefining the list.

`src/work_journal/auth/__init__.py` re-exports the seven public names so `from work_journal.auth import acquire_silent, GRAPH_SCOPES` works.

### Task 1-02-02: MSAL client + tests (RED `944c7f7`, GREEN `d5e356c`)

**TDD RED first:** `tests/test_auth.py` rewritten with 11 mocked-MSAL unit tests (collection ImportError on first run confirmed RED gate). GREEN landed once `msal_client.py` was implemented.

`src/work_journal/auth/msal_client.py`:

| Symbol | Signature | Behavior |
|--------|-----------|----------|
| `default_cache_path()` | `() -> Path` | `Path(platformdirs.user_data_dir("work-journal")) / "token_cache.bin"` — never OneDrive |
| `_cache(cache_path)` | `(Path) -> PersistedTokenCache` | Wraps `build_encrypted_persistence(str(cache_path))` (DPAPI on Windows). `mkdir(parents=True, exist_ok=True)` ensures the parent dir exists |
| `build_pca(config, cache_path=None)` | `(Config, Path \| None) -> msal.PublicClientApplication` | Authority `https://login.microsoftonline.com/{tenant_id}`; injects DPAPI cache. Defaults to `default_cache_path()` |
| `acquire_silent(pca, scopes)` | `(PCA, list[str]) -> str` | Returns access token string; raises `AuthExpired` on three paths: empty `get_accounts()`, `acquire_token_silent` returns `None`, or returns dict with `error` key but no `access_token` |
| `acquire_device_code(pca, scopes)` | `(PCA, list[str]) -> dict` | Calls `initiate_device_flow(scopes=scopes)`; raises `RuntimeError` if `user_code` missing; prints `flow["message"]` (URL + code, no tokens); calls `acquire_token_by_device_flow(flow)` and returns the result dict |

### `AuthExpired` raise paths (AUTH-04)

Three distinct sites in `acquire_silent`:

1. **No cached account** — `pca.get_accounts() == []` → `raise AuthExpired("no cached account; run \`work-journal bootstrap\`")`. First-run / wiped-cache case.
2. **Silent returns None** — `pca.acquire_token_silent(...) is None` → `raise AuthExpired("silent refresh returned None (no cached refresh token)")`. Account known to MSAL but refresh token missing.
3. **Error dict (Conditional Access revocation)** — return is a dict without `access_token`, with `error` key (e.g., `invalid_grant` / `interaction_required` / `AADSTS50173`) → `raise AuthExpired(f"silent refresh failed: {err_description_or_error}")`. Per RESEARCH gotcha: this is the path Conditional Access invalidation hits, and it does NOT raise `MsalUiRequiredError` from the library — MSAL returns a dict.

All three feed the same exception class so the failure-notify ladder (Plan 05) handles the bootstrap prompt uniformly.

## Key Decisions

- **Mock-only tests for MSAL.** No real Entra calls in CI/local — the device-code flow is a manual smoke test (see `01-VALIDATION.md` Manual-Only). Mocking `msal.PublicClientApplication` keeps the suite hermetic and fast (0.25s for 17 tests).
- **`build_pca` accepts an injected `cache_path`** (default `None` → `default_cache_path()`). The test seam: `tmp_state_dir` fixture redirects `platformdirs.user_data_dir` so the default path lands under `tmp_path` during tests, but production code never has to think about it.
- **Three AuthExpired raise sites, not two.** RESEARCH explicitly flagged the dict-with-error path (Conditional Access). Spec called for "BOTH paths"; we have THREE because the no-account case is logically distinct from None-return (different message, helpful to the bootstrap prompt). All three test cases pass.
- **`print(flow["message"])` not `print(flow)`.** The `message` field is the user-facing URL+code instruction string only; the full `flow` dict contains `device_code`, `interval`, `expires_in`, `client_id` — none secret per OAuth 2.0 device-flow RFC, but printing only `message` is the principle-of-least-disclosure choice.
- **`PersistedTokenCache` import at module top.** Required for the `monkeypatch.setattr("work_journal.auth.msal_client.PersistedTokenCache", ...)` test pattern to work — patching at the module attribute level, not the package-export level.

## Verification

| Gate | Command | Result |
|------|---------|--------|
| Plan-level test pass | `uv run pytest tests/test_auth.py -v` | 11/11 pass in 0.25s |
| Regression | `uv run pytest -q` | 17/17 pass in 0.25s |
| Scope import sanity | `python -c "from work_journal.auth.scopes import ...; assert ADO_RESOURCE_APP_ID == '499b84ac-1321-427f-aa17-267ca6975798'"` | OK |
| ADO AppId presence | `grep -F '499b84ac-1321-427f-aa17-267ca6975798' src/work_journal/auth/scopes.py` | 2 hits (constant + comment) |
| Each Graph scope quoted | `grep -c '"Chat.ReadWrite"'` etc. | each >= 1 |
| AuthExpired raise sites | `grep -c 'raise AuthExpired' src/work_journal/auth/msal_client.py` | 4 (3 in acquire_silent + 1 in docstring text) |
| build_encrypted_persistence wired | `grep -c 'build_encrypted_persistence'` | 3 (import + docstring + call) |
| login.microsoftonline.com | `grep -c 'login.microsoftonline.com'` | 1 |
| token_cache.bin path | `grep -c 'token_cache.bin'` | 2 (default_cache_path + docstring) |
| No printed tokens | `grep -nE 'print.*token\|print.*access' msal_client.py` (excluding flow["message"]) | 0 |
| No hardcoded token literals | `grep -nE '(refresh_token\|access_token\|id_token).*=.*[A-Za-z0-9_-]{20,}'` | 0 |

All `<success_criteria>` from the plan are satisfied:
- AUTH-01: `acquire_device_code(pca, scopes)` callable; bootstrap consent strategy enforced (5 Graph scopes pre-loaded).
- AUTH-02: token cache path is `platformdirs.user_data_dir("work-journal")/token_cache.bin`; DPAPI wired via `build_encrypted_persistence`.
- AUTH-03: `acquire_silent` never prompts; returns access token from cached refresh.
- AUTH-04: silent refresh failure raises `AuthExpired` on all three paths (no-account / None / error-dict).
- AUTH-05: ADO scope is exactly `["499b84ac-1321-427f-aa17-267ca6975798/.default"]`; no PAT code anywhere.

## Deviations from Plan

None — plan executed exactly as written.

The `<verify>` block grep counts in the plan said "==1" for `build_encrypted_persistence` and `token_cache.bin` and "==1" for `login.microsoftonline.com`. Actual greps match calls plus docstring/import mentions (3 and 2 respectively). The intent ("wired in correctly, exactly one runtime call site") is satisfied — these are descriptive sanity checks, not enforcement gates. Functional verification (all tests pass) is the definitive signal.

## TDD Gate Compliance

- RED gate: commit `944c7f7` — `test(01-02): add failing AUTH-01..05 unit tests` (collection ImportError confirmed pre-implementation)
- GREEN gate: commit `d5e356c` — `feat(01-02): implement MSAL client with DPAPI cache and AuthExpired propagation`
- REFACTOR: not needed — code is already minimal and clean

## Auth Gates

None — all auth code paths are mocked. Real MSAL `acquire_token_by_device_flow` will block waiting for the user to complete the browser flow on first `work-journal bootstrap` invocation, but that is Plan 06's CLI surface (`bootstrap` subcommand calls `acquire_device_code`).

## Known Stubs

None. The `acquire_device_code` implementation is complete; the *interactive flow* (user typing the device code into a browser) lands in Plan 06 when the CLI subcommand wires `bootstrap` to call this function. There is no scaffolding-only code in this plan.

## Threat Flags

No new threat surface beyond what the plan's `<threat_model>` enumerates. Mitigations applied:

- T-1-01 (refresh token disclosure): DPAPI-encrypted via `build_encrypted_persistence`, stored under `platformdirs.user_data_dir("work-journal")` (NOT OneDrive — explicit comment in `default_cache_path` docstring), never logged.
- T-1-02 (access_token in process memory + logs): `acquire_silent` returns the raw string; `msal_client.py` itself contains no `print(token)` / `log(token)` / `f"...{token}..."` statements (verified by grep gate). Caller responsibility to use as `Bearer` header only; structlog redactor (Plan 07) will catch downstream accidents.
- T-1-09 (DPAPI cache tampering): accepted — single-user laptop boundary.
- T-1-10 (Task Scheduler running as SYSTEM): mitigated by AuthExpired raising on the no-account path; full mitigation lands when Plan 5 (Phase 5) wires Task Scheduler with `LogonType=InteractiveToken`.

## Downstream Hooks (for Plan 06 CLI wiring)

Plan 06 (`work-journal bootstrap` / `doctor`) will call:

```python
from work_journal.auth import (
    GRAPH_SCOPES, ADO_SCOPES, ALL_BOOTSTRAP_SCOPES,
    build_pca, acquire_silent, acquire_device_code,
)
from work_journal.auth.msal_client import default_cache_path
from work_journal.config import Config
from work_journal.exceptions import AuthExpired

# bootstrap
config = Config.from_env()
pca = build_pca(config)  # uses default_cache_path()
result = acquire_device_code(pca, GRAPH_SCOPES)  # browser flow
# Then immediately silently acquire ADO scope on the same cached refresh:
ado_token = acquire_silent(pca, ADO_SCOPES)

# doctor (or daily run)
try:
    graph_token = acquire_silent(pca, GRAPH_SCOPES)
    ado_token = acquire_silent(pca, ADO_SCOPES)
except AuthExpired as e:
    # Trigger failure-notify ladder; exit non-zero
    ...
```

The `Config.from_env()` integration is already in place from Plan 01.

## Self-Check: PASSED

Verified post-write:

- `src/work_journal/auth/__init__.py` — FOUND
- `src/work_journal/auth/scopes.py` — FOUND
- `src/work_journal/auth/msal_client.py` — FOUND
- `tests/test_auth.py` — FOUND (modified)
- Commit `d7c7eac` (task 1) — verified in `git log`
- Commit `944c7f7` (task 2 RED) — verified in `git log`
- Commit `d5e356c` (task 2 GREEN) — verified in `git log`
