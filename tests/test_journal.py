"""JOUR-01..06 tests: atomic OneDrive write, idempotency, fault injection."""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pytest

from work_journal.exceptions import OneDriveOffline
from work_journal.journal.onedrive import month_path, resolve_onedrive_root


# ---- JOUR-06: OneDrive root discovery ----

def test_onedrive_root_resolves_from_env(fake_onedrive: Path):
    root = resolve_onedrive_root()
    assert root == fake_onedrive


def test_onedrive_root_raises_when_env_missing(monkeypatch):
    monkeypatch.delenv("OneDriveCommercial", raising=False)
    with pytest.raises(OneDriveOffline, match="OneDriveCommercial"):
        resolve_onedrive_root()


def test_onedrive_root_raises_when_path_missing(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("OneDriveCommercial", str(tmp_path / "does-not-exist"))
    with pytest.raises(OneDriveOffline, match="does not exist"):
        resolve_onedrive_root()


# ---- JOUR-01: monthly file path format ----

def test_monthly_filename_format(tmp_path: Path):
    p = month_path(tmp_path, 2026, 5)
    assert p == tmp_path / "work-journal" / "2026" / "05.md"


def test_monthly_filename_zero_pads_month(tmp_path: Path):
    assert month_path(tmp_path, 2026, 1).name == "01.md"
    assert month_path(tmp_path, 2026, 12).name == "12.md"


def test_month_path_rejects_invalid_month(tmp_path: Path):
    with pytest.raises(ValueError):
        month_path(tmp_path, 2026, 0)
    with pytest.raises(ValueError):
        month_path(tmp_path, 2026, 13)
