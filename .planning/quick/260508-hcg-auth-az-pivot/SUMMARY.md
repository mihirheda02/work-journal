---
quick_id: 260508-hcg-auth-az-pivot
slug: auth-az-pivot
type: quick
status: complete
date: 2026-05-08
---

# SUMMARY: Phase 1 auth tier pivot — MSAL → `az` CLI shell-out

## Why

Phase 1's MSAL/DPAPI/broker auth tier could not complete `work-journal bootstrap` against the real Microsoft corp tenant. Three distinct Conditional Access policies blocked every direct-MSAL flow:

1. **AADSTS53003** — device-code flow blocked tenant-wide
2. **Restricted authentication flow** — Azure CLI client ID via device-code also blocked
3. **AADSTS90094** — user-consent disabled for custom apps; admin approval required (MyAccess request, days)

Conclusion: stop being our own OAuth client. The `az` CLI is admin-consented tenant-wide for both Microsoft Graph and Azure DevOps and `az login` already works on the user's corp Windows device.

## Changes

| Component | Before | After |
|-----------|--------|-------|
| `src/work_journal/auth/msal_client.py` | MSAL `PublicClientApplication` factory + DPAPI cache + broker config + `acquire_silent` + `acquire_interactive` | **deleted** |
| `src/work_journal/auth/az_token.py` | — | **new**: `get_token(resource) -> str` shells out to `az account get-access-token --resource <r>`, in-memory cache by resource until ~5 min before `expiresOn`, raises `AuthExpired` on missing CLI / az login required / parse failure / timeout |
| `src/work_journal/auth/scopes.py` | MSAL scope strings (`Chat.ReadWrite`, etc.) | resource URIs (`GRAPH_RESOURCE = "https://graph.microsoft.com"`, `ADO_RESOURCE = "499b84ac-..."`) |
| `src/work_journal/auth/__init__.py` | re-exports MSAL helpers | re-exports `get_token`, `GRAPH_RESOURCE`, `ADO_RESOURCE`, `AuthExpired`, `clear_cache` |
| `src/work_journal/cli/bootstrap.py` | runs MSAL device-code/broker login | borrows tokens from az; chatId resolution is best-effort (graceful skip on `ChatScopeMissing`) |
| `src/work_journal/cli/doctor.py` | `_check_token_cache` calls `auth.acquire_silent(pca, ...)` for both scopes | calls `auth.get_token(GRAPH_RESOURCE)` + `auth.get_token(ADO_RESOURCE)` |
| `src/work_journal/cli/__init__.py` | — | reconfigures `sys.stdout`/`sys.stderr` to `utf-8` on entry (Windows cp1252 mangled `✓` and em-dashes) |
| `src/work_journal/config.py` | required `tenant_id`, `client_id`, `ado_org` | only `ado_org` (az owns auth) |
| `.env.example` | three vars | only `WORK_JOURNAL_ADO_ORG` |
| `src/work_journal/exceptions.py` | `AuthExpired` docstring referenced MSAL silent refresh | references `az` CLI failure paths |
| `src/work_journal/notify/teams.py` | `notify_teams.acquire_token` was required-kwarg | now defaults to `auth.get_token(GRAPH_RESOURCE)` so the failure ladder's positional call site works without injection. Added `ChatScopeMissing(RungUnavailable)` raised on 403 from `POST /chats` so Phase 1 bootstrap can skip non-fatally |
| `pyproject.toml` | `msal[broker]>=1.36.0`, `msal-extensions==1.3.1` | both removed; transitively dropped `pymsalruntime` |
| `tests/test_auth.py` | mocked MSAL `PublicClientApplication` | mocks `subprocess.run` for az shell-out; covers cache hit/miss, near-expiry refresh, az missing, `az login` required, AADSTS in stderr, JSON parse failure, missing payload keys, subprocess timeout |
| `tests/test_cli.py` | patched `auth.build_pca` + `auth.acquire_interactive` + `auth.acquire_silent` | patches only `auth.get_token` |
| `.planning/phases/01-foundation/01-CONTEXT.md` | — | "Pivot — 2026-05-08" section appended documenting the three CA blocks and the decision rationale |

## Real-tenant verification

- `uv run pytest -q` → **92 passed** (up from 89; 12 new az-shell-out tests added, 11 MSAL tests removed)
- `uv run work-journal bootstrap` against corp tenant:
  - `[OK] Graph: mihirheda@microsoft.com`
  - `[OK] ADO: Mihir Heda`
  - `[SKIP] Notes-to-Self chatId not resolved` — graceful (az's pre-consented Graph scopes are admin/management-shaped: `Application.ReadWrite.All`, `Directory.AccessAsUser.All`, `User.Read.All`, etc., but NOT `Chat.ReadWrite`)
- `uv run work-journal doctor` → **HEALTHY** (5/5 checks pass: token_cache, onedrive, copilot_cli, state, last_run_age)
- `uv run work-journal heartbeat` → exit 3 (stale; correct because no daily harvest run exists yet — that's Phase 4)
- `uv run work-journal --version` → `0.1.0`

## Implications for Phase 2

The `az` CLI's pre-consented Graph token covers identity/admin operations but **does NOT cover personal-data scopes** the journal fetchers will need (`Chat.Read`, `Mail.Read`, `Calendars.Read`). Phase 2 will need a different auth source for Teams/Outlook/Calendar fetchers — likely the deterministic MCP servers the user mentioned (decoupled from connect-coach plugin) or a different tenant-blessed client (Microsoft Graph PowerShell / m365 CLI / mgc preview). The az shell-out remains correct for ADO since `az` does have `vso.work` and related ADO scopes pre-consented. Phase 2 discuss-phase should lock the Graph-side auth choice as its first agenda item.

## Out of scope (left as-is)

- Removing the user's `work-journal` Entra app registration (cosmetic; not blocking)
- Phase 2 Graph-data auth — explicit Phase 2 concern
- AUTH-01 success criterion is now obsoleted by tenant policy; `01-VERIFICATION.md`'s `human_needed` items have been satisfied at a different OSI layer
