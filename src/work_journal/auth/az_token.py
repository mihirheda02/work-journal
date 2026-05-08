"""Token acquisition via Azure CLI (`az`) shell-out.

Microsoft corp Conditional Access policies block every direct-MSAL flow we tried
(device-code AADSTS53003, restricted-flow on Azure CLI client, AADSTS90094 admin
consent for custom apps). The `az` CLI is admin-consented tenant-wide for both
Microsoft Graph and Azure DevOps — `az login` works on the user's corp Windows
device. So instead of running our own OAuth client, we borrow `az`'s tokens.

Tokens are cached in-memory by resource URI for the process lifetime, refreshed
~5 min before `expiresOn`. On `az` failure (non-zero exit, typically "az login
required" after refresh-token expiry) we raise AuthExpired so the existing
notify ladder fires.

This module replaces the MSAL/DPAPI/broker tier. No OAuth state lives in this
project anymore — `az` owns the token cache under %USERPROFILE%/.azure/.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from work_journal.exceptions import AuthExpired

AZ_CMD_NAME = "az"
TOKEN_REQUEST_TIMEOUT_SEC = 30.0
REFRESH_BEFORE_EXPIRY = timedelta(minutes=5)


@dataclass
class _CachedToken:
    access_token: str
    expires_on: datetime  # UTC


_cache: dict[str, _CachedToken] = {}


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _resolve_az() -> str:
    """Resolve the absolute path of `az`; preserves the value across Task Scheduler runs."""
    path = shutil.which(AZ_CMD_NAME)
    if not path:
        raise AuthExpired(
            "Azure CLI (`az`) not found on PATH. Install from "
            "https://aka.ms/installazurecliwindows and run `az login` once."
        )
    return path


def _parse_expires_on(raw: str) -> datetime:
    """`az` returns expiresOn as either ISO-8601 with offset or local naive 'YYYY-MM-DD HH:MM:SS.ffffff'.

    Both shapes appear in the wild across az versions. Treat naive timestamps as local time
    (that's what az emits in older versions) and convert to UTC.
    """
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError as e:
        raise AuthExpired(f"could not parse az token expiresOn={raw!r}: {e}") from e
    if dt.tzinfo is None:
        # az historically emits local-time naive strings; promote via system tz.
        dt = dt.astimezone(timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt


def _fetch_token(az_path: str, resource: str) -> _CachedToken:
    """Invoke `az account get-access-token --resource <r> --output json`."""
    try:
        proc = subprocess.run(
            [az_path, "account", "get-access-token", "--resource", resource, "--output", "json"],
            capture_output=True,
            text=True,
            timeout=TOKEN_REQUEST_TIMEOUT_SEC,
            check=False,
            encoding="utf-8",
        )
    except subprocess.TimeoutExpired as e:
        raise AuthExpired(f"`az account get-access-token` timed out after {TOKEN_REQUEST_TIMEOUT_SEC}s") from e

    if proc.returncode != 0:
        stderr = (proc.stderr or "").strip()
        # az returns this message verbatim when refresh tokens are gone or login is required
        if "az login" in stderr.lower() or "AADSTS" in stderr:
            raise AuthExpired(f"az login required: {stderr}")
        raise AuthExpired(f"`az account get-access-token` exit={proc.returncode}: {stderr}")

    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError as e:
        raise AuthExpired(f"`az` returned non-JSON: {proc.stdout[:200]!r}") from e

    token = payload.get("accessToken")
    expires_raw = payload.get("expiresOn")
    if not token or not expires_raw:
        raise AuthExpired(f"`az` payload missing accessToken/expiresOn: keys={list(payload.keys())}")

    return _CachedToken(access_token=token, expires_on=_parse_expires_on(expires_raw))


def get_token(resource: str) -> str:
    """Return an access token for `resource`. Caches in-memory until ~5 min before expiry.

    Raises AuthExpired on `az` failure (missing CLI, login required, parse failure).
    """
    cached = _cache.get(resource)
    if cached is not None and _now_utc() + REFRESH_BEFORE_EXPIRY < cached.expires_on:
        return cached.access_token

    az_path = _resolve_az()
    fresh = _fetch_token(az_path, resource)
    _cache[resource] = fresh
    return fresh.access_token


def clear_cache() -> None:
    """Test hook — drop all cached tokens."""
    _cache.clear()
