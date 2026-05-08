"""Atomic state persistence with versioned pydantic schema."""

from work_journal.state.models import (
    DEFAULT_SOURCE_KEYS,
    MAX_PROCESSED_SESSION_IDS,
    SCHEMA_VERSION,
    RunState,
    SourceWatermark,
)
from work_journal.state.store import default_state_path, load, save

__all__ = [
    "DEFAULT_SOURCE_KEYS",
    "MAX_PROCESSED_SESSION_IDS",
    "RunState",
    "SCHEMA_VERSION",
    "SourceWatermark",
    "default_state_path",
    "load",
    "save",
]
