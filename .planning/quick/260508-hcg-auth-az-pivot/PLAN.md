---
type: quick
slug: auth-az-pivot
date: 2026-05-08
status: in-progress
---

# Quick Task: Replace MSAL with `az` CLI shell-out

## Why

Phase 1's MSAL/DPAPI/broker auth tier cannot complete `work-journal bootstrap` against the Microsoft corp tenant. Three distinct Conditional Access policies block every flavor of direct OAuth we tried:

1. **AADSTS53003** — device-code flow blocked tenant-wide
2. Restricted-authentication-flow message — Azure CLI client ID via device-code also blocked
3. **AADSTS90094** — user-consent disabled for custom apps; admin approval (MyAccess request) required

All three are tenant-policy facts, not code bugs. The `az` CLI is admin-consented tenant-wide for both Microsoft Graph and Azure DevOps and the user already has `az login` working — so the cleanest path is to stop being our own OAuth client and borrow `az`'s tokens.

## Changes

- **Add** `src/work_journal/auth/az_token.py` — `get_token(resource: str) -> str` shells out to `az account get-access-token --resource <r> --output json`, parses, in-memory caches by resource until ~5 min before `expiresOn`. Raises `AuthExpired` on non-zero exit (typically "az login required").
- **Remove** `src/work_journal/auth/msal_client.py`.
- **Rewrite** `src/work_journal/auth/scopes.py` — replace MSAL scope strings with two resource constants: `GRAPH_RESOURCE = "https://graph.microsoft.com"` and `ADO_RESOURCE = "499b84ac-1321-427f-aa17-267ca6975798"`.
- **Update** `src/work_journal/auth/__init__.py` — export `get_token`, `GRAPH_RESOURCE`, `ADO_RESOURCE`, `AuthExpired`. Drop MSAL re-exports.
- **Simplify** `src/work_journal/cli/bootstrap.py` — drop the login flow entirely (az already handled it). Probe Graph `/me` + ADO `/_apis/connectionData` using az-borrowed tokens, resolve+cache Notes-to-Self chatId. Surface a clear "run `az login` first" if `get_token` raises.
- **Update** `src/work_journal/config.py` — drop `tenant_id` and `client_id` fields (not needed when `az` owns the auth). Keep `ado_org`.
- **Update** `.env.example` — only `WORK_JOURNAL_ADO_ORG=` remains.
- **Update** `pyproject.toml` — remove `msal[broker]`, `msal-extensions`, `pymsalruntime` (transitive). Keep `httpx`, `tenacity`, etc.
- **Rewrite** `tests/test_auth.py` — mock `subprocess.run` instead of MSAL; cover token-cache hit, expiry-driven refetch, AuthExpired-on-az-login-required, and resource-keyed isolation.
- **Update** `tests/test_cli.py` bootstrap stubs to patch `auth.get_token` instead of `auth.acquire_interactive`.
- **Append** a "Pivot — 2026-05-08" section to `.planning/phases/01-foundation/01-CONTEXT.md` documenting the three corp blocks and the `az`-shell-out decision so future phases see the auth history.

## Verification

- `uv run pytest -q` → all green
- `uv run work-journal --version` → `0.1.0`
- `uv run work-journal bootstrap` → completes against the real corp tenant; prints UPN + ADO display name; chatId cached
- `uv run work-journal doctor` → all checks pass

## Out of scope

- Phase 2 fetcher design (will be a proper discuss-phase later)
- Removing the Entra app registration on the user's portal (cosmetic; not blocking)
