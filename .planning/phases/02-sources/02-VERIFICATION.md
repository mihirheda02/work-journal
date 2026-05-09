---
phase: 02-sources
date: 2026-05-09
verdict: PASS
score: 6/6 success criteria verified, 9/9 in-scope requirements covered
test_suite:
  total: 162
  passed: 162
  failed: 0
  sources_subsuite: 65
---

# Phase 2: Sources Verification Report

**Verified:** 2026-05-09
**Verdict:** PASS
**Method:** Goal-backward — start from ROADMAP success criteria, verify code in
`src/work_journal/sources/`, `src/work_journal/cli/`, and the `tests/sources/`
suite (65/65 passing) provides observable evidence.

## 1. Phase Goal (verbatim from ROADMAP.md, Phase 2)

> Each of the **three v1 sources** (Azure DevOps, Claude Code, Copilot CLI)
> implements the uniform `Source` protocol and yields canonical `ActivityItem`
> instances for any given time window. ADO honors continuation tokens and the
> correct Entra resource scope; local session readers tolerate BOM, partial last
> lines, locked files, and schema drift, and apply the deterministic pre-filter
> inline.
>
> **Pivot — 2026-05-08:** M365 sources (Outlook, Calendar, Teams) and Graph-data
> auth are deferred to v2. Phase 2 ships ADO + Sessions only.
>
> **Requirements (v1 in-scope):** ADO-01, ADO-02, ADO-03, ADO-04, SESS-01,
> SESS-02, SESS-03, SESS-04, SESS-05.

## 2. Success Criteria Verification

| # | Criterion | Status | Evidence |
|---|-----------|--------|----------|
| 1 | Each v1 source invokable via `fetch <ado\|claude\|copilot>` for a known-busy day, real ActivityItems emitted | PASS | `cli/__init__.py:73-92` registers `fetch` subparser with `choices=("ado","claude","copilot")`; `cli/fetch.py:84-185` implements `cmd_fetch` with `--date`, `--start/--end`, `--json`. `tests/sources/test_fetch_cli.py` (7/7 tests) exercises ok-exit, failed-exit, zero-items, JSON shape, v2 source rejection. Live integration against a known-busy day is deferred to UAT (see Section 5). |
| 2 | ADO uses `499b84ac.../.default` Entra scope, continuation-token loop exhausts pages, 429+Retry-After honored | PASS | `auth/scopes.py` `ADO_RESOURCE` constant (referenced from `ado.py:63`); `ado.py:140-142` constructs Bearer header via `az_token.get_token(ADO_RESOURCE)` (no PAT). `_http.py:136-163` `paginate_ado` follows `x-ms-continuationtoken` header until absent. `_http.py:64-76` `_parse_retry_after` + `_wait_strategy:100-109` honors Retry-After before falling back to exponential jitter. Tests: `test_http.py::test_paginate_ado_follows_continuationtoken`, `test_paginate_ado_stops_when_no_token`, `test_get_with_retry_honors_retry_after`, `test_get_with_retry_5xx_retried`, `test_ado.py::test_continuation_token_drives_pagination`. |
| 3 | Claude session reader handles active mid-write JSONL with BOM and partial last line; payload contains only user prompts/files/commands/project/timestamps — never raw assistant outputs | PASS | `_jsonl.py:30-93` opens with `utf-8-sig` (BOM consumed), tracks `last_line_terminated` and skips/logs partial trailing line. `claude.py:128-143` snapshot-via-`shutil.copy2` when mtime within 60s (locked-file tolerance). `claude.py:200-217` extracts only `tool_use` blocks (Edit/Write/NotebookEdit `file_path`, Bash `command`); never serializes `assistant.content` text. `claude.py:242-258` payload shape is `{tool, project_path, session_start_ts, session_end_ts, intent, files_modified, commands_run, prompt_count}`. Tests: `test_claude.py::test_bom_tolerated`, `test_partial_last_line_skipped`, `test_payload_minimality_no_assistant_outputs`, `test_schema_drift_unknown_fields_dont_raise`. |
| 4 | Copilot CLI reader produces equivalent ActivityItem(kind=coding_session) from events.jsonl + workspace.yaml with same per-session rollup | PASS | `copilot.py:60-103` defensive JSONL streaming (BOM strip, partial last-line drop, oversized-line skip). `copilot.py:162-240` parses `workspace.yaml` for `git_root`/`cwd` and `updated_at` window filter; `_roll_up:242-339` emits identical payload contract as Claude with `tool="copilot"`. Tests: `test_copilot.py::test_kind_is_coding_session_with_tool_copilot`, `test_workspace_yaml_provides_project_path`, `test_user_message_count_drives_prompt_count`, `test_partial_last_line_skipped`, `test_against_bundled_fixture` (13/13 tests pass). |
| 5 | A failing source does NOT abort harvest; siblings continue; failure recorded as `fetch_status='failed'` | PASS | `harvest.py:35-70` `harvest_all` wraps each `src.fetch(window)` in `try/except Exception`; on raise, synthesizes `_failed_result` with `fetch_status="failed"`. `KeyboardInterrupt`/`SystemExit` (BaseException) propagate so user can ctrl-C. Each source also catches its own breakage (`ado.py:182-204`, `claude.py:72-88`, `copilot.py:132-148`) and returns `failed` without raising. Tests: `test_harvest.py::test_one_raising_source_does_not_abort_others`, `test_one_returning_failed_does_not_affect_others`, `test_all_three_failing_returns_three_failed_results`, `test_keyboardinterrupt_propagates`. |
| 6 | `sources/_http.py` retains documented Graph paginator stub for future v2 plug-in | PASS | `_http.py:166-185` `paginate_graph` exists with explicit `NotImplementedError` and docstring referencing `02-CONTEXT.md Pivot 2026-05-08`. Same shape as `paginate_ado` so v2 plug-in won't redesign the wrapper. Test: `test_http.py::test_paginate_graph_is_stub_until_v2`. |

