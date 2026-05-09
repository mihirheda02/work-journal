"""Claude Code session-state source tests (work_journal.sources.claude).

Coverage map -> requirements:
  SESS-01 Discovery via glob               : test_glob_window_filter_by_mtime,
                                             test_project_path_sourced_from_cwd_field
  SESS-03 Tolerate file-format wonkiness   : test_partial_last_line_skipped,
                                             test_bom_tolerated,
                                             test_oversized_line_skipped_with_log,
                                             test_oversized_file_skipped
  SESS-04 Payload minimality               : test_payload_minimality_no_assistant_outputs
  SESS-05 Schema drift                     : test_schema_drift_unknown_fields_dont_raise
  D-13 / D-14 derived rules                : test_zero_user_prompts_drops_session,
                                             test_intent_synthesized_from_longest_user_prompt,
                                             test_files_modified_dedup_capped_at_50,
                                             test_sidechain_excluded_from_prompt_count
"""
from __future__ import annotations

import datetime as dt
import json
import os
from datetime import timezone
from pathlib import Path

import pytest

pytest.importorskip("work_journal.sources.claude")

from work_journal.sources.base import ActivityItem  # noqa: E402
from work_journal.sources.claude import ClaudeSource  # noqa: E402

# Helpers ---------------------------------------------------------------------


def _set_mtime(path: Path, when: dt.datetime) -> None:
    """Set both atime and mtime on path to the given UTC datetime."""
    epoch = when.timestamp()
    os.utime(path, (epoch, epoch))


def _write_session(
    root: Path,
    *,
    project_dir: str = "C--Users-test-repos-proj",
    filename: str = "sess-001.jsonl",
    lines: list[dict] | None = None,
    raw_bytes: bytes | None = None,
    mtime: dt.datetime | None = None,
) -> Path:
    """Create a session file under root/<project_dir>/<filename>.

    Either supply structured `lines` (dicts JSON-serialized one per line) OR
    `raw_bytes` for byte-exact content (BOM, partial last line, etc.).
    """
    pdir = root / project_dir
    pdir.mkdir(parents=True, exist_ok=True)
    p = pdir / filename
    if raw_bytes is not None:
        p.write_bytes(raw_bytes)
    else:
        assert lines is not None
        with p.open("w", encoding="utf-8") as f:
            for entry in lines:
                f.write(json.dumps(entry) + "\n")
    if mtime is not None:
        _set_mtime(p, mtime)
    return p


def _user_line(content: str, ts: str = "2026-05-08T10:00:00.000Z", cwd: str = "C:\\Users\\test\\repos\\proj") -> dict:
    return {
        "type": "user",
        "timestamp": ts,
        "cwd": cwd,
        "isSidechain": False,
        "message": {"role": "user", "content": content},
    }


def _assistant_edit(file_path: str, ts: str = "2026-05-08T10:00:30.000Z", cwd: str = "C:\\Users\\test\\repos\\proj", sidechain: bool = False) -> dict:
    return {
        "type": "assistant",
        "timestamp": ts,
        "cwd": cwd,
        "isSidechain": sidechain,
        "message": {
            "role": "assistant",
            "content": [
                {"type": "tool_use", "id": "tu", "name": "Edit", "input": {"file_path": file_path, "old_string": "a", "new_string": "b"}}
            ],
        },
    }


def _assistant_bash(command: str, ts: str = "2026-05-08T10:01:00.000Z", cwd: str = "C:\\Users\\test\\repos\\proj", sidechain: bool = False) -> dict:
    return {
        "type": "assistant",
        "timestamp": ts,
        "cwd": cwd,
        "isSidechain": sidechain,
        "message": {
            "role": "assistant",
            "content": [
                {"type": "tool_use", "id": "tu", "name": "Bash", "input": {"command": command}}
            ],
        },
    }


# Tests -----------------------------------------------------------------------


