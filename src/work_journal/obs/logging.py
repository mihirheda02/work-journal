"""Structlog dual-sink configuration.

Per D-04: JSON-line records to file (greppable with jq); key=value records to stdout
for interactive subcommands (bootstrap, doctor) -- eye-scannable.
Per D-05: TimedRotatingFileHandler when='midnight', backupCount=14, utc=True.
Per D-06: operational logs are local-only %LOCALAPPDATA% short-retention; the
user-facing journal in OneDrive is append-only forever and unaffected by log rotation.

T-1-02 mitigation: ``_redact_secrets`` processor scrubs token-shaped keys to '***'
BEFORE the renderer serializes -- defense in depth against accidental token logging.
"""
from __future__ import annotations

import logging
import logging.handlers
import sys
from pathlib import Path
from typing import Any

import platformdirs
import structlog

LOG_FILENAME = "work-journal.log"
BACKUP_COUNT = 14

# Mitigation T-1-02: any of these keys appearing in a structlog event_dict
# has its value replaced with '***' before rendering.
REDACT_KEYS: frozenset[str] = frozenset({
    "access_token",
    "refresh_token",
    "id_token",
    "Authorization",
    "authorization",
    "client_secret",
})

_SETUP_DONE = False  # idempotency flag


def log_dir() -> Path:
    """Return the log directory under %LOCALAPPDATA%/work-journal/Logs (per OBS-01).

    Resolved through ``platformdirs.user_log_dir`` at call time (not import time)
    so the test fixture monkeypatch on ``platformdirs.user_log_dir`` takes effect.

    `appauthor=False` suppresses platformdirs' Windows default of doubling the
    directory (`<appname>/<appname>`). Pre-Phase-5 builds left old logs at the
    doubled path; they are harmless and not migrated.
    """
    return Path(platformdirs.user_log_dir("work-journal", appauthor=False))


def _redact_secrets(
    logger: Any, method_name: str, event_dict: dict[str, Any]
) -> dict[str, Any]:
    """structlog processor: replace values for token-shaped keys with '***'."""
    for key in list(event_dict.keys()):
        if key in REDACT_KEYS:
            event_dict[key] = "***"
    return event_dict


def setup_logging(interactive: bool = False, run_id: str | None = None) -> None:
    """Configure structlog + stdlib logging handlers. Idempotent.

    Always wires a file handler (JSON-line, daily rotation, keep 14).
    If interactive=True, also wires a stdout stream handler (key=value).
    """
    global _SETUP_DONE

    d = log_dir()
    d.mkdir(parents=True, exist_ok=True)
    log_path = d / LOG_FILENAME

    file_handler = logging.handlers.TimedRotatingFileHandler(
        log_path,
        when="midnight",
        backupCount=BACKUP_COUNT,
        encoding="utf-8",
        utc=True,
    )
    file_handler.setFormatter(
        structlog.stdlib.ProcessorFormatter(processor=structlog.processors.JSONRenderer())
    )

    handlers: list[logging.Handler] = [file_handler]
    if interactive:
        # D-04: interactive sink is stdout (not stderr default) so users see records inline.
        stream_handler = logging.StreamHandler(stream=sys.stdout)
        stream_handler.setFormatter(
            structlog.stdlib.ProcessorFormatter(
                processor=structlog.dev.ConsoleRenderer(colors=False)
            )
        )
        handlers.append(stream_handler)

    logging.basicConfig(level=logging.INFO, handlers=handlers, force=True)

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            _redact_secrets,
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.INFO),
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=False,
    )

    if run_id:
        bind_run_id(run_id)

    _SETUP_DONE = True


def bind_run_id(run_id: str) -> None:
    """Attach run_id to every subsequent log record (thread-safe via contextvars)."""
    structlog.contextvars.bind_contextvars(run_id=run_id)


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    """Return a structlog BoundLogger. Caller may pass module __name__."""
    return structlog.get_logger(name) if name else structlog.get_logger()
