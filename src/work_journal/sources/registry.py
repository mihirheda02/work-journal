"""Composition root for the v1 source set.

Per .planning/phases/02-sources/02-CONTEXT.md Pivot 2026-05-08:
  v1 sources = ado, claude, copilot. M365 sources (outlook, calendar, teams)
  are deferred to v2; do NOT register them here.

Per Phase 07 Plan 02 (INIT-02 runtime / ROADMAP Phase 7 SC #3):
  `build_sources` honors `cfg.<source>.enabled` and OMITS disabled sources
  from the returned dict so the harvest loop never invokes them. A
  disabled source produces NO FetchResult (not even a fetch_status='failed'
  entry). ADO is always enabled (no `ado.enabled` flag in v1).

Construct each Source from environment/config. The orchestrator (Phase 4)
iterates SOURCES.values() in order; the fetch CLI looks up by name.
"""
from __future__ import annotations

from work_journal.config import Config
from work_journal.obs import get_logger
from work_journal.sources.ado import AdoSource
from work_journal.sources.base import Source
from work_journal.sources.claude import ClaudeSource
from work_journal.sources.copilot import CopilotSource

log = get_logger(__name__)

# The v1 source names. Used by CLI argument validation.
V1_SOURCE_NAMES = ("ado", "claude", "copilot")


def build_sources(cfg: Config) -> dict[str, Source]:
    """Construct enabled v1 sources from config.

    Used by both the fetch CLI subcommand (per-source lookup) and the
    Phase 4 orchestrator (iterate all). Local-only sources (claude,
    copilot) need no config; ado needs the org slug.

    Per Phase 07 Plan 02 (INIT-02 runtime / SC #3): when
    `cfg.<source>.enabled is False`, that source is OMITTED from the
    returned dict. The harvest loop iterates the dict so a disabled
    source is never invoked and never produces a fetch_status='failed'
    entry. ADO has no `enabled` flag in v1 (always on).
    """
    all_sources: dict[str, Source] = {
        "ado": AdoSource(org=cfg.ado.org),
        "claude": ClaudeSource(),
        "copilot": CopilotSource(),
    }
    enabled_flags: dict[str, bool] = {
        "ado": True,  # ADO is always enabled in v1 (no flag in config)
        "claude": cfg.claude.enabled,
        "copilot": cfg.copilot.enabled,
    }
    result: dict[str, Source] = {}
    for name, src in all_sources.items():
        if enabled_flags[name]:
            result[name] = src
        else:
            log.info(
                "sources.registry.skipped_disabled_source",
                source=name,
                reason="enabled=false in config",
            )
    return result


def build_source(name: str, cfg: Config) -> Source:
    """Construct a single Source by name.

    Raises ValueError on unknown name — defense in depth behind the argparse
    `choices=` constraint in cli/__init__.py. M365 source names (outlook,
    calendar, teams) are explicitly rejected here per the v2 deferral.

    Per Phase 07 Plan 02: when `name` refers to a v1 source whose
    `enabled=false` in config, raises ValueError with a hint. Single-source
    lookup is an explicit user ask via the `fetch` CLI subcommand — silent
    skip would be confusing, so we surface it loudly.
    """
    if name not in V1_SOURCE_NAMES:
        raise ValueError(
            f"unknown source {name!r}; v1 supports {V1_SOURCE_NAMES}. "
            f"M365 sources (outlook/calendar/teams) are deferred to v2 per "
            f"phases/02-sources/02-CONTEXT.md Pivot 2026-05-08."
        )
    # Enabled-flag check for claude/copilot (ado is always enabled).
    if name == "claude" and not cfg.claude.enabled:
        raise ValueError(
            f"source {name!r} is disabled in config; "
            f"set [{name}].enabled = true to use it"
        )
    if name == "copilot" and not cfg.copilot.enabled:
        raise ValueError(
            f"source {name!r} is disabled in config; "
            f"set [{name}].enabled = true to use it"
        )
    # Build the full (unfiltered) dict so we can return a disabled instance
    # when caller passes a disabled name — but we already raised above. For
    # the enabled path, build it fresh (don't reuse build_sources since that
    # filters).
    all_sources: dict[str, Source] = {
        "ado": AdoSource(org=cfg.ado.org),
        "claude": ClaudeSource(),
        "copilot": CopilotSource(),
    }
    return all_sources[name]
