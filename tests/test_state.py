"""STATE-01,02,03,06,07,08 tests: atomic state.json, watermarks, schema versioning, UTC."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from work_journal.exceptions import StateSchemaMismatch
from work_journal.state import (
    DEFAULT_SOURCE_KEYS,
    MAX_PROCESSED_SESSION_IDS,
    SCHEMA_VERSION,
    RunState,
    SourceWatermark,
    default_state_path,
    load,
    save,
)


# ---- STATE-01: atomic write to state.json ----


def test_atomic_write_state_json(tmp_state_dir: Path):
    path = default_state_path()
    state = RunState()
    save(state, path=path)
    assert path.exists()
    # No leftover .tmp sibling
    leftovers = list(path.parent.glob("state.json.tmp.*"))
    assert leftovers == []


def test_kill_mid_write_no_partial_state(tmp_state_dir: Path, monkeypatch):
    """STATE-08: simulated kill between f.write and os.replace leaves original file intact."""
    path = default_state_path()
    # Seed initial state
    save(RunState(notes_to_self_chat_id="orig-chat-id"), path=path)
    original_bytes = path.read_bytes()

    def boom(*a, **kw):
        raise RuntimeError("simulated kill before os.replace")

    monkeypatch.setattr("work_journal.state.store.os.replace", boom)
    with pytest.raises(RuntimeError, match="simulated kill"):
        save(RunState(notes_to_self_chat_id="new-chat-id"), path=path)

    assert path.read_bytes() == original_bytes


# ---- STATE-02: per-source watermarks default-initialized ----


def test_per_source_watermarks(tmp_state_dir: Path):
    state = RunState()
    for key in DEFAULT_SOURCE_KEYS:
        assert key in state.watermarks
        assert state.watermarks[key].last_run_status == "never"
        assert state.watermarks[key].last_item_timestamp_utc is None


def test_default_watermarks_independent(tmp_state_dir: Path):
    """STATE-03: watermarks advance independently — mutating one does not touch another."""
    state = RunState()
    state.watermarks["graph_mail"].last_run_status = "ok"
    state.watermarks["graph_mail"].last_item_timestamp_utc = datetime(
        2026, 5, 7, tzinfo=timezone.utc
    )
    # ado_pr untouched
    assert state.watermarks["ado_pr"].last_run_status == "never"
    assert state.watermarks["ado_pr"].last_item_timestamp_utc is None


# ---- STATE-03: last_successful_run field present ----


def test_last_successful_run_field(tmp_state_dir: Path):
    path = default_state_path()
    ts = datetime(2026, 5, 7, 17, 30, tzinfo=timezone.utc)
    save(RunState(last_successful_run_utc=ts), path=path)
    loaded = load(path=path)
    assert loaded.last_successful_run_utc == ts


# ---- STATE-06: processed_session_ids capped ----


def test_processed_session_ids_capped(tmp_state_dir: Path):
    state = RunState()
    for i in range(MAX_PROCESSED_SESSION_IDS + 50):
        state.add_processed_session_id(f"sess-{i}")
    assert len(state.processed_session_ids) == MAX_PROCESSED_SESSION_IDS
    # Oldest dropped (LRU): sess-0 through sess-49 are gone
    assert "sess-0" not in state.processed_session_ids
    assert "sess-49" not in state.processed_session_ids
    # Newest retained
    assert state.processed_session_ids[-1] == f"sess-{MAX_PROCESSED_SESSION_IDS + 49}"


def test_processed_session_ids_capped_on_load(tmp_state_dir: Path):
    """Defensive: even if state.json is hand-edited with >500 entries, load trims."""
    path = default_state_path()
    oversized = {
        "schema_version": SCHEMA_VERSION,
        "processed_session_ids": [f"sess-{i}" for i in range(MAX_PROCESSED_SESSION_IDS + 100)],
        "watermarks": {
            k: {"last_item_timestamp_utc": None, "last_run_status": "never"}
            for k in DEFAULT_SOURCE_KEYS
        },
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(oversized), encoding="utf-8")
    loaded = load(path=path)
    assert len(loaded.processed_session_ids) == MAX_PROCESSED_SESSION_IDS


# ---- STATE-07: schema_version load + mismatch raises ----


def test_schema_version_load(tmp_state_dir: Path):
    path = default_state_path()
    save(RunState(), path=path)
    on_disk = json.loads(path.read_text(encoding="utf-8"))
    assert on_disk["schema_version"] == SCHEMA_VERSION


def test_bad_schema_version_raises(tmp_state_dir: Path):
    path = default_state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"schema_version": 999}), encoding="utf-8")
    with pytest.raises(StateSchemaMismatch, match="schema_version=999"):
        load(path=path)


def test_load_returns_default_when_missing(tmp_state_dir: Path):
    path = tmp_state_dir / "appdata" / "missing-state.json"
    loaded = load(path=path)
    assert isinstance(loaded, RunState)
    assert loaded.schema_version == SCHEMA_VERSION
    assert loaded.last_successful_run_utc is None


# ---- STATE-07: UTC datetimes round-trip cleanly; naive datetimes rejected ----


def test_utc_roundtrip(tmp_state_dir: Path):
    path = default_state_path()
    ts = datetime(2026, 5, 7, 17, 30, 45, tzinfo=timezone.utc)
    state = RunState(last_successful_run_utc=ts)
    save(state, path=path)
    loaded = load(path=path)
    assert loaded.last_successful_run_utc == ts
    assert loaded.last_successful_run_utc.tzinfo is not None


def test_naive_datetime_rejected_on_construction():
    with pytest.raises(Exception):  # pydantic ValidationError
        RunState(last_successful_run_utc=datetime(2026, 5, 7, 17, 30))  # no tzinfo


def test_state_path_under_localappdata_not_onedrive(tmp_state_dir: Path):
    """STATE explicit gotcha: state.json MUST be in %LOCALAPPDATA%, NEVER OneDrive."""
    path = default_state_path()
    # tmp_state_dir fixture redirected user_data_dir to tmp_path/appdata
    assert "appdata" in str(path).lower() or str(tmp_state_dir) in str(path)
    # NEVER under OneDrive
    assert "onedrive" not in str(path).lower()


# ---- STATE-09: legacy doubled-dir migration (Phase 5 cleanup) ----


def test_load_migrates_legacy_doubled_path(tmp_state_dir: Path):
    """Pre-Phase-5 builds wrote state.json under <data_dir>/work-journal/state.json
    (platformdirs.user_data_dir doubles `<appname>/<appname>` on Windows by default).
    `load()` should auto-move that file once to the new flat path.
    """
    new_path = default_state_path()
    legacy_path = new_path.parent / "work-journal" / new_path.name
    legacy_path.parent.mkdir(parents=True, exist_ok=True)
    state = RunState(last_successful_run_utc=datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc))
    legacy_path.write_text(state.model_dump_json(indent=2), encoding="utf-8")
    assert legacy_path.exists()
    assert not new_path.exists()

    loaded = load()  # path=None on purpose so default_state_path() is used

    assert new_path.exists()
    assert not legacy_path.exists()  # migrated, not copied
    assert loaded.last_successful_run_utc == state.last_successful_run_utc


def test_load_skips_migration_when_new_path_exists(tmp_state_dir: Path):
    """If the new path already has data, do NOT clobber it with the legacy one."""
    new_path = default_state_path()
    legacy_path = new_path.parent / "work-journal" / new_path.name
    legacy_path.parent.mkdir(parents=True, exist_ok=True)

    new_state = RunState(last_successful_run_utc=datetime(2026, 5, 1, 0, 0, 0, tzinfo=timezone.utc))
    legacy_state = RunState(last_successful_run_utc=datetime(2026, 1, 1, 0, 0, 0, tzinfo=timezone.utc))
    new_path.write_text(new_state.model_dump_json(indent=2), encoding="utf-8")
    legacy_path.write_text(legacy_state.model_dump_json(indent=2), encoding="utf-8")

    loaded = load()

    assert loaded.last_successful_run_utc == new_state.last_successful_run_utc
    assert legacy_path.exists()  # not moved when new path is the source of truth


def test_load_no_migration_when_neither_exists(tmp_state_dir: Path):
    """Default to empty RunState when nothing is on disk -- no migration crash."""
    loaded = load()
    assert loaded.schema_version == SCHEMA_VERSION
    assert loaded.last_successful_run_utc is None
