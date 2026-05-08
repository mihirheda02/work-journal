"""AUTH-01..05 tests: MSAL device-code, silent refresh, DPAPI cache, AuthExpired paths.

All tests mock msal.PublicClientApplication so no real network/auth happens.
Real device-code flow is a manual smoke test (see 01-VALIDATION.md Manual-Only).
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from work_journal.auth.msal_client import (
    acquire_device_code,
    acquire_silent,
    build_pca,
    default_cache_path,
)
from work_journal.auth.scopes import ADO_SCOPES, GRAPH_SCOPES
from work_journal.config import Config
from work_journal.exceptions import AuthExpired


@pytest.fixture
def cfg() -> Config:
    return Config(tenant_id="tenant-uuid", client_id="client-uuid", ado_org="myorg")


@pytest.fixture
def mock_pca() -> MagicMock:
    return MagicMock()


# ---- AUTH-01: device-code initiation ----

def test_device_code_initiation(mock_pca: MagicMock):
    mock_pca.initiate_device_flow.return_value = {
        "user_code": "ABC123", "message": "visit https://microsoft.com/devicelogin and enter ABC123",
    }
    mock_pca.acquire_token_by_device_flow.return_value = {"access_token": "tok", "refresh_token": "rt"}
    result = acquire_device_code(mock_pca, GRAPH_SCOPES)
    mock_pca.initiate_device_flow.assert_called_once_with(scopes=GRAPH_SCOPES)
    assert result["access_token"] == "tok"


def test_device_code_init_failure_raises(mock_pca: MagicMock):
    mock_pca.initiate_device_flow.return_value = {"error_description": "tenant not found"}
    with pytest.raises(RuntimeError, match="device flow init failed"):
        acquire_device_code(mock_pca, GRAPH_SCOPES)


# ---- AUTH-02 / AUTH-03: silent refresh for both scope sets ----

def test_silent_refresh_graph_scope(mock_pca: MagicMock):
    mock_pca.get_accounts.return_value = [{"home_account_id": "x"}]
    mock_pca.acquire_token_silent.return_value = {"access_token": "graph-tok"}
    token = acquire_silent(mock_pca, GRAPH_SCOPES)
    assert token == "graph-tok"
    mock_pca.acquire_token_silent.assert_called_once_with(GRAPH_SCOPES, account={"home_account_id": "x"})


def test_silent_refresh_ado_scope(mock_pca: MagicMock):
    mock_pca.get_accounts.return_value = [{"home_account_id": "x"}]
    mock_pca.acquire_token_silent.return_value = {"access_token": "ado-tok"}
    token = acquire_silent(mock_pca, ADO_SCOPES)
    assert token == "ado-tok"
    # AUTH-05: ADO scope is the well-known Microsoft AppId / .default
    called_scopes = mock_pca.acquire_token_silent.call_args.args[0]
    assert called_scopes == ["499b84ac-1321-427f-aa17-267ca6975798/.default"]


def test_acquire_token_silent_for_each_scope(mock_pca: MagicMock):
    """AUTH-05: both scope sets acquirable from the same cached account."""
    mock_pca.get_accounts.return_value = [{"home_account_id": "x"}]
    mock_pca.acquire_token_silent.side_effect = [
        {"access_token": "graph-tok"},
        {"access_token": "ado-tok"},
    ]
    assert acquire_silent(mock_pca, GRAPH_SCOPES) == "graph-tok"
    assert acquire_silent(mock_pca, ADO_SCOPES) == "ado-tok"
    assert mock_pca.acquire_token_silent.call_count == 2


# ---- AUTH-04: AuthExpired raised on BOTH failure paths ----

def test_silent_no_account_raises(mock_pca: MagicMock):
    mock_pca.get_accounts.return_value = []
    with pytest.raises(AuthExpired, match="no cached account"):
        acquire_silent(mock_pca, GRAPH_SCOPES)


def test_silent_returns_none_raises(mock_pca: MagicMock):
    mock_pca.get_accounts.return_value = [{"home_account_id": "x"}]
    mock_pca.acquire_token_silent.return_value = None
    with pytest.raises(AuthExpired, match="silent refresh returned None"):
        acquire_silent(mock_pca, GRAPH_SCOPES)


def test_silent_invalid_grant_raises(mock_pca: MagicMock):
    """Conditional Access revocation path: dict with error, no access_token."""
    mock_pca.get_accounts.return_value = [{"home_account_id": "x"}]
    mock_pca.acquire_token_silent.return_value = {
        "error": "invalid_grant",
        "error_description": "AADSTS50173: refresh token revoked",
    }
    with pytest.raises(AuthExpired, match="silent refresh failed.*invalid_grant|AADSTS50173"):
        acquire_silent(mock_pca, GRAPH_SCOPES)


def test_msal_ui_required_triggers_authexpired(mock_pca: MagicMock):
    """AUTH-04: dict with error key -> AuthExpired (so notify ladder fires)."""
    mock_pca.get_accounts.return_value = [{"home_account_id": "x"}]
    mock_pca.acquire_token_silent.return_value = {"error": "interaction_required"}
    with pytest.raises(AuthExpired):
        acquire_silent(mock_pca, GRAPH_SCOPES)


# ---- AUTH-02: DPAPI cache wired correctly ----

def test_dpapi_cache_roundtrip(tmp_state_dir: Path, cfg: Config, monkeypatch):
    """build_pca calls build_encrypted_persistence with the cache path."""
    captured = {}

    def fake_persistence(location: str):
        captured["location"] = location
        return MagicMock()

    monkeypatch.setattr("work_journal.auth.msal_client.build_encrypted_persistence", fake_persistence)
    monkeypatch.setattr("work_journal.auth.msal_client.PersistedTokenCache", MagicMock())
    with patch("msal.PublicClientApplication") as mock_pca_cls:
        build_pca(cfg, cache_path=tmp_state_dir / "appdata" / "token_cache.bin")
        assert captured["location"].endswith("token_cache.bin")
        mock_pca_cls.assert_called_once()
        kwargs = mock_pca_cls.call_args.kwargs
        assert kwargs["client_id"] == "client-uuid"
        assert kwargs["authority"] == "https://login.microsoftonline.com/tenant-uuid"


def test_default_cache_path_uses_platformdirs(tmp_state_dir: Path):
    """default_cache_path resolves under platformdirs.user_data_dir, NOT OneDrive."""
    path = default_cache_path()
    # tmp_state_dir fixture redirected user_data_dir to tmp_path/appdata
    assert path.name == "token_cache.bin"
    assert "appdata" in str(path).lower() or str(tmp_state_dir) in str(path)
