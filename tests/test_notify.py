"""NOTIF-01..03: 4-rung failure-notify ladder, Teams send, cascade semantics, heartbeat."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from work_journal.notify._sanitize import sanitize_for_notification
from work_journal.notify.event_log import notify_event_log
from work_journal.notify.ladder import (
    HEARTBEAT_STALE_EXIT_CODE,
    heartbeat_check,
    notify_failure,
)
from work_journal.notify.onedrive_failure import notify_onedrive_failure_md
from work_journal.notify.teams import notify_teams
from work_journal.state import RunState


# ---- Sanitization (T-1-05) ----

def test_sanitize_redacts_access_token():
    s = "Failed: access_token=eyJ0eXAiOi.long.tokenstring"
    out = sanitize_for_notification(s)
    assert "eyJ0eXAi" not in out
    assert "access_token=***" in out


def test_sanitize_redacts_bearer():
    s = "401: Authorization Bearer abc123def456ghi789"
    out = sanitize_for_notification(s)
    assert "abc123def456ghi789" not in out
    assert "***" in out


def test_sanitize_passthrough_safe_text():
    s = "Failed to read state.json"
    assert sanitize_for_notification(s) == s


# ---- NOTIF-01: Teams Notes-to-Self send ----

def test_rung1_teams_notes_to_self_send(tmp_state_dir: Path):
    """notify_teams POSTs to /chats/{id}/messages with timeout, Bearer header."""
    state = RunState(notes_to_self_chat_id="chat-id-cached")
    mock_post = MagicMock()
    mock_post.return_value = MagicMock(status_code=201, raise_for_status=MagicMock())

    notify_teams(
        error=RuntimeError("boom"),
        run_id="run-1",
        state=state,
        acquire_token=lambda: "fake-token",
        http_post=mock_post,
    )

    mock_post.assert_called_once()
    url = mock_post.call_args.args[0]
    assert "/chats/chat-id-cached/messages" in url
    kwargs = mock_post.call_args.kwargs
    assert kwargs["timeout"] == 10.0
    assert kwargs["headers"]["Authorization"] == "Bearer fake-token"
    assert "boom" in kwargs["json"]["body"]["content"]
    assert "run-1" in kwargs["json"]["body"]["content"]


def test_chat_id_cached_after_resolution(tmp_state_dir: Path):
    """First call resolves chatId; saves to state; subsequent send uses cached value."""
    state = RunState(notes_to_self_chat_id=None)
    save_calls = []

    def fake_save(s):
        save_calls.append(s.notes_to_self_chat_id)

    mock_post = MagicMock()
    mock_post.side_effect = [
        MagicMock(raise_for_status=MagicMock(), json=lambda: {"id": "resolved-chat-id"}),
        MagicMock(raise_for_status=MagicMock()),
    ]

    notify_teams(
        error=RuntimeError("boom"),
        run_id="run-1",
        state=state,
        acquire_token=lambda: "fake-token",
        http_post=mock_post,
        save_state=fake_save,
    )
    assert state.notes_to_self_chat_id == "resolved-chat-id"
    assert save_calls == ["resolved-chat-id"]


def test_authexpired_with_no_chatid_fastpaths_via_rung_unavailable():
    """W2: when error is AuthExpired and state has no cached chatId, notify_teams
    raises RungUnavailable IMMEDIATELY (no token call, no HTTP call) so the
    cascade skips the 10-second auth timeout."""
    from work_journal.exceptions import AuthExpired as _AE
    from work_journal.notify.teams import RungUnavailable

    state = RunState(notes_to_self_chat_id=None)
    token_calls = []
    post_calls = []

    def fake_acquire():
        token_calls.append(1)
        return "t"

    def fake_post(*a, **kw):
        post_calls.append(1)
        return MagicMock(raise_for_status=MagicMock())

    with pytest.raises(RungUnavailable):
        notify_teams(
            error=_AE("refresh failed"),
            run_id="r",
            state=state,
            acquire_token=fake_acquire,
            http_post=fake_post,
        )
    assert token_calls == []
    assert post_calls == []


def test_teams_message_truncated_at_500_chars():
    state = RunState(notes_to_self_chat_id="c")
    mock_post = MagicMock()
    mock_post.return_value = MagicMock(raise_for_status=MagicMock())
    long_err = RuntimeError("x" * 1000)
    notify_teams(
        error=long_err, run_id="r", state=state,
        acquire_token=lambda: "t", http_post=mock_post,
    )
    content = mock_post.call_args.kwargs["json"]["body"]["content"]
    assert "..." in content


# ---- NOTIF-02: cascade semantics ----

def test_rung_cascade_on_failure(tmp_state_dir: Path):
    """Rung 1 raises -> rung 2 (toast) invoked -> rung 2 succeeds -> rungs 3-5 NOT called."""
    state = RunState()
    teams_calls, toast_calls, onedrive_calls, eventlog_calls = [], [], [], []

    def teams_fn(e, r, s):
        teams_calls.append(1)
        raise RuntimeError("teams down")

    def toast_fn(e, r):
        toast_calls.append(1)

    def onedrive_fn(e, r):
        onedrive_calls.append(1)
        return Path("/fake")

    def eventlog_fn(e, r):
        eventlog_calls.append(1)

    result = notify_failure(
        error=RuntimeError("orig"),
        run_id="r",
        state=state,
        teams_fn=teams_fn,
        toast_fn=toast_fn,
        onedrive_fn=onedrive_fn,
        eventlog_fn=eventlog_fn,
    )
    assert result == "toast"
    assert len(teams_calls) == 1
    assert len(toast_calls) == 1
    assert len(onedrive_calls) == 0
    assert len(eventlog_calls) == 0


def test_cascade_skips_dead_teams_and_toast_to_onedrive(tmp_state_dir: Path):
    """Rungs 1+2 both fail (Teams scope-missing, toast machine without PowerShell?) -> OneDrive succeeds."""
    state = RunState()

    def teams_fn(e, r, s): raise RuntimeError("teams scope missing")
    def toast_fn(e, r): raise RuntimeError("powershell missing")
    def onedrive_fn(e, r): return Path("/fake/FAILURE-r.md")

    result = notify_failure(
        error=RuntimeError("orig"), run_id="r", state=state,
        teams_fn=teams_fn, toast_fn=toast_fn, onedrive_fn=onedrive_fn,
    )
    assert result == "onedrive_failure_md"


def test_full_cascade_to_local_log(tmp_state_dir: Path):
    """All upper rungs fail; rung 5 (local log) succeeds."""
    state = RunState()

    def teams_fn(e, r, s): raise RuntimeError("teams")
    def toast_fn(e, r): raise RuntimeError("toast")
    def onedrive_fn(e, r): raise RuntimeError("onedrive")
    def eventlog_fn(e, r): raise RuntimeError("eventlog")

    result = notify_failure(
        error=RuntimeError("orig"), run_id="r", state=state,
        teams_fn=teams_fn, toast_fn=toast_fn,
        onedrive_fn=onedrive_fn, eventlog_fn=eventlog_fn,
    )
    assert result == "local_log"


def test_final_rung_never_raises(tmp_state_dir: Path):
    """Final rung (local log) is wrapped in try/except too — even if logger.error throws,
    notify_failure returns None instead of propagating."""
    state = RunState()
    bad_logger = MagicMock()
    bad_logger.error.side_effect = RuntimeError("logger broken")

    def teams_fn(e, r, s): raise RuntimeError("teams")
    def toast_fn(e, r): raise RuntimeError("toast")
    def onedrive_fn(e, r): raise RuntimeError("onedrive")
    def eventlog_fn(e, r): raise RuntimeError("eventlog")

    result = notify_failure(
        error=RuntimeError("orig"), run_id="r", state=state,
        teams_fn=teams_fn, toast_fn=toast_fn,
        onedrive_fn=onedrive_fn, eventlog_fn=eventlog_fn,
        logger=bad_logger,
    )
    assert result is None


# ---- Rung 2: OneDrive FAILURE-*.md ----

def test_onedrive_failure_md_writes_atomically(tmp_state_dir: Path, fake_onedrive: Path):
    err = RuntimeError("oops")
    result_path = notify_onedrive_failure_md(
        err, run_id="r-1",
        now=datetime(2026, 5, 7, 17, 30, 0, tzinfo=timezone.utc),
    )
    assert result_path.exists()
    assert result_path.name.startswith("FAILURE-2026-05-07T173000")
    content = result_path.read_text(encoding="utf-8")
    assert "r-1" in content
    assert "oops" in content
    leftovers = list(result_path.parent.glob("FAILURE-*.tmp.*"))
    assert leftovers == []


def test_onedrive_failure_md_sanitizes_trace(tmp_state_dir: Path, fake_onedrive: Path):
    err = RuntimeError("bad: access_token=eyJsecretvalue123")
    path = notify_onedrive_failure_md(err, run_id="r")
    content = path.read_text(encoding="utf-8")
    assert "eyJsecretvalue123" not in content


# ---- Rung 3: Event Log via eventcreate.exe ----

def test_event_log_calls_eventcreate(monkeypatch):
    """Rung 3 invokes eventcreate.exe with /T ERROR /L APPLICATION /SO WorkJournal."""
    captured = {}

    def fake_run(args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = kwargs

    notify_event_log(RuntimeError("boom"), run_id="r-1", run=fake_run)
    assert captured["args"][0] == "eventcreate.exe"
    assert "/T" in captured["args"]
    assert "ERROR" in captured["args"]
    assert "/L" in captured["args"]
    assert "APPLICATION" in captured["args"]
    assert "/SO" in captured["args"]
    assert "WorkJournal" in captured["args"]
    assert captured["kwargs"]["check"] is True
    assert captured["kwargs"]["timeout"] == 10


# ---- NOTIF-03 / D-07: heartbeat ----

def test_heartbeat_fresh_returns_zero():
    now = datetime(2026, 5, 7, tzinfo=timezone.utc)
    state = RunState(last_successful_run_utc=now - timedelta(days=1))
    rc = heartbeat_check(state, now=lambda: now, eventlog_fn=lambda e, r: None)
    assert rc == 0


def test_heartbeat_stale_returns_3_and_writes_eventlog():
    now = datetime(2026, 5, 7, tzinfo=timezone.utc)
    state = RunState(last_successful_run_utc=now - timedelta(days=10))
    eventlog_calls = []
    rc = heartbeat_check(
        state, now=lambda: now,
        eventlog_fn=lambda e, r: eventlog_calls.append((e, r)),
    )
    assert rc == HEARTBEAT_STALE_EXIT_CODE == 3
    assert len(eventlog_calls) == 1
    assert eventlog_calls[0][1] == "heartbeat"


def test_heartbeat_never_run_treated_stale():
    now = datetime(2026, 5, 7, tzinfo=timezone.utc)
    state = RunState(last_successful_run_utc=None)
    rc = heartbeat_check(state, now=lambda: now, eventlog_fn=lambda e, r: None)
    assert rc == 3


# ---- Rung 2: Windows toast notification ----

def test_toast_invokes_powershell_with_env_vars(monkeypatch):
    """notify_toast shells out to powershell.exe with title+body via env vars (no injection)."""
    from work_journal.notify import toast as toast_mod
    captured = {}

    def fake_run(args, **kwargs):
        captured["args"] = args
        captured["env"] = kwargs.get("env", {})
        captured["input"] = kwargs.get("input", "")
        return MagicMock(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(toast_mod.subprocess, "run", fake_run)
    toast_mod.notify_toast(RuntimeError("boom-msg"), run_id="run-123")

    assert captured["args"][0] == "powershell.exe"
    assert "-NoProfile" in captured["args"]
    assert "-NonInteractive" in captured["args"]
    # Title and body land in env vars, NOT interpolated into the script
    assert captured["env"]["WJ_TOAST_TITLE"] == "work-journal failure (run run-123)"
    assert "boom-msg" in captured["env"]["WJ_TOAST_BODY"]
    # Body explains where the markdown trail is
    assert "FAILURE-" in captured["env"]["WJ_TOAST_BODY"]
    # Script source itself does NOT contain the user-controlled error text
    assert "boom-msg" not in captured["input"]


def test_toast_raises_on_nonzero_exit_so_ladder_cascades(monkeypatch):
    from work_journal.notify import toast as toast_mod

    def fake_run(args, **kwargs):
        return MagicMock(returncode=1, stdout="", stderr="powershell parse error")

    monkeypatch.setattr(toast_mod.subprocess, "run", fake_run)
    with pytest.raises(RuntimeError, match="toast notify exit=1"):
        toast_mod.notify_toast(RuntimeError("x"), run_id="r")


def test_toast_sanitizes_token_in_body(monkeypatch):
    """Token-shaped substrings in the error message must be redacted before egress."""
    from work_journal.notify import toast as toast_mod
    captured = {}

    def fake_run(args, **kwargs):
        captured["env"] = kwargs.get("env", {})
        return MagicMock(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(toast_mod.subprocess, "run", fake_run)
    err = RuntimeError("Bearer abc.def.ghi-this-is-a-token leaked in trace")
    toast_mod.notify_toast(err, run_id="r")
    # _sanitize.sanitize_for_notification redacts Bearer / access_token shapes
    assert "abc.def.ghi" not in captured["env"]["WJ_TOAST_BODY"]


def test_toast_truncates_long_body(monkeypatch):
    from work_journal.notify import toast as toast_mod
    captured = {}

    def fake_run(args, **kwargs):
        captured["env"] = kwargs.get("env", {})
        return MagicMock(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(toast_mod.subprocess, "run", fake_run)
    long = "x" * 10_000
    toast_mod.notify_toast(RuntimeError(long), run_id="r")
    # MAX_TOAST_BODY_CHARS=200 + " — see OneDrive..." trailer
    assert len(captured["env"]["WJ_TOAST_BODY"]) < 300
    assert captured["env"]["WJ_TOAST_BODY"].count("x") < 250

