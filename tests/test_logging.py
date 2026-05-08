"""OBS-01, OBS-02: structlog dual-sink, log path, rotation, secret redaction."""
from __future__ import annotations

import json
import logging
import logging.handlers
from pathlib import Path

import structlog

from work_journal.obs.logging import (
    BACKUP_COUNT,
    LOG_FILENAME,
    REDACT_KEYS,
    _redact_secrets,
    bind_run_id,
    get_logger,
    log_dir,
    setup_logging,
)


def _close_root_handlers() -> None:
    """Close + detach root handlers between tests so tmp_state_dir files release."""
    root = logging.getLogger()
    for h in list(root.handlers):
        try:
            h.flush()
            h.close()
        except Exception:
            pass
        root.removeHandler(h)
    structlog.contextvars.clear_contextvars()


def test_log_dir_under_localappdata(tmp_state_dir: Path):
    """OBS-01: logs under %LOCALAPPDATA%/work-journal/logs (per platformdirs.user_log_dir)."""
    try:
        d = log_dir()
        # tmp_state_dir fixture redirects user_log_dir to tmp_path/logs
        assert "logs" in str(d).lower() or str(tmp_state_dir) in str(d)
    finally:
        _close_root_handlers()


def test_rotating_file_handler_path(tmp_state_dir: Path):
    """OBS-02: file handler is TimedRotatingFileHandler with backupCount=14."""
    try:
        setup_logging(interactive=False)
        root = logging.getLogger()
        rotating = [
            h for h in root.handlers if isinstance(h, logging.handlers.TimedRotatingFileHandler)
        ]
        assert len(rotating) == 1
        h = rotating[0]
        assert h.backupCount == BACKUP_COUNT
        assert h.when.upper() == "MIDNIGHT"
        # utc=True so rollover is predictable across DST
        assert h.utc is True
        assert Path(h.baseFilename).name == LOG_FILENAME
    finally:
        _close_root_handlers()


def test_setup_idempotent(tmp_state_dir: Path):
    try:
        setup_logging(interactive=False)
        first_count = len(logging.getLogger().handlers)
        setup_logging(interactive=False)
        # force=True in basicConfig means handlers are replaced, not duplicated
        assert len(logging.getLogger().handlers) == first_count
    finally:
        _close_root_handlers()


def test_interactive_adds_stream_handler(tmp_state_dir: Path):
    try:
        setup_logging(interactive=True)
        root = logging.getLogger()
        stream = [
            h
            for h in root.handlers
            if isinstance(h, logging.StreamHandler)
            and not isinstance(h, logging.handlers.TimedRotatingFileHandler)
        ]
        assert len(stream) >= 1
    finally:
        _close_root_handlers()


def test_non_interactive_no_stream_handler(tmp_state_dir: Path):
    try:
        setup_logging(interactive=False)
        root = logging.getLogger()
        # No bare StreamHandler (only the file handler, which subclasses StreamHandler too --
        # filter to non-rotating)
        plain_streams = [
            h
            for h in root.handlers
            if isinstance(h, logging.StreamHandler)
            and not isinstance(h, logging.handlers.TimedRotatingFileHandler)
        ]
        assert plain_streams == []
    finally:
        _close_root_handlers()


# ---- T-1-02 mitigation: _redact_secrets processor ----


def test_redact_keys_includes_token_variants():
    for k in ("access_token", "refresh_token", "id_token", "Authorization", "authorization"):
        assert k in REDACT_KEYS


def test_redact_replaces_values_with_stars():
    ed = {
        "event": "auth_call",
        "access_token": "eyJ0eXAiOi...secret...",
        "refresh_token": "0.AXoA...",
        "id_token": "eyJ0eXAi...",
        "Authorization": "Bearer secret-bearer-string",
        "user_id": "alice",  # NOT redacted
    }
    out = _redact_secrets(None, "info", ed)
    assert out["access_token"] == "***"
    assert out["refresh_token"] == "***"
    assert out["id_token"] == "***"
    assert out["Authorization"] == "***"
    assert out["user_id"] == "alice"


def test_redact_no_op_when_no_secret_keys():
    ed = {"event": "ok", "user_id": "alice"}
    out = _redact_secrets(None, "info", ed)
    assert out == ed


# ---- End-to-end: real log call writes JSON to file with redaction applied ----


def test_end_to_end_json_file_log_redacts(tmp_state_dir: Path):
    try:
        setup_logging(interactive=False)
        log = get_logger("test")
        log.info("got_token", access_token="DO-NOT-LEAK-12345", user="alice")

        # Flush and read file
        for h in logging.getLogger().handlers:
            h.flush()
        log_path = log_dir() / LOG_FILENAME
        content = log_path.read_text(encoding="utf-8")
        # Token must NOT appear; *** must
        assert "DO-NOT-LEAK-12345" not in content
        assert "***" in content
        # Should be parseable JSON line(s)
        found = False
        for line in content.splitlines():
            if line.strip():
                rec = json.loads(line)
                if rec.get("event") == "got_token":
                    assert rec["access_token"] == "***"
                    assert rec["user"] == "alice"
                    found = True
        assert found, "got_token event not found in log file"
    finally:
        _close_root_handlers()


def test_interactive_renders_keyvalue_to_stdout(capsys, tmp_state_dir: Path):
    """W4 / D-04: when interactive=True the stdout sink renders key=value
    (ConsoleRenderer) records, not just JSON. Verifies the renderer is wired,
    not just that the handler is attached."""
    try:
        setup_logging(interactive=True)
        log = structlog.get_logger()
        log.info("hello_world", foo="bar", n=42)
        # Flush all handlers
        for h in logging.getLogger().handlers:
            h.flush()
        captured = capsys.readouterr()
        # ConsoleRenderer writes to stdout; check the event name and a key=value pair appear
        assert "hello_world" in captured.out
        # ConsoleRenderer formats kwargs as 'foo=bar' (or 'foo='bar'' depending on version)
        assert "foo=" in captured.out
        # The numeric kwarg
        assert "n=42" in captured.out or "n='42'" in captured.out
    finally:
        _close_root_handlers()


def test_bind_run_id_appears_in_records(tmp_state_dir: Path):
    try:
        setup_logging(interactive=False)
        bind_run_id("run-xyz-123")
        log = get_logger("test")
        log.info("started")
        for h in logging.getLogger().handlers:
            h.flush()
        log_path = log_dir() / LOG_FILENAME
        content = log_path.read_text(encoding="utf-8")
        assert "run-xyz-123" in content
    finally:
        _close_root_handlers()