**Score: 6/6 PASS**

## 3. Requirement Coverage (v1 in-scope)

| ID | Description (paraphrased) | Status | Evidence |
|----|---------------------------|--------|----------|
| ADO-01 | PRs user authored — created/updated/completed in window | COVERED | `ado.py:221-269` `_fetch_pr_authored` runs three queries with `queryTimeRangeType in (created, updated, closed)` and dedupes on `pullRequestId`. Test: `test_ado.py::test_pr_authored_dedup_across_three_query_modes`. |
| ADO-02 | PRs user reviewed with substantive comments (not "lgtm"/emoji drive-bys) | COVERED | `ado.py:273-427` `_fetch_pr_reviewed` + `_build_pr_review_item` drops `vote==0` ("no_vote") and reviewers without own-comment threads ("drive_by_approval"). Per-thread payload (`thread_payloads`) carries `comment_count_by_user`, `total_words_by_user`, `is_resolved`. Tests: `test_pr_review_per_thread_payload`, `test_pr_review_drops_driveby_approval`, `test_pr_review_drops_novote`. |
| ADO-03 | Work items created/completed/commented on in window | COVERED | `ado.py:431-569` WIQL POST -> id list -> batched `GET workItems` + per-WI comments filtered to user-authored in-window. Test: `test_ado.py::test_work_items_via_wiql_then_comments`. |
| ADO-04 | Continuation token (`x-ms-continuationtoken`) handling | COVERED | `_http.py:136-163` + tests `test_paginate_ado_follows_continuationtoken`, `test_paginate_ado_stops_when_no_token`, `test_paginate_ado_page_cap_enforced`, `test_continuation_token_drives_pagination`. |
| SESS-01 | Read Claude Code transcripts from `~/.claude/projects/<encoded-cwd>/*.jsonl` | COVERED | `claude.py:48-49` + `claude.py:68` `self.root.glob("*/*.jsonl")`. Test: `test_claude.py::test_glob_window_filter_by_mtime`. |
| SESS-02 | Read Copilot CLI session-state from `~/.copilot/session-state/` | COVERED | `copilot.py:56-57` + `copilot.py:119-128` iterates `<uuid>/{events.jsonl, workspace.yaml}`. Test: `test_copilot.py::test_glob_session_state_uuid_dirs`. |
| SESS-03 | BOM-tolerant, partial-last-line tolerant, locked-file tolerant | COVERED | `_jsonl.py:37` `encoding="utf-8-sig"`; `_jsonl.py:42-93` last-line-terminated tracking. `claude.py:128-143` and `copilot.py:217-234` snapshot-via-copy when mtime within 60s. Tests: `test_claude.py::test_bom_tolerated`, `test_partial_last_line_skipped`, `test_oversized_line_skipped_with_log`; `test_copilot.py::test_partial_last_line_skipped`. |
| SESS-04 | Deterministic pre-filter extracts only prompts, files, commands, project path, timestamp range — NOT raw assistant outputs | COVERED | `claude.py:188-217` only extracts `tool_use` block inputs (file_path/command), never raw assistant content. `copilot.py:270-300` only extracts `user.message.text`, `shell_completed.command`, `file/tool.execution_start.path`. Payloads (`claude.py:242-258`, `copilot.py:323-332`) carry exactly the contract fields. Tests: `test_claude.py::test_payload_minimality_no_assistant_outputs`, `test_copilot.py::test_payload_minimality_no_assistant_text`. |
| SESS-05 | Schema-drift tolerance — unknown fields don't break pipeline | COVERED | `_jsonl.py:79-87` skips non-dict and unparseable lines with log. `claude.py:166-167, 181-217` defensive `isinstance` checks throughout. `copilot.py:301` "all other event types ignored". Tests: `test_claude.py::test_schema_drift_unknown_fields_dont_raise`, `test_copilot.py::test_schema_drift_unknown_event_types_ignored`. |

