"""Composition root for the v1 source set.

Per .planning/phases/02-sources/02-CONTEXT.md Pivot 2026-05-08:
  v1 sources = ado, claude, copilot. M365 sources (outlook, calendar, teams)
  are deferred to v2; do NOT register them here.

Construct each Source from environment/config. The orchestrator (Phase 4)
iterates SOURCES.values() in order; the fetch CLI looks up by name.
"""
from __future__ import annotations

from work_journal.config import Config
from work_journal.sources.ado import AdoSource
from work_journal.sources.base import Source
from work_journal.sources.claude import ClaudeSource
from work_journal.sources.copilot import CopilotSource

# The v1 source names. Used by CLI argument validation.
V1_SOURCE_NAMES = ("ado", "claude", "copilot")


def build_sources(cfg: Config) -> dict[str, Source]:
    """Construct one of each v1 source from config.

    Used by both the fetch CLI subcommand (per-source lookup) and the
    Phase 4 orchestrator (iterate all). Local-only sources (claude,
    copilot) need no config; ado needs the org slug.
    """
    return {
        "ado": AdoSource(org=cfg.ado_org),
        "claude": ClaudeSource(),
        "copilot": CopilotSource(),
    }


def build_source(name: str, cfg: Config) -> Source:
    """Construct a single Source by name.

    Raises ValueError on unknown name — defense in depth behind the argparse
    `choices=` constraint in cli/__init__.py. M365 source names (outlook,
    calendar, teams) are explicitly rejected here per the v2 deferral.
    """
    if name not in V1_SOURCE_NAMES:
        raise ValueError(
            f"unknown source {name!r}; v1 supports {V1_SOURCE_NAMES}. "
            f"M365 sources (outlook/calendar/teams) are deferred to v2 per "
            f"phases/02-sources/02-CONTEXT.md Pivot 2026-05-08."
        )
    return build_sources(cfg)[name]
