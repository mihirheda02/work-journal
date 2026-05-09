"""Claude Code session-state source test stubs (work_journal.sources.claude).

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

import pytest

pytest.importorskip("work_journal.sources.claude")


def test_glob_window_filter_by_mtime(tmp_path, frozen_window):
    """SESS-01: ~/.claude/projects/<encoded-cwd>/*.jsonl discovered via glob;
    files whose mtime is outside the window are skipped."""
    pytest.skip("Wave 2 — claude.py implementation pending")


def test_partial_last_line_skipped(load_fixture, tmp_jsonl_factory, frozen_window):
    """SESS-03: partial last line skipped with logged warning, parse continues."""
    pytest.skip("Wave 2 — claude.py implementation pending")


def test_bom_tolerated(load_fixture, tmp_jsonl_factory, frozen_window):
    """SESS-03: file with UTF-8 BOM read via encoding='utf-8-sig' (BOM swallowed)."""
    pytest.skip("Wave 2 — claude.py implementation pending")


def test_payload_minimality_no_assistant_outputs(tmp_path, frozen_window):
    """SESS-04: payload contains only tool, project_path, session_start_ts,
    session_end_ts, intent, files_modified, commands_run, prompt_count.
    No raw assistant text. No tool_results."""
    pytest.skip("Wave 2 — claude.py implementation pending")


def test_schema_drift_unknown_fields_dont_raise(tmp_path, frozen_window):
    """SESS-05: unknown JSONL keys ignored, parse continues."""
    pytest.skip("Wave 2 — claude.py implementation pending")


def test_project_path_sourced_from_cwd_field(tmp_path, frozen_window):
    """RESEARCH.md note: directory-name encoding is lossy on Windows;
    project_path MUST come from the JSONL `cwd` field, never from the dirname."""
    pytest.skip("Wave 2 — claude.py implementation pending")


def test_oversized_line_skipped_with_log(tmp_path, frozen_window):
    """SESS-03: a single line > 1MB is skipped with a logged warning, not parsed."""
    pytest.skip("Wave 2 — claude.py implementation pending")


def test_oversized_file_skipped(tmp_path, frozen_window):
    """D-13: file > 200MB skipped with logged warning, never opened for parsing."""
    pytest.skip("Wave 2 — claude.py implementation pending")


def test_zero_user_prompts_drops_session(tmp_path, frozen_window):
    """D-13: file with zero user-prompt entries -> dropped with reason 'abandoned_session'."""
    pytest.skip("Wave 2 — claude.py implementation pending")


def test_intent_synthesized_from_longest_user_prompt(tmp_path, frozen_window):
    """D-14: intent = longest message.content where type=user, trimmed to 500 chars."""
    pytest.skip("Wave 2 — claude.py implementation pending")


def test_files_modified_dedup_capped_at_50(tmp_path, frozen_window):
    """D-14: files_modified is dedup'd and capped at 50 entries."""
    pytest.skip("Wave 2 — claude.py implementation pending")


def test_sidechain_excluded_from_prompt_count(tmp_path, frozen_window):
    """RESEARCH.md sidechain caveat: isSidechain=True entries do not count as prompts."""
    pytest.skip("Wave 2 — claude.py implementation pending")
