"""Auth tests: `az account get-access-token` shell-out, in-memory caching, AuthExpired paths.

All tests mock subprocess.run so no real `az` invocation happens.
Real az flow is a manual smoke test (run `work-journal bootstrap` against the corp tenant).
"""
from __future__ import annotations

import json
import subprocess
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pytest

from work_journal.auth.az_token import (
    REFRESH_BEFORE_EXPIRY,
    clear_cache,
    get_token,
)
from work_journal.auth.scopes import ADO_RESOURCE, GRAPH_RESOURCE
from work_journal.exceptions import AuthExpired


@pytest.fixture(autouse=True)
def _reset_cache():
    """Each test starts with an empty in-memory token cache."""
    clear_cache()
    yield
    clear_cache()


def _make_proc(stdout: str = "", stderr: str = "", rc: int = 0) -> MagicMock:
    proc = MagicMock(spec=subprocess.CompletedProcess)
    proc.stdout = stdout
    proc.stderr = stderr
    proc.returncode = rc
    return proc


def _payload(token: str = "tok-graph", expires_in_minutes: int = 60) -> str:
    expires = datetime.now(timezone.utc) + timedelta(minutes=expires_in_minutes)
    return json.dumps({
        "accessToken": token,
        "expiresOn": expires.isoformat(),
        "subscription": "00000000-0000-0000-0000-000000000000",
        "tenant": "00000000-0000-0000-0000-000000000001",
        "tokenType": "Bearer",
    })


# ---- get_token happy path: shell-out, parse, return ----

def test_get_token_returns_access_token():
    with patch("work_journal.auth.az_token.shutil.which", return_value="/usr/bin/az"), \
         patch("work_journal.auth.az_token.subprocess.run", return_value=_make_proc(_payload("graph-tok"))):
        assert get_token(GRAPH_RESOURCE) == "graph-tok"


def test_get_token_invokes_az_with_resource():
    with patch("work_journal.auth.az_token.shutil.which", return_value="/usr/bin/az"), \
         patch("work_journal.auth.az_token.subprocess.run", return_value=_make_proc(_payload())) as mock_run:
        get_token(GRAPH_RESOURCE)
        args = mock_run.call_args.args[0]
        assert args[0] == "/usr/bin/az"
        assert "account" in args and "get-access-token" in args
        assert "--resource" in args
        assert args[args.index("--resource") + 1] == GRAPH_RESOURCE
        assert "--output" in args
        assert args[args.index("--output") + 1] == "json"


# ---- in-memory cache: same resource within expiry returns cached value ----

def test_get_token_cache_hit_avoids_second_subprocess():
    with patch("work_journal.auth.az_token.shutil.which", return_value="/usr/bin/az"), \
         patch("work_journal.auth.az_token.subprocess.run", return_value=_make_proc(_payload("tok-1"))) as mock_run:
        assert get_token(GRAPH_RESOURCE) == "tok-1"
        assert get_token(GRAPH_RESOURCE) == "tok-1"
        assert mock_run.call_count == 1


def test_get_token_cache_keyed_by_resource():
    """Graph and ADO each get their own cache slot."""
    payloads = iter([_payload("graph-tok"), _payload("ado-tok")])
    def stub(*args, **kwargs):
        return _make_proc(next(payloads))
    with patch("work_journal.auth.az_token.shutil.which", return_value="/usr/bin/az"), \
         patch("work_journal.auth.az_token.subprocess.run", side_effect=stub) as mock_run:
        assert get_token(GRAPH_RESOURCE) == "graph-tok"
        assert get_token(ADO_RESOURCE) == "ado-tok"
        assert mock_run.call_count == 2


