"""`work-journal bootstrap`: validate az session + cache Notes-to-Self chatId.

Implements CLI-01. We don't run an OAuth flow — `az` already did. This command
just confirms the user can borrow tokens from `az` for both Graph and ADO,
makes sample probes, and persists the Notes-to-Self chatId for the notify ladder.

If `az` doesn't have a fresh login, `auth.get_token` raises AuthExpired and
the top-level CLI handler routes through the notify ladder with a clear
"run `az login`" message.
"""
from __future__ import annotations

import httpx

from work_journal import auth, state
from work_journal.config import Config
from work_journal.notify.teams import ChatScopeMissing, resolve_notes_to_self_chat_id
from work_journal.obs import get_logger

log = get_logger(__name__)

GRAPH_PROBE_URL = "https://graph.microsoft.com/v1.0/me"
ADO_PROBE_URL_TEMPLATE = "https://dev.azure.com/{org}/_apis/connectionData?api-version=7.1-preview.1"
PROBE_TIMEOUT_SEC = 15.0


def cmd_bootstrap(run_id: str) -> int:
    # Plan 06-04: no local try/except for ConfigMissing/ConfigInvalid/MissingEnvVar.
    # Let them propagate to cli/__init__.py:231-235 (WorkJournalError branch)
    # so the failure-notify ladder fires.
    cfg = Config.load()

    print(f"\nwork-journal bootstrap (run {run_id})")
    print(f"  ado:    {cfg.ado.org}")
    print("  auth:   borrowing tokens from `az` CLI (run `az login` first if this fails)")
    print()

    # 1. Borrow Graph token from az
    print("Acquiring Microsoft Graph token via `az`...")
    graph_token = auth.get_token(auth.GRAPH_RESOURCE)

    # 2. Borrow ADO token from az
    print("Acquiring Azure DevOps token via `az`...")
    ado_token = auth.get_token(auth.ADO_RESOURCE)

    # 3. Bootstrap validation probes (per RESEARCH Subsystem 1: smallest sufficient set)
    print("\nValidating Graph access (GET /me)...")
    r = httpx.get(
        GRAPH_PROBE_URL,
        headers={"Authorization": f"Bearer {graph_token}"},
        timeout=PROBE_TIMEOUT_SEC,
    )
    r.raise_for_status()
    me = r.json()
    print(f"  [OK] Graph: {me.get('userPrincipalName') or me.get('displayName')}")

    print("Validating ADO access (GET /_apis/connectionData)...")
    ado_url = ADO_PROBE_URL_TEMPLATE.format(org=cfg.ado.org)
    r = httpx.get(
        ado_url,
        headers={"Authorization": f"Bearer {ado_token}"},
        timeout=PROBE_TIMEOUT_SEC,
    )
    r.raise_for_status()
    conn = r.json()
    ado_user = (conn.get("authenticatedUser") or {}).get(
        "providerDisplayName", "<unknown>"
    )
    print(f"  [OK] ADO: {ado_user}")

    # 4. Resolve + cache Notes-to-Self chatId (best-effort — chat scopes may be missing)
    print("\nResolving Notes-to-Self chat (Teams Chat with self)...")
    s = state.load()
    chat_id_cached = False
    try:
        chat_id = resolve_notes_to_self_chat_id(acquire_token=lambda: graph_token)
        s.notes_to_self_chat_id = chat_id
        state.save(s)
        chat_id_cached = True
        print(f"  [OK] Notes-to-Self chatId cached: {chat_id[:24]}...")
    except ChatScopeMissing as e:
        # az-borrowed Graph tokens lack Chat.ReadWrite (it's a management CLI, not a chat client).
        # Notify ladder rung 1 will be unavailable; rung 2 (OneDrive FAILURE-*.md) handles failures.
        print(f"  [SKIP] Notes-to-Self chatId not resolved — Teams notify rung will be unavailable.")
        print(f"         Reason: {e}")
        print(f"         Failure notifications will use OneDrive FAILURE-*.md (rung 2) instead.")
        log.warning("bootstrap.chat_scope_missing", reason=str(e))

    print(
        "\nBootstrap complete. chatId persisted under "
        "%LOCALAPPDATA%/work-journal/."
    )
    print(
        "  - Operational logs: %LOCALAPPDATA%/work-journal/logs/ "
        "(rotated daily, 14-day retention)"
    )
    print(
        "  - Journal output:   <%OneDriveCommercial%>/work-journal/YYYY/MM.md "
        "(kept forever)"
    )
    log.info("bootstrap.complete", chat_id_cached=chat_id_cached)
    return 0
