"""Source protocol + per-source adapters (ADO + Claude Code + Copilot CLI in v1).

M365 sources (Outlook/Calendar/Teams) deferred to v2 per
.planning/phases/02-sources/02-CONTEXT.md Pivot 2026-05-08.
"""
from work_journal.sources.base import (
    ActivityItem,
    ActivityKind,
    FetchResult,
    FetchStats,
    Source,
    SourceFailed,
)

__all__ = [
    "ActivityItem",
    "ActivityKind",
    "FetchResult",
    "FetchStats",
    "Source",
    "SourceFailed",
]