def test_get_token_refetches_when_near_expiry():
    """A token within REFRESH_BEFORE_EXPIRY of expiry is treated as stale and re-fetched."""
    payloads = iter([
        _payload("stale-tok", expires_in_minutes=int(REFRESH_BEFORE_EXPIRY.total_seconds() / 60) - 1),
        _payload("fresh-tok", expires_in_minutes=60),
    ])
    def stub(*args, **kwargs):
        return _make_proc(next(payloads))
    with patch("work_journal.auth.az_token.shutil.which", return_value="/usr/bin/az"), \
         patch("work_journal.auth.az_token.subprocess.run", side_effect=stub):
        assert get_token(GRAPH_RESOURCE) == "stale-tok"
        # Within the safety window — should NOT serve cached, should re-fetch
        assert get_token(GRAPH_RESOURCE) == "fresh-tok"


# ---- AuthExpired: az missing, az login required, parse failures ----

def test_get_token_raises_when_az_not_on_path():
    with patch("work_journal.auth.az_token.shutil.which", return_value=None):
        with pytest.raises(AuthExpired, match="Azure CLI"):
            get_token(GRAPH_RESOURCE)


def test_get_token_raises_when_az_login_required():
    """az's stderr mentions 'az login' when refresh tokens are gone."""
    err = "Please run 'az login' to setup account."
    with patch("work_journal.auth.az_token.shutil.which", return_value="/usr/bin/az"), \
         patch("work_journal.auth.az_token.subprocess.run",
               return_value=_make_proc(stderr=err, rc=1)):
        with pytest.raises(AuthExpired, match="az login required"):
            get_token(GRAPH_RESOURCE)


def test_get_token_raises_on_aadsts_error_in_stderr():
    err = "AADSTS50158: External challenge could not be satisfied."
    with patch("work_journal.auth.az_token.shutil.which", return_value="/usr/bin/az"), \
         patch("work_journal.auth.az_token.subprocess.run",
               return_value=_make_proc(stderr=err, rc=1)):
        with pytest.raises(AuthExpired, match="az login required"):
            get_token(GRAPH_RESOURCE)


def test_get_token_raises_on_other_nonzero_exit():
    with patch("work_journal.auth.az_token.shutil.which", return_value="/usr/bin/az"), \
         patch("work_journal.auth.az_token.subprocess.run",
               return_value=_make_proc(stderr="some weird az failure", rc=2)):
        with pytest.raises(AuthExpired, match="exit=2"):
            get_token(GRAPH_RESOURCE)


def test_get_token_raises_on_invalid_json():
    with patch("work_journal.auth.az_token.shutil.which", return_value="/usr/bin/az"), \
         patch("work_journal.auth.az_token.subprocess.run",
               return_value=_make_proc(stdout="<html>error page</html>", rc=0)):
        with pytest.raises(AuthExpired, match="non-JSON"):
            get_token(GRAPH_RESOURCE)


def test_get_token_raises_on_missing_payload_keys():
    with patch("work_journal.auth.az_token.shutil.which", return_value="/usr/bin/az"), \
         patch("work_journal.auth.az_token.subprocess.run",
               return_value=_make_proc(stdout=json.dumps({"foo": "bar"}), rc=0)):
        with pytest.raises(AuthExpired, match="missing accessToken"):
            get_token(GRAPH_RESOURCE)


def test_get_token_raises_on_subprocess_timeout():
    with patch("work_journal.auth.az_token.shutil.which", return_value="/usr/bin/az"), \
         patch("work_journal.auth.az_token.subprocess.run",
               side_effect=subprocess.TimeoutExpired(cmd="az", timeout=30.0)):
        with pytest.raises(AuthExpired, match="timed out"):
            get_token(GRAPH_RESOURCE)


# ---- resource constants are the values we expect ----

def test_graph_resource_constant():
    assert GRAPH_RESOURCE == "https://graph.microsoft.com"


def test_ado_resource_constant():
    """The well-known Microsoft AppId for Azure DevOps."""
    assert ADO_RESOURCE == "499b84ac-1321-427f-aa17-267ca6975798"
