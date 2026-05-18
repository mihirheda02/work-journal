---
phase: 02
slug: sources
status: draft
nyquist_compliant: false
wave_0_complete: false
created: 2026-05-08
---

# Phase 02 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.
> Scope narrowed 2026-05-08 to ADO + Sessions only (M365 deferred to v2 — see CONTEXT.md Pivot).

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest 8.x (existing — Phase 1 set this up) |
| **Config file** | `pyproject.toml` `[tool.pytest.ini_options]` |
| **Quick run command** | `pytest tests/sources -x --no-header -q` |
| **Full suite command** | `pytest -x --no-header -q` |
| **Estimated runtime** | ~30 seconds (full suite); ~5 seconds (sources only) |
| **HTTP mocking** | `respx` (new dev-only dep — see RESEARCH.md) |
| **Filesystem fixtures** | hand-rolled JSONL/yaml fixtures under `tests/sources/fixtures/` (no live recording — privacy) |

---

## Sampling Rate

- **After every task commit:** Run `pytest tests/sources -x --no-header -q` (sources subset, ~5s)
- **After every plan wave:** Run `pytest -x --no-header -q` (full suite)
- **Before `/gsd-verify-work`:** Full suite must be green; coverage on `sources/*` ≥ 85%
- **Max feedback latency:** 10 seconds for the per-task subset

---

## Per-Task Verification Map

> Filled in by the planner — one row per task. The planner derives `Test Type` and `Automated Command` from the requirement and source.

| Task ID | Plan | Wave | Requirement | Threat Ref | Secure Behavior | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|------------|-----------------|-----------|-------------------|-------------|--------|
| 02-XX-XX | XX | W | REQ-XX | T-02-XX / — | {expected secure behavior or "N/A"} | unit / integration | `{command}` | ❌ W0 | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

The planner MUST land Wave 0 before any v1 source file. Wave 0 establishes the test scaffolding and shared protocol:

- [ ] `tests/sources/conftest.py` — shared fixtures: `respx_mock` for httpx; `tmp_jsonl_factory` for crafting JSONL files with BOM/partial-line/lock variants; `frozen_window` for deterministic `(start_utc, end_utc)`.
- [ ] `tests/sources/test_protocol.py` — Source protocol contract test that any registered source must pass: `fetch(window)` returns `FetchResult(items, stats)`; per-item exceptions accumulate as `dropped_breakdown` not raises; whole-source breakage sets `fetch_status="failed"`.
- [ ] `tests/sources/test_http.py` — `_http.py` wrapper tests: 429+Retry-After honored (parsed seconds), exponential backoff with jitter capped at 5 retries, ADO `x-ms-continuationtoken` paginate-until-absent, page cap enforced, perm 4xx not retried, 60s per-request timeout enforced. (Graph paginator stub has a smoke test that asserts it raises `NotImplementedError` until v2.)
- [ ] `tests/sources/test_ado.py` — stubs for ADO-01..04.
- [ ] `tests/sources/test_claude.py` — stubs for SESS-01..05 (Claude Code path).
- [ ] `tests/sources/test_copilot.py` — stubs for SESS-01..05 (Copilot CLI path).
- [ ] `tests/sources/fixtures/` — hand-rolled fixtures: ADO PR/work-item JSON responses (no live recording — privacy); Claude Code JSONL with `role==user`, tool_use Edit/Write/NotebookEdit, Bash; Copilot CLI events.jsonl with `user.message`, `tool.execution_*`, `file`, `shell_completed` events; corrupted variants (BOM, partial last line, oversized line, malformed JSON).

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| `work-journal fetch ado --date YYYY-MM-DD` returns real ADO items for a known-busy day | ADO-01..04 (Success Criterion 1) | Requires live `az` token + corp network reachability | Run on the corp laptop after `az login`; expect ≥1 PR or work-item ActivityItem; inspect JSON output for `pr_url`, `work_item_id`, ISO-formatted `occurred_at` |
| `work-journal fetch claude --date YYYY-MM-DD` returns sessions for a known-busy day | SESS-01..05 (Success Criterion 1) | Requires real `~/.claude/projects/` history on the laptop | Pick a day with known activity; expect ≥1 `coding_session` ActivityItem with `tool=claude`, `prompt_count > 0`, `files_modified` populated |
| `work-journal fetch copilot --date YYYY-MM-DD` returns sessions for a known-busy day | SESS-01..05 (Success Criterion 1) | Requires real `~/.copilot/session-state/` history on the laptop | Pick a day with known activity; expect ≥1 `coding_session` ActivityItem with `tool=copilot`, `project_path` populated from `workspace.yaml` |
| Active (mid-write) Claude Code JSONL parses without aborting | SESS-02 (Pitfall #7) | Requires a session that's actively being written to during the run | Open a Claude Code session in another window, leave a partial last line, then run `work-journal fetch claude --date today`; expect the parse to skip the partial line with a logged warning, not abort |
| 429 backoff + run continuation against real ADO | ADO-04 (Success Criterion 2) | Hard to reproduce a real 429 deterministically | Optional smoke check: run two `work-journal fetch ado` invocations in quick succession against an org with rate limits; expect Retry-After honored without exception |

---

## Validation Sign-Off

- [ ] All tasks have `<automated>` verify or Wave 0 dependencies
- [ ] Sampling continuity: no 3 consecutive tasks without automated verify
- [ ] Wave 0 covers all MISSING references (test_protocol, test_http, fixtures)
- [ ] No watch-mode flags (`--watch`, `--no-cov` exclusions banned)
- [ ] Feedback latency < 10s for sources subset
- [ ] `nyquist_compliant: true` set in frontmatter after Wave 0 lands and per-task table is populated

**Approval:** pending
