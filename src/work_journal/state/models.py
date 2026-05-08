"""Pydantic v2 models for persisted state.

Per D-02: pydantic v2 for persisted/loaded types so schema drift surfaces as
a structured ValidationError with field paths instead of failing later as AttributeError.
Per D-03: schema_version present from day one; no silent auto-upgrade.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field, field_validator

SCHEMA_VERSION: int = 1

DEFAULT_SOURCE_KEYS: list[str] = [
    "graph_mail",
    "graph_calendar",
    "graph_teams",
    "ado_pr",
    "ado_workitems",
    "local_sessions",
]

MAX_PROCESSED_SESSION_IDS: int = 500


class SourceWatermark(BaseModel):
    """Per-source resumability watermark.

    Per STATE-03: each source watermark advances independently — a Graph 429
    mid-run does not lose ADO progress.
    """

    last_item_timestamp_utc: datetime | None = None
    last_run_status: Literal["ok", "failed", "never"] = "never"

    @field_validator("last_item_timestamp_utc")
    @classmethod
    def _must_be_aware_utc(cls, v: datetime | None) -> datetime | None:
        if v is None:
            return v
        if v.tzinfo is None:
            raise ValueError("last_item_timestamp_utc must be timezone-aware UTC")
        return v.astimezone(timezone.utc)


class RunState(BaseModel):
    """Top-level persisted state. One instance per laptop, written to %LOCALAPPDATA%/work-journal/state.json."""

    schema_version: int = SCHEMA_VERSION
    last_successful_run_utc: datetime | None = None
    notes_to_self_chat_id: str | None = None
    watermarks: dict[str, SourceWatermark] = Field(
        default_factory=lambda: {k: SourceWatermark() for k in DEFAULT_SOURCE_KEYS}
    )
    processed_session_ids: list[str] = Field(default_factory=list)

    @field_validator("last_successful_run_utc")
    @classmethod
    def _must_be_aware_utc(cls, v: datetime | None) -> datetime | None:
        if v is None:
            return v
        if v.tzinfo is None:
            raise ValueError("last_successful_run_utc must be timezone-aware UTC")
        return v.astimezone(timezone.utc)

    @field_validator("processed_session_ids")
    @classmethod
    def _enforce_cap(cls, v: list[str]) -> list[str]:
        """Cap on load too: defensive against externally-edited state.json."""
        if len(v) > MAX_PROCESSED_SESSION_IDS:
            return v[-MAX_PROCESSED_SESSION_IDS:]
        return v

    def add_processed_session_id(self, session_id: str) -> None:
        """Append session_id; trim oldest entries to keep length <= MAX_PROCESSED_SESSION_IDS."""
        self.processed_session_ids.append(session_id)
        if len(self.processed_session_ids) > MAX_PROCESSED_SESSION_IDS:
            excess = len(self.processed_session_ids) - MAX_PROCESSED_SESSION_IDS
            del self.processed_session_ids[:excess]
