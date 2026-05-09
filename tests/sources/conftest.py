"""Shared fixtures for tests/sources/ test modules."""
from __future__ import annotations

import datetime as dt
import json
from datetime import timezone
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def respx_mock():
    """respx HTTP mock context manager. assert_all_called=False so unused routes don't fail."""
    import respx

    with respx.mock(assert_all_called=False) as m:
        yield m


@pytest.fixture
def frozen_window():
    """A canonical (start, end) UTC tuple covering 2026-05-08."""
    start = dt.datetime(2026, 5, 8, 0, 0, tzinfo=timezone.utc)
    end = dt.datetime(2026, 5, 9, 0, 0, tzinfo=timezone.utc)
    return (start, end)


@pytest.fixture
def tmp_jsonl_factory(tmp_path):
    """Write byte-exact JSONL/text files into tmp_path.

    Useful for BOM, partial-last-line, and oversized-line tests where the
    implementation's tolerance to malformed bytes matters.
    """

    def _make(name: str, *, content: bytes) -> Path:
        p = tmp_path / name
        p.write_bytes(content)
        return p

    return _make


@pytest.fixture
def load_fixture():
    """Load a fixture from tests/sources/fixtures/ by filename.

    .json -> parsed dict/list
    .jsonl -> raw bytes (caller decides BOM/line handling)
    .yaml/.yml/other -> text str
    """

    def _load(name: str):
        p = FIXTURES / name
        if name.endswith(".json"):
            return json.loads(p.read_text(encoding="utf-8"))
        if name.endswith(".jsonl"):
            return p.read_bytes()
        return p.read_text(encoding="utf-8")

    return _load