**Coverage: 9/9 in-scope requirements COVERED.**

**Deferred (v2, NOT verified):** M365-01 .. M365-06 — per ROADMAP Phase 2 Pivot, these were dropped from Phase 2 after the `Connect-MgGraph` admin-consent hard-fail (2026-05-08). They remain in REQUIREMENTS.md tagged for v2.

## 4. Test Suite Results

```
$ python -m pytest tests/ -q
162 passed in 8.83s
```

| Suite | Tests | Pass | Fail |
|-------|------:|-----:|-----:|
| tests/sources/test_protocol.py | 4 | 4 | 0 |
| tests/sources/test_http.py | 13 | 13 | 0 |
| tests/sources/test_ado.py | 9 | 9 | 0 |
| tests/sources/test_claude.py | 12 | 12 | 0 |
| tests/sources/test_copilot.py | 13 | 13 | 0 |
| tests/sources/test_fetch_cli.py | 7 | 7 | 0 |
| tests/sources/test_harvest.py | 7 | 7 | 0 |
| **Sources sub-total** | **65** | **65** | **0** |
| Other (auth, cli, journal, logging, notify, state, timewindow) | 97 | 97 | 0 |
| **Total** | **162** | **162** | **0** |

## 5. Known Gaps & UAT Items

These are not blockers — they are out-of-band live-environment validations that
cannot be run from a unit-test harness.

1. **Live ADO integration test against a real busy day not run.** All ADO
   verification was via `respx`-mocked HTTP. A `work-journal fetch ado --date
   YYYY-MM-DD` invocation against `dev.azure.com/<real-org>` is the canonical
   end-to-end smoke test. To do at start of Phase 3 calibration.
2. **Live Claude Code session against an in-progress session not run.** Unit
   tests fabricate JSONL fixtures with synthetic mid-write content. A real
   `fetch claude --date <today>` while a Claude Code session is open is the
   canonical race-condition smoke test.
3. **Live Copilot CLI session integration not run.** Same caveat — unit tests
   used a bundled fixture (`tests/sources/fixtures/`). Real `~/.copilot/
   session-state/` content varies by Copilot CLI version; defensive parsing
   should absorb drift, but worth one live exercise.
4. **`paginate_graph` is a documented stub.** Intentional per Pivot. No
   verification required; v2 phase will fill it in.

None of the above blocks promotion to Phase 3 because the design decision was
explicitly to ship Phase 2 with mock-driven verification and let Phase 3
calibration (filter + summarize against real days) double as the live
integration smoke test. Track UAT items 1-3 as part of Phase 3 entry checklist.

## 6. Verdict + Recommendation

**Verdict: PASS.**

- All 6 ROADMAP success criteria for Phase 2 (v1 narrowed scope) have
  observable evidence in the codebase and dedicated automated tests.
- All 9 in-scope requirements (ADO-01..04, SESS-01..05) are covered with
  source-level grep evidence and at least one targeted test each.
- Whole test suite green: 162/162.
- The pivot deferring M365-01..06 to v2 is consistently honored — registry,
  CLI argparse `choices`, and `paginate_graph` stub all explicitly cite
  `02-CONTEXT.md Pivot 2026-05-08`.
- No anti-patterns, stubs, or hollow wiring detected in the source modules.
  `paginate_graph` is a deliberate documented stub, not an accidental one.

**Recommendation: Proceed to Phase 3 (Filter + Summarize).**

The Phase 3 dry-run command will, as a side effect, perform the live
integration smoke test for ADO and the two session sources noted in Section 5.
If a regression surfaces during that live exercise, file a Phase 2 follow-up;
do not block Phase 3 planning waiting for it.

---
*Verified: 2026-05-09*
*Verifier: Claude (gsd-verifier, opus-4-7)*
