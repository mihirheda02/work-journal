"""MSAL PublicClientApplication factory + silent / device-code helpers.

Per AUTH-02: token cache is DPAPI-encrypted via `msal_extensions.build_encrypted_persistence`
under platformdirs.user_data_dir("work-journal")/token_cache.bin (NOT OneDrive).

Per AUTH-04 + RESEARCH gotcha: `acquire_token_silent` has TWO failure paths:
  1. Returns None when no cached account exists.
  2. Returns dict with `error` key (no `access_token`) on revoked refresh
     (Conditional Access invalidation, etc.).
BOTH must raise AuthExpired so the failure-notify ladder fires the same path.
"""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import msal
from msal_extensions import PersistedTokenCache, build_encrypted_persistence
from platformdirs import user_data_dir

from work_journal.exceptions import AuthExpired

if TYPE_CHECKING:
    from work_journal.config import Config


AUTHORITY_TEMPLATE = "https://login.microsoftonline.com/{tenant_id}"


def default_cache_path() -> Path:
    """Returns the DPAPI-encrypted token cache path under %LOCALAPPDATA%."""
    return Path(user_data_dir("work-journal")) / "token_cache.bin"


def _cache(cache_path: Path) -> PersistedTokenCache:
    """Wrap a DPAPI-encrypted persistence in MSAL's PersistedTokenCache."""
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    persistence = build_encrypted_persistence(str(cache_path))
    return PersistedTokenCache(persistence)


def build_pca(config: "Config", cache_path: Path | None = None) -> msal.PublicClientApplication:
    """Construct the PublicClientApplication with DPAPI-encrypted cache."""
    path = cache_path if cache_path is not None else default_cache_path()
    return msal.PublicClientApplication(
        client_id=config.client_id,
        authority=AUTHORITY_TEMPLATE.format(tenant_id=config.tenant_id),
        token_cache=_cache(path),
    )


def acquire_silent(pca: msal.PublicClientApplication, scopes: list[str]) -> str:
    """Acquire an access token from cached refresh token. Never prompts.

    Raises AuthExpired on EITHER failure path:
      - pca.get_accounts() returns []
      - pca.acquire_token_silent returns None
      - pca.acquire_token_silent returns dict without 'access_token' (has 'error')
    """
    accounts = pca.get_accounts()
    if not accounts:
        raise AuthExpired("no cached account; run `work-journal bootstrap`")
    result = pca.acquire_token_silent(scopes, account=accounts[0])
    if result is None:
        raise AuthExpired("silent refresh returned None (no cached refresh token)")
    if "access_token" not in result:
        err = result.get("error_description") or result.get("error") or "unknown silent refresh failure"
        raise AuthExpired(f"silent refresh failed: {err}")
    return result["access_token"]


def acquire_device_code(pca: msal.PublicClientApplication, scopes: list[str]) -> dict:
    """Initiate the device-code flow. BLOCKS until user completes browser auth.

    Prints the user-facing instructions to stdout (Microsoft URL + code).
    Returns the token result dict on success.
    """
    flow = pca.initiate_device_flow(scopes=scopes)
    if "user_code" not in flow:
        raise RuntimeError(
            f"device flow init failed: {flow.get('error_description') or flow}"
        )
    # MSAL puts the user instruction string in flow['message'].
    print(flow["message"])
    return pca.acquire_token_by_device_flow(flow)
