---
quick_id: 260509-ene
slug: copilot-schema-drift-fix
status: complete
created: 2026-05-09
completed: 2026-05-09
---

# SUMMARY: copilot-schema-drift-fix

## Outcome

Live Copilot CLI smoke (`fetch copilot --date 2026-05-07 --json`) now returns **3 ActivityItems** (was 0). Zero `abandoned_session` drops (was 3, all sessions). Real corp work — IcM debugging, PR reviews, PowerShell sessions against ADO + DDS — flows through end to end with prompts, files modified, and commands run populated.

## Bugs Fixed

| # | Field | Was | Is now (Copilot CLI 1.0.39 + agency) |
|---|---|---|---|
| 1 | `user.message` text | `data.text` | `data.content` (newer) → fall back to `data.text` |
| 2 | Shell commands | `shell_completed` event with `data.command` | `tool.execution_start` where `toolName ∈ {powershell, bash, cmd, sh, shell}` with `data.arguments.command` |
| 3 | File edits | `data.path` / `data.file_path` / `data.input.{file_path,path}` | `tool.execution_start` where `toolName ∈ {edit, write, multiedit, notebookedit, str_replace_editor, create, patch}` with `data.arguments.{file_path,path}` |

## Implementation

`src/work_journal/sources/copilot.py:_roll_up` now:
- Reads `data.content` first for `user.message`, falls back to `data.text`
- For `tool.execution_start`, reads `data.toolName`, lowercases, and:
  - If in `_SHELL_TOOLS` → extracts `data.arguments.command` (then `data.command`)
  - If in `_EDITOR_TOOLS` (or unknown) → extracts `data.arguments.{file_path,path}` (then legacy paths)
- `report_intent`/other non-shell-non-editor tools still ignored even if they happen to carry a `file_path`

Added two module-level constants `_SHELL_TOOLS` and `_EDITOR_TOOLS` for tunable schema lists.

## Tests

3 new regression tests in `tests/sources/test_copilot.py`:
- `test_user_message_data_content_field` — data.content path + legacy fallback
- `test_powershell_tool_call_as_command` — toolName=powershell|Bash → arguments.command
- `test_edit_tool_call_as_file_modified` — toolName=Edit|Write → arguments.file_path; report_intent ignored

| Suite | Before | After |
|---|---|---|
| `tests/sources/test_copilot.py` | 13 passed | 16 passed |
| Full `tests/` | 162 passed | 165 passed |

## Live Smoke

```
work-journal fetch copilot --date 2026-05-07 --json
  → kept_count: 3 (was 0)
  → outside_window: 46 (other days, expected)
  → missing_session_files: 8 (sessions w/o both files, expected)
  → abandoned_session: 0 (was 3)
```

## Notes / Followups

- `intent` for the 5/8 ifs session contains corp incident-management text (PR reviews, IcM body). That's working as designed — it's exactly what Phase 3 will filter and Copilot CLI will summarize.
- Watch for: schema may drift again on future Copilot CLI versions. The defensive fallback chain handles legacy fixtures; if a future version introduces yet another shape, add to `_SHELL_TOOLS` / `_EDITOR_TOOLS` or extend the fallback chain.
- Active sessions: the user's currently-open sessions (5 mentioned) may have `events.jsonl` mid-flush; the active-session snapshot logic in `_process_session:218` handles that.

## Commits

- `04de024` — docs(quick): plan copilot schema drift fix
- `83e78e2` — fix(quick): copilot CLI 1.0.39 schema drift in tool.execution_start
