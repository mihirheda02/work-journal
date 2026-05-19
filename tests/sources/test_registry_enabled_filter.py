"""Phase 07 Plan 02 Task 3: INIT-02 runtime — registry honors cfg.<source>.enabled.

ROADMAP Phase 7 SC #3: `build_sources(cfg)` returns ONLY enabled sources;
disabled sources are silently absent (never produce fetch_status='failed').

Contract proven here:
  - claude.enabled=false  -> "claude" key MISSING from build_sources(cfg) dict
  - harvest_all over the filtered dict produces NO entry for the disabled source
    (specifically: no FetchResult with fetch_status='failed' is generated)
  - `build_source("claude", cfg)` with disabled config raises ValueError
    (single-source lookup is an explicit user ask — surface loudly)
  - ADO is always enabled (no `ado.enabled` flag in v1)
"""
from __future__ import annotations

import inspect
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from work_journal.config import (
    Config,
    ConfigAdo,
    ConfigCatchup,
    ConfigClaude,
    ConfigCopilot,
    ConfigJournal,
    ConfigSchedule,
)
from work_journal.sources.base import FetchResult, FetchStats
from work_journal.sources.harvest import harvest_all
from work_journal.sources.registry import build_source, build_sources


def _make_cfg(
    *,
    claude_enabled: bool,
    copilot_enabled: bool,
    tmp_path: Path,
) -> Config:
    """Build a Config in-memory without going through TOML/loader.

    Sessions paths must exist on disk so ConfigClaude/ConfigCopilot's
    model_validator (D-05) accepts them when enabled=True.
    """
    claude_path = tmp_path / "claude_sessions"
    copilot_path = tmp_path / "copilot_sessions"
    journal_dir = tmp_path / "journal_out"
    claude_path.mkdir(parents=True, exist_ok=True)
    copilot_path.mkdir(parents=True, exist_ok=True)
    journal_dir.mkdir(parents=True, exist_ok=True)

    return Config(
        schema_version=1,
        ado=ConfigAdo(org="myorg", project="MyProject", user_email="me@example.com"),
        claude=ConfigClaude(
            enabled=claude_enabled,
            sessions_path=claude_path if claude_enabled else None,
        ),
        copilot=ConfigCopilot(
            enabled=copilot_enabled,
            sessions_path=copilot_path if copilot_enabled else None,
        ),
        journal=ConfigJournal(output_dir=str(journal_dir), timezone="UTC"),
        schedule=ConfigSchedule(daily_time="17:30"),
        catchup=ConfigCatchup(window_days=7),
        journal_output_dir_resolved=journal_dir,
        local_tz=ZoneInfo("UTC"),
    )


def _ok_fetch_result(name: str) -> FetchResult:
    return FetchResult(
        items=[],
        stats=FetchStats(
            source_name=name, raw_count=0, kept_count=0,
            dropped_breakdown={}, fetch_status="ok", error=None,
        ),
    )


def _window() -> tuple[datetime, datetime]:
    return (
        datetime(2026, 5, 8, 0, 0, tzinfo=UTC),
        datetime(2026, 5, 9, 0, 0, tzinfo=UTC),
    )


# ---------------------------------------------------------------------------
# Blocker test (VALIDATION.md): disabled source filtered silently at runtime
# ---------------------------------------------------------------------------


def test_disabled_source_skipped_silently_at_runtime(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """claude.enabled=false -> 'claude' missing from build_sources AND no
    FetchResult appears for it after harvest. This is the SC #3 blocker
    contract: disabled sources are silently absent, NEVER loudly failed.
    """
    cfg = _make_cfg(claude_enabled=False, copilot_enabled=True, tmp_path=tmp_path)

    sources = build_sources(cfg)
    assert "claude" not in sources
    assert "copilot" in sources
    assert "ado" in sources

    # Stub fetch on the remaining sources so harvest doesn't touch network/disk.
    for name, src in sources.items():
        monkeypatch.setattr(src, "fetch", lambda _w, _n=name: _ok_fetch_result(_n))

    results = harvest_all(_window(), sources)
    # The contract: disabled source produces NO FetchResult — not even one with
    # fetch_status="failed". Proves the harvest loop never even sees it.
    assert "claude" not in results
    assert "ado" in results
    assert "copilot" in results
    # And specifically, nothing in the results dict has fetch_status="failed"
    # attributable to "claude".
    for name, r in results.items():
        assert r.stats.fetch_status != "failed", (
            f"unexpected failed status for {name}: {r.stats.error}"
        )


def test_both_local_sources_disabled_leaves_only_ado(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """claude+copilot disabled -> only ado is in the dict; harvest yields one entry."""
    cfg = _make_cfg(claude_enabled=False, copilot_enabled=False, tmp_path=tmp_path)
    sources = build_sources(cfg)
    assert set(sources.keys()) == {"ado"}

    monkeypatch.setattr(sources["ado"], "fetch", lambda _w: _ok_fetch_result("ado"))
    results = harvest_all(_window(), sources)
    assert set(results.keys()) == {"ado"}
    assert results["ado"].stats.fetch_status == "ok"


def test_build_source_disabled_name_raises_valueerror(tmp_path: Path) -> None:
    """build_source("claude", cfg) with claude.enabled=False raises ValueError.

    Single-source lookup is an explicit user ask via `fetch <name>` — silent
    skip would be confusing. Surface loudly.
    """
    cfg = _make_cfg(claude_enabled=False, copilot_enabled=True, tmp_path=tmp_path)
    with pytest.raises(ValueError, match="disabled"):
        build_source("claude", cfg)
    # Copilot path: enabled, so works.
    src = build_source("copilot", cfg)
    assert src is not None


def test_enabled_sources_unaffected(tmp_path: Path) -> None:
    """Regression: both enabled -> all three keys present (preserves v1 contract)."""
    cfg = _make_cfg(claude_enabled=True, copilot_enabled=True, tmp_path=tmp_path)
    sources = build_sources(cfg)
    assert set(sources.keys()) == {"ado", "claude", "copilot"}


def test_registry_source_code_contains_enabled_filter_and_log_event() -> None:
    """Defense in depth: source inspection confirms registry filters AND logs.

    Per verify <automated> in PLAN.md: `inspect.getsource(build_sources)` must
    show both `enabled` keying and the `sources.registry.skipped_disabled_source`
    log event so future refactors don't silently drop these.
    """
    src = inspect.getsource(build_sources)
    assert "enabled" in src, "build_sources must key on enabled flag"
    assert "skipped_disabled_source" in src, (
        "build_sources must emit sources.registry.skipped_disabled_source log event"
    )
