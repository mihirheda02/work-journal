---
quick_id: 260509-ene
slug: copilot-schema-drift-fix
status: in-progress
created: 2026-05-09
---

# Plan: copilot-schema-drift-fix

Three Copilot CLI 1.0.39 + agency-wrapper schema-drift bugs in `src/work_journal/sources/copilot.py` cause every real session to drop as `abandoned_session`. Found via smoke test against `~/.copilot/session-state/de3f3313-502e-4d44-9648-92de1c7fef3b/events.jsonl`.

## Bugs

1. **user.message** uses `data.content`, code reads `data.text` → `prompt_count=0` → "abandoned"
2. **Shell commands**: no `shell_completed` event. Real shape is `tool.execution_start` where `toolName in {"powershell","Bash","cmd","sh"}` with `data.arguments.command`
3. **Files modified**: real shape is `tool.execution_start` where `toolName in {"Edit","Write","NotebookEdit","MultiEdit","str_replace_editor"}` with `data.arguments.file_path`. Code looks at `data.path` / `data.file_path` / `data.input.*` which is the wrong shape for this version.

## Tasks

1. Patch `_roll_up` in `copilot.py`:
   - `user.message`: read `data.content` first, fall back to `data.text` (legacy)
   - Treat `tool.execution_start` with shell `toolName` as command source: read `data.arguments.command` first, fall back to `data.command`
   - Treat `tool.execution_start` with editor `toolName` as files-modified source: read `data.arguments.file_path` first, then `data.arguments.path`, then `data.path`/`data.file_path`/`data.input.{file_path,path}` (legacy fallbacks)
   - Keep existing `shell_completed` handling for back-compat

2. Add a real-world derived fixture to `tests/sources/fixtures/copilot_events_real_shape.jsonl` (sanitized — no PRs, no project-specific paths) and `tests/sources/fixtures/copilot_workspace_real_shape.yaml`

3. Add 3 tests in `test_copilot.py`:
   - `test_user_message_content_field` (data.content variant)
   - `test_powershell_tool_call_as_command` (toolName=powershell + arguments.command)
   - `test_edit_tool_call_as_file_modified` (toolName=Edit + arguments.file_path)

4. Run `pytest tests/sources/test_copilot.py -x` — must pass.

5. Live smoke: `python -m work_journal fetch copilot --date 2026-05-07 --json` — must show `kept_count >= 1` (the de3f3313 session).

## Acceptance

- All existing copilot tests still pass
- 3 new tests pass
- Live smoke returns at least one ActivityItem for the user's 5/7 PST session