def test_glob_window_filter_by_mtime(tmp_path, frozen_window):
    """SESS-01: ~/.claude/projects/<encoded-cwd>/*.jsonl discovered via glob;
    files whose mtime is outside the window are skipped."""
    in_window = dt.datetime(2026, 5, 8, 12, 0, tzinfo=timezone.utc)
    before_window = dt.datetime(2026, 5, 1, 12, 0, tzinfo=timezone.utc)
    _write_session(tmp_path, filename="in-window.jsonl",
                   lines=[_user_line("hello")], mtime=in_window)
    _write_session(tmp_path, project_dir="other-proj", filename="out-window.jsonl",
                   lines=[_user_line("hello")], mtime=before_window)

    src = ClaudeSource(root=tmp_path)
    result = src.fetch(frozen_window)

    assert len(result.items) == 1, result
    assert result.stats.dropped_breakdown.get("outside_window", 0) == 1
    assert result.stats.fetch_status == "ok"


def test_partial_last_line_skipped(load_fixture, tmp_jsonl_factory, frozen_window, tmp_path):
    """SESS-03: partial last line skipped with logged warning, parse continues."""
    raw = load_fixture("claude_session_partial_last_line.jsonl")
    pdir = tmp_path / "proj"
    pdir.mkdir()
    p = pdir / "sess.jsonl"
    p.write_bytes(raw)
    _set_mtime(p, dt.datetime(2026, 5, 8, 12, 0, tzinfo=timezone.utc))

    src = ClaudeSource(root=tmp_path)
    result = src.fetch(frozen_window)

    # Parse must NOT raise; the well-formed user prompt before the truncated tail counts.
    assert result.stats.fetch_status == "ok"
    assert len(result.items) == 1, result
    assert result.items[0].payload["prompt_count"] >= 1


def test_bom_tolerated(load_fixture, tmp_jsonl_factory, frozen_window, tmp_path):
    """SESS-03: file with UTF-8 BOM read via encoding='utf-8-sig' (BOM swallowed)."""
    raw = load_fixture("claude_session_with_bom.jsonl")
    # Force-prepend a BOM regardless of whether the on-disk fixture happens to have one,
    # so the test is deterministic across checkouts.
    bom = b"\xef\xbb\xbf"
    if not raw.startswith(bom):
        raw = bom + raw
    pdir = tmp_path / "proj"
    pdir.mkdir()
    p = pdir / "sess.jsonl"
    p.write_bytes(raw)
    _set_mtime(p, dt.datetime(2026, 5, 8, 12, 0, tzinfo=timezone.utc))

    src = ClaudeSource(root=tmp_path)
    result = src.fetch(frozen_window)

    assert result.stats.fetch_status == "ok"
    assert len(result.items) == 1, result
    assert result.items[0].payload["prompt_count"] >= 1


def test_payload_minimality_no_assistant_outputs(tmp_path, frozen_window):
    """SESS-04: payload contains only tool, project_path, session_start_ts,
    session_end_ts, intent, files_modified, commands_run, prompt_count.
    No raw assistant text. No tool_results."""
    assistant_text = {
        "type": "assistant",
        "timestamp": "2026-05-08T10:00:45.000Z",
        "cwd": "C:\\Users\\test\\repos\\proj",
        "isSidechain": False,
        "message": {"role": "assistant", "content": [
            {"type": "text", "text": "SECRET ASSISTANT NARRATIVE"}
        ]},
    }
    tool_result = {
        "type": "user",
        "timestamp": "2026-05-08T10:00:50.000Z",
        "cwd": "C:\\Users\\test\\repos\\proj",
        "isSidechain": False,
        "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "tu", "content": "RESULT_LEAK"}
        ]},
    }
    _write_session(
        tmp_path,
        lines=[_user_line("do thing"), assistant_text, _assistant_edit("a.py"), tool_result],
        mtime=dt.datetime(2026, 5, 8, 12, 0, tzinfo=timezone.utc),
    )

    src = ClaudeSource(root=tmp_path)
    result = src.fetch(frozen_window)

    assert len(result.items) == 1
    payload = result.items[0].payload
    expected_keys = {
        "tool", "project_path", "session_start_ts", "session_end_ts",
        "intent", "files_modified", "commands_run", "prompt_count",
    }
    assert set(payload.keys()) == expected_keys, payload.keys()
    blob = json.dumps(payload, default=str)
    assert "SECRET ASSISTANT NARRATIVE" not in blob
    assert "RESULT_LEAK" not in blob


