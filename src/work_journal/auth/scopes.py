"""Resource URIs for `az account get-access-token --resource ...`.

We no longer use MSAL scope strings — `az` is admin-consented at the tenant
level and returns tokens with the scopes the Azure CLI itself was granted
(which covers everything we need for read-only journal harvesting).

The two resources below are the only ones we ever ask `az` for. `az` then
hands back a token whose actual permissions are determined by the Azure CLI
client app's pre-existing tenant grant — not by anything we declare here.
"""
from __future__ import annotations

# Microsoft Graph: Outlook mail, Teams chats/channels, calendar, /me probe.
GRAPH_RESOURCE: str = "https://graph.microsoft.com"

# Azure DevOps: REST under https://dev.azure.com/{org}/_apis/.
# 499b84ac-... is the well-known Microsoft AppId for "Azure DevOps".
ADO_RESOURCE: str = "499b84ac-1321-427f-aa17-267ca6975798"
