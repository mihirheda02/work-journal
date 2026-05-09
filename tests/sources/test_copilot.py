"""Copilot CLI session-state source test stubs (work_journal.sources.copilot).

Coverage map -> requirements:
  SESS-02 Discovery via glob              : test_glob_session_state_uuid_dirs,
                                            test_workspace_yaml_provides_project_path,
                                            test_session_outside_window_via_yaml_updated_at
  SESS-03 Tolerate file-format wonkiness  : test_partial_last_line_skipped
  SESS-04 Payload minimality              : test_payload_minimality_no_assistant_text
  SESS-05 Schema drift                    : test_schema_drift_unknown_event_types_ignored
  D-14 derived rules                      : test_user_message_count_drives_prompt_count,
                                            test_shell_completed_populates_commands_run,
                                            test_kind_is_coding_session_with_tool_copilot
"""
from __future__ import annotations

import pytest

pytest.importorskip("work_journal.sources.copilot")


def test_glob_session_state_uuid_dirs(tmp_path, frozen_window):
    """SESS-02: ~/.copilot/session-state/<uuid>/events.jsonl discovered via glob."""
    pytest.skip("Wave 2 — copilot.py implementation pending")


def test_workspace_yaml_provides_project_path(tmp_path, load_fixture, frozen_window):
    """SESS-02 + RESEARCH.md: project_path read from workspace.yaml > cwd
    (with workspace.yaml > git_root as the preferred field when present)."""
    pytest.skip("Wave 2 — copilot.py implementation pending")


def test_session_outside_window_via_yaml_updated_at(tmp_path, frozen_window):
    """workspace.yaml > updated_at outside the requested window -> directory skipped
    without opening events.jsonl."""
    pytest.skip("Wave 2 — copilot.py implementation pending")


def test_user_message_count_drives_prompt_count(tmp_path, frozen_window):
    """D-14: prompt_count = count of events.jsonl entries where type=='user.message'."""
    pytest.skip("Wave 2 — copilot.py implementation pending")


def test_shell_completed_populates_commands_run(tmp_path, frozen_window):
    """D-14: commands_run = dedup of shell_completed > data.command across the session."""
    pytest.skip("Wave 2 — copilot.py implementation pending")


def test_payload_minimality_no_assistant_text(tmp_path, frozen_window):
    """SESS-04: assistant.message text is NOT carried in payload (minimality)."""
    pytest.skip("Wave 2 — copilot.py implementation pending")


def test_schema_drift_unknown_event_types_ignored(tmp_path, frozen_window):
    """SESS-05: unknown event 'type' values do not raise; parser continues."""
    pytest.skip("Wave 2 — copilot.py implementation pending")


def test_partial_last_line_skipped(tmp_path, frozen_window):
    """SESS-03 carries through to copilot events.jsonl reader."""
    pytest.skip("Wave 2 — copilot.py implementation pending")


def test_kind_is_coding_session_with_tool_copilot(tmp_path, frozen_window):
    """D-14: emitted ActivityItem has kind='coding_session' and payload.tool='copilot'."""
    pytest.skip("Wave 2 — copilot.py implementation pending")