def test_schema_drift_unknown_fields_dont_raise(tmp_path, frozen_window):
    """SESS-05: unknown JSONL keys ignored, parse continues."""
    drifted = {
        "type": "user",
        "timestamp": "2026-05-08T10:00:00.000Z",
        "cwd": "C:\\Users\\test\\repos\\proj",
        "isSidechain": False,
        "newFutureField": {"nested": [1, 2, 3]},
        "anotherField": "hello",
        "message": {"role": "user", "content": "do thing", "extraSubField": True},
    }
    _write_session(tmp_path, lines=[drifted],
                   mtime=dt.datetime(2026, 5, 8, 12, 0, tzinfo=timezone.utc))

    src = ClaudeSource(root=tmp_path)
    result = src.fetch(frozen_window)

    assert result.stats.fetch_status == "ok"
    assert len(result.items) == 1
    assert result.items[0].payload["prompt_count"] == 1


def test_project_path_sourced_from_cwd_field(tmp_path, frozen_window):
    """RESEARCH.md note: directory-name encoding is lossy on Windows;
    project_path MUST come from the JSONL `cwd` field, never from the dirname."""
    real_cwd = "C:\\Users\\test\\repos\\my:project"  # contains ':' — lossy in dir name
    _write_session(
        tmp_path,
        project_dir="C--Users-test-repos-my-project",  # dirname collapses ':' -> '-'
        lines=[_user_line("hi", cwd=real_cwd)],
        mtime=dt.datetime(2026, 5, 8, 12, 0, tzinfo=timezone.utc),
    )

    src = ClaudeSource(root=tmp_path)
    result = src.fetch(frozen_window)

    assert len(result.items) == 1
    assert result.items[0].payload["project_path"] == real_cwd


def test_oversized_line_skipped_with_log(tmp_path, frozen_window):
    """SESS-03: a single line > 1MB is skipped with a logged warning, not parsed."""
    huge_content = "x" * (1024 * 1024 + 100)  # >1MB
    huge_line = json.dumps(_user_line(huge_content)) + "\n"
    good_line = json.dumps(_user_line("real prompt")) + "\n"
    pdir = tmp_path / "proj"
    pdir.mkdir()
    p = pdir / "sess.jsonl"
    p.write_bytes((huge_line + good_line).encode("utf-8"))
    _set_mtime(p, dt.datetime(2026, 5, 8, 12, 0, tzinfo=timezone.utc))

    src = ClaudeSource(root=tmp_path)
    result = src.fetch(frozen_window)

    assert result.stats.fetch_status == "ok"
    assert len(result.items) == 1
    # Only the small good line counted as a user prompt; oversized one was skipped.
    assert result.items[0].payload["prompt_count"] == 1


def test_oversized_file_skipped(tmp_path, frozen_window, monkeypatch):
    """D-13: file > 200MB skipped with logged warning, never opened for parsing."""
    # Stub MAX_FILE_BYTES low so we don't actually create a 200MB file.
    import work_journal.sources.claude as claude_mod
    monkeypatch.setattr(claude_mod, "MAX_FILE_BYTES", 1024)  # 1KB cap for the test

    big_lines = [_user_line("x" * 200) for _ in range(20)]  # easily >1KB total
    p = _write_session(tmp_path, lines=big_lines,
                       mtime=dt.datetime(2026, 5, 8, 12, 0, tzinfo=timezone.utc))
    assert p.stat().st_size > 1024

    src = ClaudeSource(root=tmp_path)
    result = src.fetch(frozen_window)

    assert len(result.items) == 0
    assert result.stats.dropped_breakdown.get("file_too_large", 0) == 1


