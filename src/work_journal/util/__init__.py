"""Pure utility modules — no I/O, no globals. All functions easily unit-tested."""

from work_journal.util.timewindow import (
    DEFAULT_MAX_CATCHUP_DAYS,
    clamp_to_max_days,
    ensure_aware_utc,
    partition_by_local_day,
)

__all__ = [
    "DEFAULT_MAX_CATCHUP_DAYS",
    "clamp_to_max_days",
    "ensure_aware_utc",
    "partition_by_local_day",
]
