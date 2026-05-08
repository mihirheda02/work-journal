"""`work-journal bootstrap`: interactive device-code + dual-scope validation + chatId cache.

Implements CLI-01 / AUTH-01.
"""
from __future__ import annotations

import sys

import httpx

from work_journal import auth, state
from work_journal.config import Config, load_dotenv_if_present
from work_journal.notify.teams import resolve_notes_to_self_chat_id
from work_journal.obs import get_logger

log = get_logger(__name__)

GRAPH_PROBE_URL = "https://graph.microsoft.com/v1.0/me"
ADO_PROBE_URL_TEMPLATE = "https://dev.azure.com/{org}/_apis/connectionData?api-version=7.1"
PROBE_TIMEOUT_SEC = 15.0


def cmd_bootstrap(run_id: str) -> int:
    env = load_dotenv_if_present()
    cfg = Config.from_env(env=env)

    print(f"\nwork-journal bootstrap (run {run_id})")
    print(f"  tenant: {cfg.tenant_id}")
    print(f"  client: {cfg.client_id}")
    print(f"  ado:    {cfg.ado_org}")
    print()

    pca = auth.build_pca(cfg)

    # 1. Device-code flow for GRAPH_SCOPES (one consent screen, all Phase-2 scopes pre-loaded)
    print("Initiating Microsoft Graph device-code flow...")
    graph_result = auth.acquire_device_code(pca, auth.GRAPH_SCOPES)
    if "access_token" not in graph_result:
        err = (
            graph_result.get("error_description")
            or graph_result.get("error")
            or graph_result
        )
        print(f"\nERROR: device-code flow failed: {err}", file=sys.stderr)
        return 1
    graph_token = graph_result["access_token"]

    # 2. Silent-acquire ADO scope (same cached account; no second browser interaction)
    print("\nSilent-acquiring Azure DevOps scope (no second login required)...")
    ado_token = auth.acquire_silent(pca, auth.ADO_SCOPES)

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
    ado_url = ADO_PROBE_URL_TEMPLATE.format(org=cfg.ado_org)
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

    # 4. Resolve + cache Notes-to-Self chatId
    print("\nResolving Notes-to-Self chat (Teams Chat with self)...")
    s = state.load()
    chat_id = resolve_notes_to_self_chat_id(acquire_token=lambda: graph_token)
    s.notes_to_self_chat_id = chat_id
    state.save(s)
    print(f"  [OK] Notes-to-Self chatId cached: {chat_id[:24]}...")

    print(
        "\nBootstrap complete. Token cache + chatId persisted under "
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
    log.info("bootstrap.complete", chat_id_cached=True)
    return 0
