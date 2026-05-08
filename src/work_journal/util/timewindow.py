"""Pure time-window math. Single home for ALL UTC<->local-tz, calendar-day partitioning,
and 7-day cap logic per STATE-06.

Invariants:
  - Internal/state datetimes are ALWAYS timezone-aware UTC (per STATE-07).
  - Day partitioning uses LOCAL timezone boundaries (a 6:30am email belongs to
    that day's journal entry, not yesterday's UTC day).
  - Catch-up window is hard-capped at 7 days (per STATE-05).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

DEFAULT_MAX_CATCHUP_DAYS: int = 7


def ensure_aware_utc(dt: datetime) -> datetime:
    """Coerce a datetime to timezone-aware UTC. Raises ValueError if naive.

    Naive datetimes are a bug per RESEARCH cross-cutting concerns:
    ALWAYS use datetime.now(timezone.utc), NEVER datetime.utcnow().
    """
    if dt.tzinfo is None:
        raise ValueError(
            "naive datetime passed; all internal datetimes MUST be timezone-aware UTC. "
            "Use datetime.now(timezone.utc), not datetime.utcnow()."
        )
    return dt.astimezone(timezone.utc)


def clamp_to_max_days(
    start_utc: datetime,
    end_utc: datetime,
    max_days: int = DEFAULT_MAX_CATCHUP_DAYS,
) -> tuple[datetime, datetime]:
    """Clamp the window so its width is at most max_days.

    Returns (max(start, end - max_days), end). If start > end, raises ValueError.
    """
    start_utc = ensure_aware_utc(start_utc)
    end_utc = ensure_aware_utc(end_utc)
    if start_utc > end_utc:
        raise ValueError(f"start_utc ({start_utc}) > end_utc ({end_utc})")
    max_start = end_utc - timedelta(days=max_days)
    return (max(start_utc, max_start), end_utc)


def partition_by_local_day(
    start_utc: datetime, end_utc: datetime, local_tz: ZoneInfo
) -> list[tuple[date, datetime, datetime]]:
    """Partition [start_utc, end_utc] into per-local-calendar-day chunks.

    Returns list of (day_local_date, chunk_start_utc, chunk_end_utc) tuples.
    Boundary days are clipped to the original window edges.

    Example: window 2026-05-06T22:00:00Z .. 2026-05-08T03:00:00Z, tz=America/Los_Angeles (UTC-7 PDT)
        -> day 2026-05-06: chunk_start=2026-05-06T22:00Z (15:00 local), chunk_end=2026-05-07T07:00Z (00:00 next day local)
           day 2026-05-07: chunk_start=2026-05-07T07:00Z (00:00 local), chunk_end=2026-05-08T03:00Z (20:00 local)
    """
    start_utc = ensure_aware_utc(start_utc)
    end_utc = ensure_aware_utc(end_utc)
    if start_utc > end_utc:
        raise ValueError(f"start_utc ({start_utc}) > end_utc ({end_utc})")

    out: list[tuple[date, datetime, datetime]] = []
    cursor = start_utc
    while cursor < end_utc:
        local_cursor = cursor.astimezone(local_tz)
        day = local_cursor.date()
        # Compute next local midnight in UTC
        next_midnight_local = datetime.combine(
            day, datetime.min.time(), tzinfo=local_tz
        ) + timedelta(days=1)
        next_midnight_utc = next_midnight_local.astimezone(timezone.utc)
        chunk_end = min(next_midnight_utc, end_utc)
        out.append((day, cursor, chunk_end))
        cursor = chunk_end
    return out
