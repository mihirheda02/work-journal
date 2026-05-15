"""Atomic load/save for state.json under %LOCALAPPDATA% (NEVER OneDrive — sync conflicts)."""
from __future__ import annotations

import json
import os
from pathlib import Path

import platformdirs

from work_journal.exceptions import StateSchemaMismatch
from work_journal.state.models import SCHEMA_VERSION, RunState

STATE_FILENAME = "state.json"


def default_state_path() -> Path:
    """Return %LOCALAPPDATA%/work-journal/state.json. NEVER OneDrive.

    `appauthor=False` suppresses platformdirs' Windows default of doubling the
    directory (`<appname>/<appname>`). Pre-Phase-5 builds omitted this and
    landed at `<localappdata>\\work-journal\\work-journal\\state.json`; the
    migration helper below moves any such legacy file once on first load.
    """
    # NOTE: Resolve via the module attribute (not `from platformdirs import user_data_dir`)
    # so test fixtures that monkeypatch `platformdirs.user_data_dir` take effect.
    return Path(platformdirs.user_data_dir("work-journal", appauthor=False)) / STATE_FILENAME


def _migrate_legacy_doubled_path(new_path: Path) -> None:
    """One-shot migration from `%LOCALAPPDATA%/work-journal/work-journal/state.json`
    (pre-Phase-5 doubled path) to the de-doubled path returned by `default_state_path`.

    Idempotent and conservative: only moves when the new path does NOT already
    exist AND a file at the legacy doubled path DOES exist. Anything else
    (e.g. user manually merged) is left alone.
    """
    if new_path.exists():
        return
    legacy = new_path.parent / "work-journal" / new_path.name
    if not legacy.exists():
        return
    new_path.parent.mkdir(parents=True, exist_ok=True)
    os.replace(str(legacy), str(new_path))
    # Best-effort: remove the now-empty legacy directory so future readers
    # don't get confused. Silently leave it if anything (e.g. stale logs)
    # remains inside.
    try:
        legacy.parent.rmdir()
    except OSError:
        pass


def load(path: Path | None = None) -> RunState:
    """Load state.json. Returns default RunState if file missing.

    Raises StateSchemaMismatch (with explicit re-bootstrap message) if the on-disk
    schema_version does not match SCHEMA_VERSION. Per D-03: no silent auto-upgrade.
    """
    target = path if path is not None else default_state_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    # One-shot migration of pre-Phase-5 doubled-dir state.json. Only fires when
    # `path` is None (i.e. real default location) so test fixtures with explicit
    # paths are unaffected.
    if path is None:
        _migrate_legacy_doubled_path(target)
    if not target.exists():
        return RunState()
    raw = json.loads(target.read_text(encoding="utf-8"))
    on_disk_version = raw.get("schema_version")
    if on_disk_version != SCHEMA_VERSION:
        raise StateSchemaMismatch(
            f"state.json schema_version={on_disk_version} != expected {SCHEMA_VERSION}; "
            f"delete {target} and re-run `work-journal bootstrap` if upgrading"
        )
    return RunState.model_validate(raw)


def save(state: RunState, path: Path | None = None) -> None:
    """Atomically persist state. Same temp+os.replace pattern as journal writer (STATE-08)."""
    target = path if path is not None else default_state_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f"{STATE_FILENAME}.tmp.{os.getpid()}")
    payload = state.model_dump_json(indent=2)
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(payload)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, target)
