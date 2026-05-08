"""Entra scopes for Microsoft Graph and Azure DevOps.

Bootstrap requests both scope sets in one consent screen so the user
sees only one Microsoft login during initial setup (D-CONTEXT bootstrap
consent strategy). Phase 1 needs only Chat.ReadWrite + User.Read for
Notes-to-Self send and bootstrap validation; Phase 2 read scopes are
pre-requested here to avoid a second consent later.
"""
from __future__ import annotations

# Microsoft Graph scopes: Chat.ReadWrite (Notes-to-Self send + chat list at bootstrap),
# Chat.Read (Phase 2 Teams read), Mail.Read (Phase 2 Outlook), Calendars.Read (Phase 2),
# User.Read (bootstrap validation probe GET /me).
GRAPH_SCOPES: list[str] = [
    "Chat.ReadWrite",
    "Chat.Read",
    "Mail.Read",
    "Calendars.Read",
    "User.Read",
]

# Azure DevOps Entra resource — well-known Microsoft AppId for "Azure DevOps".
# Per AUTH-05: NO PATs anywhere; ADO REST is bearer-token-authenticated with
# this scope. Verified in CLAUDE.md "Answers to the Specific Questions" #3.
ADO_RESOURCE_APP_ID: str = "499b84ac-1321-427f-aa17-267ca6975798"
ADO_SCOPES: list[str] = [f"{ADO_RESOURCE_APP_ID}/.default"]

# All scopes requested at bootstrap-time so user sees ONE consent screen.
# Note: MSAL `initiate_device_flow` accepts only one scope set at a time;
# bootstrap calls device-code with GRAPH_SCOPES first, then immediately
# acquires ADO_SCOPES via the same cached refresh (silent) — no second
# browser interaction required because the same user is already authenticated.
ALL_BOOTSTRAP_SCOPES: list[list[str]] = [GRAPH_SCOPES, ADO_SCOPES]
