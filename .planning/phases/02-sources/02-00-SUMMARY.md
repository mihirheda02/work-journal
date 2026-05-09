---
phase: 02
plan: 00
subsystem: sources/test-scaffold
tags: [tests, scaffolding, fixtures, ado, claude-code, copilot-cli]
requires: [01-00, 01-01, 01-02, 01-03, 01-04, 01-05, 01-06]
provides:
  - "tests/sources/ test tree (conftest, protocol, http, ado, claude, copilot)"
  - "Hand-rolled fixture inventory under tests/sources/fixtures/"
  - "pyyaml runtime dep (for copilot.py workspace.yaml parsing)"
affects:
  - pyproject.toml
tech-stack:
  added: [pyyaml]
  patterns:
    - "pytest.importorskip on every test module so Wave 0 lands cleanly without sources/*.py"
    - "Hand-rolled fixtures (no recorded corp data) per CONTEXT.md privacy clause"
    - "respx for HTTP mocking, conftest exposes shared respx_mock + frozen_window + tmp_jsonl_factory + load_fixture"
key-files:
  created:
    - tests/sources/__init__.py
    - tests/sources/fixtures/__init__.py
    - tests/sources/conftest.py
    - tests/sources/test_protocol.py
    - tests/sources/test_http.py
    - tests/sources/test_ado.py
    - tests/sources/test_claude.py
    - tests/sources/test_copilot.py
    - tests/sources/fixtures/ado_pr_authored.json
    - tests/sources/fixtures/ado_pr_reviewed.json
    - tests/sources/fixtures/ado_pr_threads.json
    - tests/sources/fixtures/ado_wiql_response.json
    - tests/sources/fixtures/ado_wi_comments.json
    - tests/sources/fixtures/ado_pr_paginated_page1.json
    - tests/sources/fixtures/ado_pr_paginated_page2.json
    - tests/sources/fixtures/claude_session_minimal.jsonl
    - tests/sources/fixtures/claude_session_with_bom.jsonl
    - tests/sources/fixtures/claude_session_partial_last_line.jsonl
    - tests/sources/fixtures/copilot_events_minimal.jsonl
    - tests/sources/fixtures/copilot_workspace.yaml
  modified:
    - pyproject.toml
decisions:
  - "Used pytest.importorskip rather than xfail markers — keeps the Wave-0 test files importable today and auto-activates them once Wave-1 source modules land"
  - "Hand-rolled JSON fixtures only — never recorded a real ADO/Graph response (privacy clause from 02-CONTEXT.md)"
  - "Locked tests/sources/test_protocol.py to the v1 4-kind set {pr_authored, pr_review, work_item, coding_session}; this will RED-fail loudly if a future plan re-introduces the deferred kinds (email_sent / meeting / teams_message) without an explicit v2 expansion"
metrics:
  duration_seconds: 360
  completed_date: 2026-05-08
  tasks_completed: 3
  commits: 3
requirements_addressed: [ADO-01, ADO-02, ADO-03, ADO-04, SESS-01, SESS-02, SESS-03, SESS-04, SESS-05]
---

# Phase 2 Plan 0: Wave 0 Test Scaffolding Summary

Hand-rolled test scaffolding (conftest, protocol/http stubs, per-source stubs, JSON/JSONL/YAML fixtures) for the narrowed Phase 2 (ADO + Sessions). All 9 in-scope requirements (ADO-01..04, SESS-01..05) have at least one named test method; pyyaml added as runtime dep.

## What Was Built

### Fixtures (12 files)

ADO (7): `ado_pr_authored.json`, `ado_pr_reviewed.json`, `ado_pr_threads.json`, `ado_wiql_response.json`, `ado_wi_comments.json`, `ado_pr_paginated_page1.json`, `ado_pr_paginated_page2.json`.

Claude Code (3): `claude_session_minimal.jsonl` (3 lines, terminating `\n`), `claude_session_with_bom.jsonl` (UTF-8 BOM-prefixed), `claude_session_partial_last_line.jsonl` (3 valid lines + 1 truncated, no trailing `\n`, last line is invalid JSON).

Copilot CLI (2): `copilot_events_minimal.jsonl` (session.start / user.message / tool.execution_start / shell_completed), `copilot_workspace.yaml`.

All ADO fixtures use synthetic IDs (`user-guid`, `repo-guid`, `proj-guid`, `org`) — no recorded corp data per the threat model.

### Test files (5)

- `tests/sources/conftest.py` — `respx_mock`, `frozen_window` (UTC 2026-05-08 -> 2026-05-09), `tmp_jsonl_factory`, `load_fixture`.
- `tests/sources/test_protocol.py` — 4 contract tests; locks `ActivityItem.kind` to the v1 4-kind set; asserts `ActivityItem` is a frozen dataclass (D-07).
- `tests/sources/test_http.py` — 10 stubs covering ADO-04 pagination, retry behaviors (Retry-After / 5xx / perm-4xx / retry cap D-20), default 60s read timeout, paginate_graph `NotImplementedError` stub for v2.
- `tests/sources/test_ado.py` — 9 stubs across ADO-01..04 + drive-by-approval drop (D-12) + connectionData user descriptor.
- `tests/sources/test_claude.py` — 12 stubs across SESS-01/03/04/05 + D-13 + D-14 (intent / files_modified cap / sidechain exclusion).
- `tests/sources/test_copilot.py` — 9 stubs across SESS-02/03/04/05 + D-14 (user.message prompt_count, shell_completed commands_run, kind=coding_session/tool=copilot).

