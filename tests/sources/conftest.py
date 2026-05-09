"""Shared pytest fixtures for tests/sources/."""
from __future__ import annotations

import datetime as dt
import json
from datetime import timezone
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def respx_mock():
    import respx
    with respx.mock(assert_all_called=False) as m:
        yield m


@pytest.fixture
def frozen_window():
    start = dt.datetime(2026, 5, 8, 0, 0, tzinfo=timezone.utc)
    end = dt.datetime(2026, 5, 9, 0, 0, tzinfo=timezone.utc)
    return (start, end)


@pytest.fixture
def tmp_jsonl_factory(tmp_path):
    """Write JSONL/text files to tmp_path with controllable BOM/partial-line behavior."""

    def _make(name: str, *, content: bytes) -> Path:
        p = tmp_path / name
        p.write_bytes(content)
        return p

    return _make


@pytest.fixture
def load_fixture():
    def _load(name: str):
        p = FIXTURES / name
        if name.endswith(".json"):
            return json.loads(p.read_text(encoding="utf-8"))
        if name.endswith(".jsonl"):
            return p.read_bytes()
        return p.read_text(encoding="utf-8")

    return _load


@pytest.fixture(autouse=True)
def _fast_retries(monkeypatch):
    """Neutralize sleeps and randomized backoff so retry tests run instantly.

    Tenacity captures the wait callable at decoration time, so patching the
    module-level `_wait_strategy` name has no effect on the already-decorated
    `get_with_retry`. Instead we:
      1. Force `random.uniform` (used inside `_wait_strategy`) to 0.
      2. Force `time.sleep` (tenacity's default sleep) to a no-op.
    """
    import time

    monkeypatch.setattr("work_journal.sources._http.random.uniform", lambda a, b: 0.0)
    monkeypatch.setattr(time, "sleep", lambda *_a, **_kw: None)
