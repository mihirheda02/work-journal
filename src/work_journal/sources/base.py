"""Source protocol + canonical ActivityItem dataclass.

Per .planning/phases/02-sources/02-CONTEXT.md Pivot 2026-05-08:
  - v1 ActivityItem.kind enum: pr_authored | pr_review | work_item | coding_session.
  - M365-derived kinds (mail-sent, mail-reply, calendar-event,
    chat-msg) are NOT in the v1 enum (deferred to v2 along with the
    M365 sources).

Per D-06 (FetchResult shape), D-07 (frozen dataclass), D-08 (UTC window),
D-09 (source-local drops only - accumulate in dropped_breakdown, never raise
on per-item failures).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, Protocol, runtime_checkable

from work_journal.exceptions import WorkJournalError

# The four v1 kinds. Locked here so the type-checker rejects stale references
# to v2-deferred kinds (email_sent, meeting, etc.) anywhere in the codebase.
ActivityKind = Literal[
    "pr_authored",
    "pr_review",
    "work_item",
    "coding_session",
]

FetchStatus = Literal["ok", "failed", "partial"]


class SourceFailed(WorkJournalError):
    """Whole-source breakage (auth gone, network down, schema unrecognizable).

    Sources do NOT raise this for per-item failures - those accumulate in
    FetchStats.dropped_breakdown. SourceFailed is the wire surface between
    a source and the harvest orchestrator (Phase 4) when fetch_status='failed'.
    """


@dataclass(frozen=True)
class ActivityItem:
    """One canonical unit of activity emitted by any source.

    Frozen per D-07 - once a source emits an item it MUST NOT be mutated by
    downstream filter/summarize layers. Citation discipline (FILT-03) depends
    on every payload field being verbatim from a real source artifact.
    """
    kind: ActivityKind
    source: str               # "ado" | "claude" | "copilot"
    occurred_at: datetime     # MUST be tz-aware UTC (Pitfall #11)
    payload: dict[str, Any]


@dataclass(frozen=True)
class FetchStats:
    source_name: str
    raw_count: int
    kept_count: int
    dropped_breakdown: dict[str, int]
    fetch_status: FetchStatus
    error: str | None = None


@dataclass(frozen=True)
class FetchResult:
    items: list[ActivityItem] = field(default_factory=list)
    stats: FetchStats = field(default_factory=lambda: FetchStats(
        source_name="",
        raw_count=0,
        kept_count=0,
        dropped_breakdown={},
        fetch_status="ok",
        error=None,
    ))


@runtime_checkable
class Source(Protocol):
    """The contract every concrete source implements (ado.py, claude.py, copilot.py).

    Implementations:
      - Receive a (start_utc, end_utc) tuple. Both elements MUST be tz-aware UTC.
      - Apply source-local drops inline (D-09); cross-cutting filtering lives in Phase 3.
      - On per-item failure: increment dropped_breakdown, do NOT raise.
      - On whole-source failure: return FetchResult with stats.fetch_status='failed' and an error string.
        Sources MUST NOT raise out of fetch() except for programming errors (TypeError/ValueError on internal bugs).
    """

    name: str  # short identifier matching FetchStats.source_name (e.g., "ado")

    def fetch(self, window: tuple[datetime, datetime]) -> FetchResult: ...