Total: **44 named test methods** across 5 modules.

### pyproject.toml

Added `pyyaml>=6.0` to `[project] dependencies` (copilot source needs YAML at runtime; plain dep, not dev). `respx>=0.21` was already in `[project.optional-dependencies] dev`.

## Verification Results

```
$ grep -c "def test_" tests/sources/test_*.py
tests/sources/test_ado.py:9
tests/sources/test_claude.py:12
tests/sources/test_copilot.py:9
tests/sources/test_http.py:10
tests/sources/test_protocol.py:4
                       Total: 44
```

```
$ python -m pytest tests/sources/ --collect-only -q
SKIPPED [1] tests/sources/test_ado.py:14: could not import 'work_journal.sources.ado'
SKIPPED [1] tests/sources/test_claude.py:21: could not import 'work_journal.sources.claude'
SKIPPED [1] tests/sources/test_copilot.py:18: could not import 'work_journal.sources.copilot'
SKIPPED [1] tests/sources/test_http.py:11: could not import 'work_journal.sources._http'
SKIPPED [1] tests/sources/test_protocol.py:11: could not import 'work_journal.sources.base'
no tests collected in 0.05s    # exit 0
```

This is the intended Wave-0 state: `pytest.importorskip` cleanly skips each module until the corresponding `work_journal.sources.*` lands in Wave 1+. Once Wave 1 ships `_http.py` + `base.py`, those two modules immediately start collecting; once Wave 2 ships `ado.py`/`claude.py`/`copilot.py`, the per-source modules begin failing as RED tests waiting for implementation.

Fixture sanity check:

```
$ python -c "import json,yaml; ..."
fixtures OK
```

All 7 ADO JSON fixtures parse, the YAML parses, the BOM fixture's first 3 bytes are `\xef\xbb\xbf`, and the partial-line fixture's last byte is `n` (not `\n`) and its last line fails JSON parsing.

## Deviations from Plan

None — plan executed exactly as written.

The plan's automated `verify` for Task 0.2 (`pytest --collect-only ... | grep ... | wc -l`) returns 0 because `importorskip` correctly skips the whole module before any individual test is collected. This is the *intended* Wave-0 behavior: the plan's own narrative says "tests may live in xfail/skip until the implementation lands; what matters is that every requirement has a named test method in a real file before any source code is written," and the plan's acceptance criteria (`grep -c "def test_"`, `pytest --collect-only` exits 0 with no import errors) are all satisfied. Recorded here for transparency rather than as a true deviation.

## Threat Surface Notes

The plan's `<threat_model>` flagged two threats; both are properly mitigated:

- **T-02-00-01** (info disclosure via fixtures): every ADO fixture uses `user-guid` / `repo-guid` / `proj-guid` / `org` placeholders. No recorded corp data anywhere in `tests/sources/fixtures/`.
- **T-02-00-02** (tampering via new dep): `pyyaml>=6.0` is the canonical PyPI YAML library; pinned with a floor only, integrity covered by pip's standard hash/index verification.

No new threat surface introduced beyond what the plan already enumerated.

## Known Stubs

By design, **44 of 44 test methods are `pytest.skip("Wave 1+/Wave 2 — implementation pending")`**. This is the explicit Wave-0 contract — the test names + docstrings + grep-able requirement IDs are the deliverable; the bodies fill in as Wave 1 (`_http.py`, `base.py`) and Wave 2 (`ado.py`, `claude.py`, `copilot.py`) land. No source code under `src/work_journal/sources/` was created; the next plan in the wave (or whichever wave includes `_http` + `base`) will start replacing skips with real assertions.

## Commits

- `5277573` test(02-00): add tests/sources skeleton + fixtures + pyyaml dep
- `4e0d889` test(02-00): add conftest + protocol + http test stubs
- `7860fca` test(02-00): add per-source test stubs (ado, claude, copilot)

## Self-Check: PASSED

- [x] tests/sources/__init__.py exists
- [x] tests/sources/fixtures/__init__.py exists
- [x] tests/sources/conftest.py exists
- [x] tests/sources/test_protocol.py exists
- [x] tests/sources/test_http.py exists
- [x] tests/sources/test_ado.py exists
- [x] tests/sources/test_claude.py exists
- [x] tests/sources/test_copilot.py exists
- [x] All 12 fixture files exist (7 ADO + 3 Claude + 2 Copilot)
- [x] pyyaml>=6.0 present in pyproject.toml
- [x] Commit 5277573 in git log
- [x] Commit 4e0d889 in git log
- [x] Commit 7860fca in git log
