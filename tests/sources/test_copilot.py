"""Copilot CLI session-state source tests (work_journal.sources.copilot).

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

import datetime as dt
import json
from datetime import timezone

import pytest

pytest.importorskip("work_journal.sources.copilot")

from work_journal.sources.base import Source  # noqa: E402
from work_journal.sources.copilot import CopilotSource  # noqa: E402


def _write_session(
    root,
    uuid: str,
    *,
    events: list[dict] | bytes,
    workspace: dict | str,
):
    """Materialize root/<uuid>/{events.jsonl, workspace.yaml}."""
    sess = root / uuid
    sess.mkdir(parents=True, exist_ok=True)
    events_path = sess / "events.jsonl"
    if isinstance(events, bytes):
        events_path.write_bytes(events)
    else:
        events_path.write_text(
            "".join(json.dumps(e) + "\n" for e in events),
            encoding="utf-8",
        )

    workspace_path = sess / "workspace.yaml"
    if isinstance(workspace, str):
        workspace_path.write_text(workspace, encoding="utf-8")
    else:
        # render via yaml.safe_dump to handle quoting, backslashes, etc.
        import yaml as _yaml
        workspace_path.write_text(
            _yaml.safe_dump(workspace, sort_keys=False),
            encoding="utf-8",
        )
    return sess


def _ws_in_window(**overrides) -> dict:
    base = {
        "id": "cop-sess-001",
        "cwd": "C:\\repos\\proj",
        "git_root": "C:\\repos\\proj",
        "repository": "org/repo",
        "host_type": "ado",
        "branch": "master",
        "summary_count": 0,
        "created_at": "2026-05-08T09:00:00Z",
        "updated_at": "2026-05-08T11:00:00Z",
    }
    base.update(overrides)
    return base


def test_protocol_compliance():
    """CopilotSource implements the Source protocol."""
    assert isinstance(CopilotSource(), Source)


def test_glob_session_state_uuid_dirs(tmp_path, frozen_window):
    """SESS-02: ~/.copilot/session-state/<uuid>/events.jsonl discovered via glob."""
    root = tmp_path / "session-state"
    root.mkdir()
    _write_session(
        root,
        "uuid-aaa",
        events=[
            {
                "type": "user.message",
                "timestamp": "2026-05-08T10:00:00Z",
                "data": {"text": "hello"},
            }
        ],
        workspace=_ws_in_window(),
    )
    _write_session(
        root,
        "uuid-bbb",
        events=[
            {
                "type": "user.message",
                "timestamp": "2026-05-08T10:30:00Z",
                "data": {"text": "second"},
            }
        ],
        workspace=_ws_in_window(id="cop-sess-002"),
    )
    src = CopilotSource(root=root)
    result = src.fetch(frozen_window)
    assert result.stats.fetch_status == "ok"
    assert result.stats.kept_count == 2
    assert len(result.items) == 2


def test_workspace_yaml_provides_project_path(tmp_path, frozen_window):
    """SESS-02: project_path read from workspace.yaml; git_root preferred over cwd."""
    root = tmp_path / "session-state"
    root.mkdir()
    _write_session(
        root,
        "uuid-aaa",
        events=[
            {
                "type": "user.message",
                "timestamp": "2026-05-08T10:00:00Z",
                "data": {"text": "do it"},
            }
        ],
        workspace=_ws_in_window(
            cwd="C:\\different\\cwd",
            git_root="C:\\repos\\proj",
        ),
    )
    src = CopilotSource(root=root)
    result = src.fetch(frozen_window)
    assert len(result.items) == 1
    assert result.items[0].payload["project_path"] == "C:\\repos\\proj"


def test_session_outside_window_via_yaml_updated_at(tmp_path, frozen_window):
    """workspace.yaml.updated_at outside window -> directory skipped."""
    root = tmp_path / "session-state"
    root.mkdir()
    _write_session(
        root,
        "uuid-old",
        events=[
            {
                "type": "user.message",
                "timestamp": "2026-05-01T10:00:00Z",
                "data": {"text": "old"},
            }
        ],
        workspace=_ws_in_window(updated_at="2026-05-01T10:00:00Z"),
    )
    src = CopilotSource(root=root)
    result = src.fetch(frozen_window)
    assert result.stats.kept_count == 0
    assert result.stats.dropped_breakdown.get("outside_window") == 1


def test_user_message_count_drives_prompt_count(tmp_path, frozen_window):
    """D-14: prompt_count = count of entries where type=='user.message'."""
    root = tmp_path / "session-state"
    root.mkdir()
    _write_session(
        root,
        "uuid-aaa",
        events=[
            {
                "type": "user.message",
                "timestamp": "2026-05-08T10:00:00Z",
                "data": {"text": "first prompt"},
            },
            {
                "type": "assistant.message",
                "timestamp": "2026-05-08T10:00:05Z",
                "data": {"text": "ignored"},
            },
            {
                "type": "user.message",
                "timestamp": "2026-05-08T10:01:00Z",
                "data": {"text": "second prompt"},
            },
            {
                "type": "user.message",
                "timestamp": "2026-05-08T10:02:00Z",
                "data": {"text": "third"},
            },
        ],
        workspace=_ws_in_window(),
    )
    src = CopilotSource(root=root)
    result = src.fetch(frozen_window)
    assert len(result.items) == 1
    assert result.items[0].payload["prompt_count"] == 3


def test_shell_completed_populates_commands_run(tmp_path, frozen_window):
    """D-14: commands_run = dedup of shell_completed > data.command across the session."""
    root = tmp_path / "session-state"
    root.mkdir()
    _write_session(
        root,
        "uuid-aaa",
        events=[
            {
                "type": "user.message",
                "timestamp": "2026-05-08T10:00:00Z",
                "data": {"text": "go"},
            },
            {
                "type": "shell_completed",
                "timestamp": "2026-05-08T10:00:10Z",
                "data": {"command": "git status", "exit_code": 0},
            },
            {
                "type": "shell_completed",
                "timestamp": "2026-05-08T10:00:20Z",
                "data": {"command": "pytest", "exit_code": 0},
            },
            {
                "type": "shell_completed",
                "timestamp": "2026-05-08T10:00:30Z",
                "data": {"command": "git status", "exit_code": 0},
            },
        ],
        workspace=_ws_in_window(),
    )
    src = CopilotSource(root=root)
    result = src.fetch(frozen_window)
    assert len(result.items) == 1
    cmds = result.items[0].payload["commands_run"]
    assert cmds == ["git status", "pytest"]


def test_payload_minimality_no_assistant_text(tmp_path, frozen_window):
    """SESS-04: assistant.message text NOT carried in payload."""
    secret = "ASSISTANT-LEAKED-TEXT-SHOULD-NOT-APPEAR"
    root = tmp_path / "session-state"
    root.mkdir()
    _write_session(
        root,
        "uuid-aaa",
        events=[
            {
                "type": "user.message",
                "timestamp": "2026-05-08T10:00:00Z",
                "data": {"text": "user prompt only"},
            },
            {
                "type": "assistant.message",
                "timestamp": "2026-05-08T10:00:05Z",
                "data": {"text": secret},
            },
        ],
        workspace=_ws_in_window(),
    )
    src = CopilotSource(root=root)
    result = src.fetch(frozen_window)
    assert len(result.items) == 1
    payload = result.items[0].payload
    # Field set is exactly the locked seven (plus tool flag = eight).
    assert set(payload.keys()) == {
        "tool",
        "project_path",
        "session_start_ts",
        "session_end_ts",
        "intent",
        "files_modified",
        "commands_run",
        "prompt_count",
    }
    # And the assistant text must not appear anywhere in the payload values.
    assert secret not in json.dumps(payload, default=str)


def test_schema_drift_unknown_event_types_ignored(tmp_path, frozen_window):
    """SESS-05: unknown event 'type' values do not raise; parser continues."""
    root = tmp_path / "session-state"
    root.mkdir()
    _write_session(
        root,
        "uuid-aaa",
        events=[
            {
                "type": "user.message",
                "timestamp": "2026-05-08T10:00:00Z",
                "data": {"text": "kick off"},
            },
            {
                "type": "totally.new.event.kind.v99",
                "timestamp": "2026-05-08T10:00:05Z",
                "data": {"weird": {"nested": [1, 2, 3]}},
            },
            {
                "type": "skill.invoked",
                "timestamp": "2026-05-08T10:00:10Z",
                "data": {"name": "foo"},
            },
            {
                "type": "shell_completed",
                "timestamp": "2026-05-08T10:00:20Z",
                "data": {"command": "ls"},
            },
        ],
        workspace=_ws_in_window(),
    )
    src = CopilotSource(root=root)
    result = src.fetch(frozen_window)
    assert result.stats.fetch_status == "ok"
    assert len(result.items) == 1
    assert result.items[0].payload["prompt_count"] == 1
    assert result.items[0].payload["commands_run"] == ["ls"]


def test_partial_last_line_skipped(tmp_path, frozen_window):
    """SESS-03: events.jsonl with a partial trailing line is tolerated."""
    root = tmp_path / "session-state"
    root.mkdir()
    # Two complete lines + a partial trailing line (no newline, truncated JSON).
    good1 = json.dumps(
        {
            "type": "user.message",
            "timestamp": "2026-05-08T10:00:00Z",
            "data": {"text": "a"},
        }
    )
    good2 = json.dumps(
        {
            "type": "shell_completed",
            "timestamp": "2026-05-08T10:00:10Z",
            "data": {"command": "ls"},
        }
    )
    partial = '{"type":"user.message","timestamp":"2026-05-08T10:00:20Z","data":{"text":"part'
    raw = (good1 + "\n" + good2 + "\n" + partial).encode("utf-8")
    _write_session(
        root,
        "uuid-aaa",
        events=raw,
        workspace=_ws_in_window(),
    )
    src = CopilotSource(root=root)
    result = src.fetch(frozen_window)
    assert result.stats.fetch_status == "ok"
    assert len(result.items) == 1
    # Only the first user.message counts; the partial line is dropped.
    assert result.items[0].payload["prompt_count"] == 1
    assert result.items[0].payload["commands_run"] == ["ls"]


def test_kind_is_coding_session_with_tool_copilot(tmp_path, frozen_window):
    """D-14: emitted ActivityItem has kind='coding_session' and payload.tool='copilot'."""
    root = tmp_path / "session-state"
    root.mkdir()
    _write_session(
        root,
        "uuid-aaa",
        events=[
            {
                "type": "user.message",
                "timestamp": "2026-05-08T10:00:00Z",
                "data": {"text": "do thing"},
            }
        ],
        workspace=_ws_in_window(),
    )
    src = CopilotSource(root=root)
    result = src.fetch(frozen_window)
    assert len(result.items) == 1
    item = result.items[0]
    assert item.kind == "coding_session"
    assert item.source == "copilot"
    assert item.payload["tool"] == "copilot"
    # occurred_at is tz-aware UTC.
    assert isinstance(item.occurred_at, dt.datetime)
    assert item.occurred_at.tzinfo is not None
    assert item.occurred_at.utcoffset() == dt.timedelta(0)


def test_abandoned_session_dropped(tmp_path, frozen_window):
    """Zero user.message entries -> abandoned_session drop, no item emitted."""
    root = tmp_path / "session-state"
    root.mkdir()
    _write_session(
        root,
        "uuid-aaa",
        events=[
            {
                "type": "session.start",
                "timestamp": "2026-05-08T10:00:00Z",
                "data": {},
            },
            {
                "type": "shell_completed",
                "timestamp": "2026-05-08T10:00:10Z",
                "data": {"command": "ls"},
            },
        ],
        workspace=_ws_in_window(),
    )
    src = CopilotSource(root=root)
    result = src.fetch(frozen_window)
    assert result.stats.kept_count == 0
    assert result.stats.dropped_breakdown.get("abandoned_session") == 1


def test_root_missing_returns_ok_with_no_items(tmp_path, frozen_window):
    """Missing root dir returns FetchResult ok with empty items (whole-source guard)."""
    src = CopilotSource(root=tmp_path / "does-not-exist")
    result = src.fetch(frozen_window)
    assert result.stats.fetch_status == "ok"
    assert result.items == []


# Use the bundled fixture file to confirm the field-name extraction.
def test_against_bundled_fixture(tmp_path, load_fixture, frozen_window):
    """End-to-end: tests/sources/fixtures/copilot_*.* round-trip through CopilotSource."""
    raw_events = load_fixture("copilot_events_minimal.jsonl")
    raw_ws = load_fixture("copilot_workspace.yaml")
    root = tmp_path / "session-state"
    root.mkdir()
    sess = root / "uuid-fixture"
    sess.mkdir()
    (sess / "events.jsonl").write_bytes(raw_events)
    (sess / "workspace.yaml").write_text(raw_ws, encoding="utf-8")
    src = CopilotSource(root=root)
    result = src.fetch(frozen_window)
    assert result.stats.fetch_status == "ok"
    assert len(result.items) == 1
    payload = result.items[0].payload
    assert payload["tool"] == "copilot"
    assert payload["prompt_count"] == 1
    assert "git status" in payload["commands_run"]
    # The fixture's tool.execution_start carries data.path -> should be picked up.
    assert any("bar.py" in p for p in payload["files_modified"])


# --- Schema drift regression: Copilot CLI 1.0.39 + agency wrapper shape -------


def test_user_message_data_content_field(tmp_path, frozen_window):
    """Real Copilot CLI uses data.content (not data.text) for user prompts.

    Regression for: every real session dropped as 'abandoned' because
    code only read data.text. Validates content-field path.
    """
    root = tmp_path / "session-state"
    root.mkdir()
    _write_session(
        root,
        "uuid-content",
        events=[
            {
                "type": "session.start",
                "data": {"sessionId": "uuid-content"},
                "timestamp": "2026-05-08T10:00:00Z",
            },
            {
                "type": "user.message",
                "data": {"content": "review this PR"},  # NEW shape
                "timestamp": "2026-05-08T10:01:00Z",
            },
            {
                "type": "user.message",
                "data": {"text": "legacy fallback"},  # legacy shape still works
                "timestamp": "2026-05-08T10:02:00Z",
            },
        ],
        workspace={
            "id": "uuid-content",
            "cwd": "C:/repo",
            "git_root": "C:/repo",
            "updated_at": "2026-05-08T10:05:00Z",
        },
    )
    src = CopilotSource(root=root)
    result = src.fetch(frozen_window)
    assert result.stats.fetch_status == "ok"
    assert len(result.items) == 1
    payload = result.items[0].payload
    assert payload["prompt_count"] == 2
    assert payload["intent"]  # not empty
    assert "review this PR" in payload["intent"] or "legacy fallback" in payload["intent"]


def test_powershell_tool_call_as_command(tmp_path, frozen_window):
    """tool.execution_start with toolName=powershell should populate commands_run.

    Regression: real Copilot CLI emits no shell_completed events; commands
    flow through tool.execution_start with toolName in {powershell,Bash,...}
    and data.arguments.command.
    """
    root = tmp_path / "session-state"
    root.mkdir()
    _write_session(
        root,
        "uuid-ps",
        events=[
            {
                "type": "user.message",
                "data": {"content": "run a script"},
                "timestamp": "2026-05-08T10:00:00Z",
            },
            {
                "type": "tool.execution_start",
                "data": {
                    "toolName": "powershell",
                    "arguments": {"command": "Get-ChildItem"},
                },
                "timestamp": "2026-05-08T10:01:00Z",
            },
            {
                "type": "tool.execution_start",
                "data": {
                    "toolName": "Bash",
                    "arguments": {"command": "ls -la"},
                },
                "timestamp": "2026-05-08T10:02:00Z",
            },
        ],
        workspace={
            "id": "uuid-ps",
            "cwd": "C:/repo",
            "git_root": "C:/repo",
            "updated_at": "2026-05-08T10:05:00Z",
        },
    )
    src = CopilotSource(root=root)
    result = src.fetch(frozen_window)
    assert len(result.items) == 1
    cmds = result.items[0].payload["commands_run"]
    assert "Get-ChildItem" in cmds
    assert "ls -la" in cmds


def test_edit_tool_call_as_file_modified(tmp_path, frozen_window):
    """tool.execution_start with toolName=Edit should populate files_modified.

    Regression: real Copilot CLI nests file_path under data.arguments,
    not data.path / data.input.file_path.
    """
    root = tmp_path / "session-state"
    root.mkdir()
    _write_session(
        root,
        "uuid-edit",
        events=[
            {
                "type": "user.message",
                "data": {"content": "fix the bug"},
                "timestamp": "2026-05-08T10:00:00Z",
            },
            {
                "type": "tool.execution_start",
                "data": {
                    "toolName": "Edit",
                    "arguments": {"file_path": "C:/repo/src/main.py"},
                },
                "timestamp": "2026-05-08T10:01:00Z",
            },
            {
                "type": "tool.execution_start",
                "data": {
                    "toolName": "Write",
                    "arguments": {"file_path": "C:/repo/tests/test_main.py"},
                },
                "timestamp": "2026-05-08T10:02:00Z",
            },
            {
                # Non-editor tool with file_path should NOT show up.
                "type": "tool.execution_start",
                "data": {
                    "toolName": "report_intent",
                    "arguments": {"intent": "fixing bug"},
                },
                "timestamp": "2026-05-08T10:03:00Z",
            },
        ],
        workspace={
            "id": "uuid-edit",
            "cwd": "C:/repo",
            "git_root": "C:/repo",
            "updated_at": "2026-05-08T10:05:00Z",
        },
    )
    src = CopilotSource(root=root)
    result = src.fetch(frozen_window)
    assert len(result.items) == 1
    files = result.items[0].payload["payload"] if False else result.items[0].payload["files_modified"]
    assert "C:/repo/src/main.py" in files
    assert "C:/repo/tests/test_main.py" in files
    assert len(files) == 2  # report_intent ignored

