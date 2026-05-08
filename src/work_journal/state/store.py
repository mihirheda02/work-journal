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
    """Return %LOCALAPPDATA%/work-journal/state.json. NEVER OneDrive."""
    # NOTE: Resolve via the module attribute (not `from platformdirs import user_data_dir`)
    # so test fixtures that monkeypatch `platformdirs.user_data_dir` take effect.
    return Path(platformdirs.user_data_dir("work-journal")) / STATE_FILENAME


def load(path: Path | None = None) -> RunState:
    """Load state.json. Returns default RunState if file missing.

    Raises StateSchemaMismatch (with explicit re-bootstrap message) if the on-disk
    schema_version does not match SCHEMA_VERSION. Per D-03: no silent auto-upgrade.
    """
    target = path if path is not None else default_state_path()
    target.parent.mkdir(parents=True, exist_ok=True)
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