def test_zero_user_prompts_drops_session(tmp_path, frozen_window):
    """D-13: file with zero user-prompt entries -> dropped with reason 'abandoned_session'."""
    # Only an assistant entry, no user prompts.
    _write_session(
        tmp_path,
        lines=[_assistant_edit("foo.py")],
        mtime=dt.datetime(2026, 5, 8, 12, 0, tzinfo=timezone.utc),
    )

    src = ClaudeSource(root=tmp_path)
    result = src.fetch(frozen_window)

    assert len(result.items) == 0
    assert result.stats.dropped_breakdown.get("abandoned_session", 0) == 1


def test_intent_synthesized_from_longest_user_prompt(tmp_path, frozen_window):
    """D-14: intent = longest message.content where type=user, trimmed to 500 chars."""
    short = "short prompt"
    medium = "a slightly longer prompt that is more interesting"
    longest_raw = "Z" * 800  # > 500-char cap
    _write_session(
        tmp_path,
        lines=[
            _user_line(short, ts="2026-05-08T10:00:00.000Z"),
            _user_line(longest_raw, ts="2026-05-08T10:01:00.000Z"),
            _user_line(medium, ts="2026-05-08T10:02:00.000Z"),
        ],
        mtime=dt.datetime(2026, 5, 8, 12, 0, tzinfo=timezone.utc),
    )

    src = ClaudeSource(root=tmp_path)
    result = src.fetch(frozen_window)

    assert len(result.items) == 1
    intent = result.items[0].payload["intent"]
    assert len(intent) == 500
    assert intent == "Z" * 500
    assert result.items[0].payload["prompt_count"] == 3


def test_files_modified_dedup_capped_at_50(tmp_path, frozen_window):
    """D-14: files_modified is dedup'd and capped at 50 entries."""
    lines: list[dict] = [_user_line("do thing")]
    # 60 distinct files + 10 duplicates of the first.
    for i in range(60):
        lines.append(_assistant_edit(f"C:\\proj\\file_{i}.py", ts="2026-05-08T10:00:30.000Z"))
    for _ in range(10):
        lines.append(_assistant_edit("C:\\proj\\file_0.py", ts="2026-05-08T10:00:30.000Z"))
    _write_session(tmp_path, lines=lines,
                   mtime=dt.datetime(2026, 5, 8, 12, 0, tzinfo=timezone.utc))

    src = ClaudeSource(root=tmp_path)
    result = src.fetch(frozen_window)

    assert len(result.items) == 1
    fm = result.items[0].payload["files_modified"]
    assert len(fm) == 50
    assert len(set(fm)) == 50  # all unique


def test_sidechain_excluded_from_prompt_count(tmp_path, frozen_window):
    """RESEARCH.md sidechain caveat: isSidechain=True entries do not count as prompts."""
    main_user = _user_line("real user prompt")
    sidechain_user = {
        "type": "user",
        "timestamp": "2026-05-08T10:00:30.000Z",
        "cwd": "C:\\Users\\test\\repos\\proj",
        "isSidechain": True,
        "message": {"role": "user", "content": "sidechain inner prompt"},
    }
    sidechain_assistant_bash = _assistant_bash("ls -la", sidechain=True)
    _write_session(
        tmp_path,
        lines=[main_user, sidechain_user, sidechain_assistant_bash],
        mtime=dt.datetime(2026, 5, 8, 12, 0, tzinfo=timezone.utc),
    )

    src = ClaudeSource(root=tmp_path)
    result = src.fetch(frozen_window)

    assert len(result.items) == 1
    p = result.items[0].payload
    # Only the main (non-sidechain) user prompt is counted.
    assert p["prompt_count"] == 1
    # But the sidechain assistant Bash command IS aggregated.
    assert "ls -la" in p["commands_run"]
