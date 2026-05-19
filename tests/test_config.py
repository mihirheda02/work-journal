"""Config loader tests (Phase 6 Plan 02) — RED placeholder before Task 3 rewrites in full.

Anchors the new contract: `default_config_path` + `load` from `work_journal.config`,
`ConfigMissing` raised when the file is absent.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from work_journal.config import default_config_path, load
from work_journal.exceptions import ConfigMissing


def test_default_config_path_filename(tmp_state_dir: Path):
    p = default_config_path()
    assert p.name == "config.toml"


def test_load_raises_ConfigMissing_when_no_file(tmp_state_dir: Path):
    path = default_config_path()
    with pytest.raises(ConfigMissing):
        load(path=path)
