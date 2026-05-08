"""STATE-06, STATE-07: pure time-window math, including DST."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from work_journal.util.timewindow import (
    DEFAULT_MAX_CATCHUP_DAYS,
    clamp_to_max_days,
    ensure_aware_utc,
    partition_by_local_day,
)


# ---- ensure_aware_utc ----


def test_aware_utc_passthrough():
    dt = datetime(2026, 5, 7, 17, 30, tzinfo=timezone.utc)
    assert ensure_aware_utc(dt) == dt


def test_aware_other_tz_converted_to_utc():
    la = ZoneInfo("America/Los_Angeles")
    dt_la = datetime(2026, 5, 7, 10, 30, tzinfo=la)  # 17:30 UTC (PDT)
    result = ensure_aware_utc(dt_la)
    assert result.tzinfo == timezone.utc
    assert result.hour == 17 and result.minute == 30


def test_naive_raises():
    with pytest.raises(ValueError, match="naive"):
        ensure_aware_utc(datetime(2026, 5, 7, 17, 30))


# ---- clamp_to_max_days ----


def test_clamp_within_limit_unchanged():
    end = datetime(2026, 5, 7, 0, 0, tzinfo=timezone.utc)
    start = end - timedelta(days=3)
    assert clamp_to_max_days(start, end) == (start, end)


def test_clamp_oversized_clipped_to_7_days():
    end = datetime(2026, 5, 7, 0, 0, tzinfo=timezone.utc)
    start = end - timedelta(days=20)
    clamped_start, clamped_end = clamp_to_max_days(start, end)
    assert clamped_end == end
    assert (clamped_end - clamped_start) == timedelta(days=DEFAULT_MAX_CATCHUP_DAYS)


def test_clamp_custom_max_days():
    end = datetime(2026, 5, 7, 0, 0, tzinfo=timezone.utc)
    start = end - timedelta(days=20)
    clamped_start, _ = clamp_to_max_days(start, end, max_days=3)
    assert (end - clamped_start) == timedelta(days=3)


def test_clamp_inverted_window_raises():
    end = datetime(2026, 5, 7, 0, 0, tzinfo=timezone.utc)
    start = end + timedelta(days=1)
    with pytest.raises(ValueError, match="> end_utc"):
        clamp_to_max_days(start, end)


# ---- partition_by_local_day ----


def test_partition_single_day_within_one_local_day():
    la = ZoneInfo("America/Los_Angeles")
    start = datetime(2026, 5, 7, 17, 0, tzinfo=timezone.utc)  # 10:00 LA PDT
    end = datetime(2026, 5, 7, 23, 0, tzinfo=timezone.utc)  # 16:00 LA PDT
    parts = partition_by_local_day(start, end, la)
    assert len(parts) == 1
    assert parts[0][0] == date(2026, 5, 7)
    assert parts[0][1] == start
    assert parts[0][2] == end


def test_partition_spans_local_midnight():
    """A 6:30am-LA email belongs to its local day, not the previous UTC day."""
    la = ZoneInfo("America/Los_Angeles")
    # PDT (UTC-7): 2026-05-07T22:00Z = 15:00 LA on 2026-05-07
    # PDT (UTC-7): 2026-05-08T13:30Z = 06:30 LA on 2026-05-08
    start = datetime(2026, 5, 7, 22, 0, tzinfo=timezone.utc)
    end = datetime(2026, 5, 8, 13, 30, tzinfo=timezone.utc)
    parts = partition_by_local_day(start, end, la)
    assert len(parts) == 2
    days = [p[0] for p in parts]
    assert days == [date(2026, 5, 7), date(2026, 5, 8)]
    # Day 2 must include the 6:30am local entry (06:30 LA = 13:30 UTC)
    assert parts[1][2] == end


def test_partition_dst_boundary_spring_forward():
    """2026-03-08 02:00 LA -> 03:00 LA (PST -> PDT). Window crossing this MUST partition correctly."""
    la = ZoneInfo("America/Los_Angeles")
    # 2026-03-08 06:00 UTC = pre-DST PST window start
    # 2026-03-08 19:00 UTC = post-DST PDT
    start = datetime(2026, 3, 8, 6, 0, tzinfo=timezone.utc)
    end = datetime(2026, 3, 8, 19, 0, tzinfo=timezone.utc)
    parts = partition_by_local_day(start, end, la)
    days = sorted({p[0] for p in parts})
    assert date(2026, 3, 8) in days


def test_partition_dst_boundary_fall_back():
    """2026-11-01 02:00 LA -> 01:00 LA (PDT -> PST). Window across this MUST partition correctly."""
    la = ZoneInfo("America/Los_Angeles")
    # 2026-11-01 06:00 UTC = pre-fallback PDT
    # 2026-11-01 20:00 UTC = post-fallback PST
    start = datetime(2026, 11, 1, 6, 0, tzinfo=timezone.utc)
    end = datetime(2026, 11, 1, 20, 0, tzinfo=timezone.utc)
    parts = partition_by_local_day(start, end, la)
    days = sorted({p[0] for p in parts})
    assert date(2026, 11, 1) in days


def test_partition_inverted_raises():
    la = ZoneInfo("America/Los_Angeles")
    end = datetime(2026, 5, 7, 0, 0, tzinfo=timezone.utc)
    start = end + timedelta(days=1)
    with pytest.raises(ValueError):
        partition_by_local_day(start, end, la)
