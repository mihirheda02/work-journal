"""FilterReport — output contract for Layer-1 filter (Plan 03-01).

Carries per-source filtered FetchResult objects plus the Layer-1 drop
breakdown so downstream renderer (Plan 02) and CLI (Plan 03) can build the
SUMM-04 status header (CONTEXT D-09) and short-circuit on empty days
(CONTEXT D-15 / FILT-05).
"""
from __future__ import annotations

from dataclasses import dataclass

from work_journal.sources.base import FetchResult


@dataclass(frozen=True)
class FilterReport:
    per_source: dict[str, FetchResult]   # source_name -> filtered FetchResult
    dropped_layer1: dict[str, dict[str, int]]  # source_name -> {reason: count} added by Layer-1

    @property
    def kept_total(self) -> int:
        return sum(r.stats.kept_count for r in self.per_source.values())

    @property
    def is_empty_day(self) -> bool:
        return self.kept_total == 0

    def status_line(self) -> str:
        """One-line italic markdown header per CONTEXT D-09.

        Example: `_ADO: 4→3 substantive | Sessions: 5→2 substantive_`

        Sessions combines claude+copilot raw/kept counts; ADO stands alone.
        """
        ado = self.per_source.get("ado")
        claude = self.per_source.get("claude")
        copilot = self.per_source.get("copilot")
        ado_raw = ado.stats.raw_count if ado else 0
        ado_kept = ado.stats.kept_count if ado else 0
        sess_raw = (
            (claude.stats.raw_count if claude else 0)
            + (copilot.stats.raw_count if copilot else 0)
        )
        sess_kept = (
            (claude.stats.kept_count if claude else 0)
            + (copilot.stats.kept_count if copilot else 0)
        )
        return (
            f"_ADO: {ado_raw}→{ado_kept} substantive | "
            f"Sessions: {sess_raw}→{sess_kept} substantive_"
        )
