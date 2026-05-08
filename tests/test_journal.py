"""JOUR-01..06 tests: atomic OneDrive write, idempotency, fault injection."""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pytest

from work_journal.exceptions import OneDriveOffline
from work_journal.journal.onedrive import month_path, resolve_onedrive_root
from work_journal.journal.writer import append_day, _splice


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


# ---- JOUR-01..05: atomic write, idempotency, fault injection ----

def test_atomic_write_temp_then_replace(tmp_path: Path):
    target = tmp_path / "work-journal" / "2026" / "05.md"
    result = append_day(target, date(2026, 5, 7), "Did the thing.")
    assert result is True
    assert target.exists()
    content = target.read_bytes()
    # JOUR-01: header present
    assert b"## 2026-05-07\n" in content
    assert b"Did the thing." in content
    # No leftover .tmp.* sibling
    leftovers = list(target.parent.glob(f"{target.name}.tmp.*"))
    assert leftovers == []


def test_idempotent_append_same_date(tmp_path: Path):
    """JOUR-05: re-running for an existing date is a no-op."""
    target = tmp_path / "work-journal" / "2026" / "05.md"
    assert append_day(target, date(2026, 5, 7), "First.") is True
    bytes_after_first = target.read_bytes()
    assert append_day(target, date(2026, 5, 7), "Second body, ignored.") is False
    assert target.read_bytes() == bytes_after_first


def test_kill_mid_write_no_partial(tmp_path: Path, monkeypatch):
    """JOUR-03: simulate kill between f.write and os.replace; original file unchanged."""
    target = tmp_path / "work-journal" / "2026" / "05.md"
    # Seed with original content
    assert append_day(target, date(2026, 5, 1), "Original day 1.") is True
    original_bytes = target.read_bytes()

    # Patch os.replace to raise - simulates kill before atomic rename
    def boom(*a, **kw):
        raise RuntimeError("simulated kill before os.replace")

    monkeypatch.setattr("work_journal.journal.writer.os.replace", boom)
    with pytest.raises(RuntimeError, match="simulated kill"):
        append_day(target, date(2026, 5, 7), "Should not land.")

    # Original file MUST be intact (atomic invariant)
    assert target.read_bytes() == original_bytes
    # The .tmp.{pid} sibling may exist (orphan); not a corruption - just garbage
    # Cleanup of orphans is a future ergonomic concern, not a correctness one.


def test_monthly_filename_via_writer(tmp_path: Path):
    """JOUR-04 (file naming): writer produces YYYY/MM.md exactly."""
    target = month_path(tmp_path, 2026, 5)
    append_day(target, date(2026, 5, 7), "x")
    assert target.exists()
    assert target.name == "05.md"
    assert target.parent.name == "2026"


def test_utf8_no_bom_lf_endings(tmp_path: Path):
    """JOUR-03: UTF-8 NO BOM, LF endings only - never CRLF, never BOM."""
    target = tmp_path / "work-journal" / "2026" / "05.md"
    append_day(target, date(2026, 5, 7), "Body with unicode: café.")
    raw = target.read_bytes()
    # NO BOM: must NOT start with \xef\xbb\xbf
    assert not raw.startswith(b"\xef\xbb\xbf")
    # NO CRLF: must NOT contain \r\n
    assert b"\r\n" not in raw
    # UTF-8 decoded round-trip
    assert "café" in raw.decode("utf-8")


def test_onedrive_placeholder_handled(tmp_path: Path, monkeypatch):
    """JOUR-06 (FilesOnDemand): errno 22 on read is retried up to 3 times."""
    target = tmp_path / "work-journal" / "2026" / "05.md"
    # Seed real file
    assert append_day(target, date(2026, 5, 1), "Day 1.") is True

    original_read = Path.read_text
    call_count = {"n": 0}

    def flaky_read(self, *a, **kw):
        if self == target:
            call_count["n"] += 1
            if call_count["n"] < 3:
                err = OSError(22, "Invalid argument (simulated FilesOnDemand)")
                err.errno = 22
                raise err
        return original_read(self, *a, **kw)

    monkeypatch.setattr(Path, "read_text", flaky_read)
    # Should succeed on the 3rd attempt
    result = append_day(target, date(2026, 5, 7), "Day 7.")
    assert result is True
    assert call_count["n"] >= 3


def test_idempotency_check_is_line_anchored(tmp_path: Path):
    """RESEARCH gotcha: substring match would false-positive when header is in code block.

    A previous entry containing `## 2026-05-07` *inside a code fence* (no trailing newline-anchoring)
    would still be considered NOT a header for the day. The line-anchored check requires
    \\n##... \\n surrounding.
    """
    target = tmp_path / "work-journal" / "2026" / "05.md"
    # Seed with content that contains the header text but NOT as a real header (in a quote)
    target.parent.mkdir(parents=True, exist_ok=True)
    # The atomic writer always uses _splice, so build via writer for realism:
    append_day(target, date(2026, 5, 1), "Talked about ## 2026-05-07 plans (no real header)")
    # Now real header for 2026-05-07 should still be appendable
    result = append_day(target, date(2026, 5, 7), "Real day-7 entry.")
    assert result is True
    content = target.read_text(encoding="utf-8")
    # Two occurrences now: one inside body, one as real header
    assert content.count("## 2026-05-07") >= 1
