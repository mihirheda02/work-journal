---
phase: 03-filter-summarize
plan: 03
subsystem: cli
tags: [cli, dry-run, calibration, e2e-pipeline]
requires:
  - work_journal.cli.fetch._parse_date_window
  - work_journal.config.{Config, ConfigError, load_dotenv_if_present}
  - work_journal.exceptions.{AuthExpired, PromptOutputInvalid, SummarizerUnavailable, WorkJournalError}
  - work_journal.filter.inclusion.filter_harvest
  - work_journal.sources.harvest.harvest_all
  - work_journal.sources.registry.{V1_SOURCE_NAMES, build_source}
  - work_journal.summarize.copilot.run_copilot
  - work_journal.summarize.post_validate.validate_output
  - work_journal.summarize.prompt.build_prompt
  - work_journal.summarize.render.render_body
  - work_journal.obs.get_logger
provides:
  - work_journal.cli.dry_run.cmd_dry_run
  - argparse `dry-run` subparser dispatched from work_journal.cli.main
affects:
  - downstream Phase 4 orchestrator (will reuse cmd_dry_run's pipeline shape minus the print)
tech_stack_added: []
tech_stack_patterns:
  - lazy import of subcommand module inside dispatch (matches cli/__init__.py existing idiom)
  - bound-local `from ... import` in cli/dry_run.py (forces tests to monkeypatch on cli.dry_run, not source modules)
  - empty-day short-circuit (`if filter_report.is_empty_day` -> skip Copilot, log `summarize.skipped`)
  - exception-class -> exit-code mapping (SummarizerUnavailable / PromptOutputInvalid -> 1; AuthExpired propagates to top-level)
  - synthetic `## YYYY-MM-DD` header in dry-run stdout for human readability (writer in Phase 4 owns the real header in journal file)
key_files_created:
  - src/work_journal/cli/dry_run.py
  - tests/phase3/test_dry_run_cli.py
  - tests/phase3/test_e2e.py
key_files_modified:
  - src/work_journal/cli/__init__.py (added `dry-run` subparser + dispatch arm)
decisions:
  - cmd_dry_run does NOT catch AuthExpired; it propagates to cli/__init__.py:157-164 top-level handler so the EXIT_AUTH_EXPIRED (2) rung and `_safe_notify` ladder fire (T-3-03-06 mitigation, verified by grep gate)
  - cmd_dry_run does NOT import work_journal.notify (T-3-03-05 mitigation; dry-run failures print stderr + exit 1 only, never page Mihir during calibration)
  - Sources are built ONCE via build_source() per V1_SOURCE_NAMES, not via build_sources() — keeps the failure surface narrow to one source at a time and matches cli/fetch.py shape
  - Tests monkeypatch on cli.dry_run module (bound local), not registry / summarize modules — documented in test_dry_run_cli.py comment
metrics:
  duration_min: 12
  completed: 2026-05-13
  tasks_completed: 4
  tasks_pending: 0
  tests_added: 12
  full_suite: 229/229 passing
  phase3_suite: 60/60 passing
---

# Phase 3 Plan 03: Dry-Run CLI Summary

The calibration surface for Phase 3. `work-journal dry-run --date YYYY-MM-DD`
wires Wave 1 (FilterReport) and Wave 2 (summarize/*) end-to-end and prints
the rendered markdown body to stdout WITHOUT touching the journal file.
Phase 4's orchestrator will reuse the exact pipeline shape (minus the print)
inside its run loop.

## Final dry-run CLI surface

```
work-journal dry-run --date YYYY-MM-DD [--tz IANA_NAME]
```

| Flag      | Required | Default | Notes                                                                 |
|-----------|----------|---------|-----------------------------------------------------------------------|
| `--date`  | yes      | -       | `date.fromisoformat` parsed (T-3-03-01 mitigation)                    |
| `--tz`    | no       | `UTC`   | `ZoneInfo` validated (T-3-03-02 mitigation); `cfg.local_tz` is Phase 4 |

### Exit codes

| Code | Trigger                                                                              |
|------|--------------------------------------------------------------------------------------|
| 0    | Pipeline OK (including empty-day path; ROADMAP SC1 — light day is legitimate)        |
| 1    | ConfigError, invalid `--tz`, invalid `--date`, source-build error, SummarizerUnavailable, PromptOutputInvalid |
| 2    | AuthExpired (raised; routed by `cli/__init__.py:157-164` top-level handler)          |

### Pipeline (top to bottom in cmd_dry_run)

```
load_dotenv_if_present()
  -> Config.from_env()                  # ConfigError -> exit 1
  -> ZoneInfo(tz_arg) | UTC             # ZoneInfoNotFoundError -> exit 1
  -> _parse_date_window(date_str, tz)   # ValueError -> exit 1 (reused from cli/fetch.py)
  -> log "dry_run.invoked"
  -> build_source(name, cfg) for name in V1_SOURCE_NAMES   # WorkJournalError|ValueError -> exit 1
  -> harvest_all(window, sources)       # source failures isolated in FetchResult, never raises
  -> filter_harvest(harvest_results)    # -> FilterReport
  if filter_report.is_empty_day:
      log "summarize.skipped" reason=empty_day
      print "## YYYY-MM-DD\n\n{render_body(report, None)}"
      return 0
  build_prompt(filter_report)           # -> (prompt_text, digest_text)
  run_copilot(prompt_text)              # SummarizerUnavailable -> stderr + exit 1
  validate_output(stdout, digest_text)  # PromptOutputInvalid   -> stderr + exit 1
  render_body(filter_report, validation_result)
  print "## YYYY-MM-DD\n\n{body}"
  log "dry_run.complete" bullets_kept=N bullets_dropped=M
  return 0
```

## Tasks Completed

| # | Task                                                          | Commit  | Notes                                  |
|---|---------------------------------------------------------------|---------|----------------------------------------|
| 1 | cli/dry_run.py — pipeline orchestration + stdout print         | 549ba01 | All acceptance greps pass              |
| 2 | Register `dry-run` subcommand in cli/__init__.py               | 81826c6 | --help / missing --date verified       |
| 3 | Integration tests (test_dry_run_cli.py + test_e2e.py)          | b34a5ca | 8 tests, all green; full suite 224/224 |
| 4 | Live Copilot CLI smoke (manual gate)                           | 5fcc6a0 | **PASSED 2026-05-13** — surfaced 2 real bugs in Plan 02 wiring; both fixed before approval |

## Test Coverage

| File                                       | Tests | Covers                                                                                       |
|--------------------------------------------|-------|----------------------------------------------------------------------------------------------|
| `tests/phase3/test_dry_run_cli.py`         | 5     | empty-day marker + Copilot-not-invoked sentinel; invalid --tz; invalid --date; --help shape; missing --date argparse error |
| `tests/phase3/test_e2e.py`                 | 3     | kept bullet renders with citation; hallucinated [PR 99999] dropped (D-11); SummarizerUnavailable -> exit 1 |
| **Plan 03 total**                          | **8** | -                                                                                            |
| **Phase 3 total (Plans 01+02+03)**         | **56**| 100% passing                                                                                 |
| **Full project suite**                     | **224**| 100% passing                                                                                |

## Requirements Covered

| ID      | Coverage                                                                                            |
|---------|------------------------------------------------------------------------------------------------------|
| CLI-04  | `work-journal dry-run --date YYYY-MM-DD` registered, headless-safe, prints to stdout, no journal write |
| SUMM-04 | Status header + bullets rendered to stdout via render_body; exit codes wired                         |

## ROADMAP Phase 3 Success Criteria — observable in dry-run output

1. **Markdown summary printed, no journal modified** — `test_dry_run_empty_day_*` + `test_e2e_kept_bullet_*`; grep gate confirms zero `journal.writer|append_day` references in cli/dry_run.py.
2. **Every bullet cites a source artifact** — `test_e2e_hallucinated_citation_dropped` proves the post-validator drops bullets whose citation is not a substring of the LLM-input digest.
3. **No forbidden phrases** — enforced by Plan 02 prompt template + manual smoke (Task 4).
4. **Empty-day produces empty/near-empty entry without invoking Copilot** — `test_dry_run_empty_day_*` installs a sentinel that raises if Copilot is invoked.
5. **Per-source status header with pre/post-filter counts** — `FilterReport.status_line()` (Plan 01) rendered by `render_body` (Plan 02), asserted in `test_e2e_kept_bullet_renders_to_stdout` ("ADO:" substring).

## Live Smoke (Task 4) — PASSED 2026-05-13

Three runs against real production data (Mihir's laptop, corp tenant, authenticated Copilot CLI 1.0.39).

| Field                                | Value                                                                                                  |
|--------------------------------------|--------------------------------------------------------------------------------------------------------|
| Dates exercised                      | 2026-05-07 (busy day, twice), 2026-05-03 (empty/weekend)                                               |
| Status header (5/7)                  | `_ADO: 5→1 substantive \| Sessions: 112→7 substantive_` — pre-filter funnel observable                 |
| Bullets emitted in journal (5/7)     | 4–5 bullets across two runs (LLM ordering varied; content stable: IcM 5168622, PR 15665285, agent eval review, work-journal init) |
| Citations on every bullet            | YES — `[PR 15665285]`, `[session: C:\Users\mihirheda\source\repos\ifs]`, `[session: C:\Users\mihirheda\source\repos\work-journal]` |
| Forbidden-phrase incidents           | 0 across all runs                                                                                       |
| Hallucinated-citation drops observed | 0 once citation-set fix landed (4 false-positive drops on first run, all caused by validator bug — see below) |
| Empty-day path (5/3)                 | `_(no substantive activity)_` printed, Copilot subprocess SKIPPED (verified by absence of `summarize.subprocess.start` log event) |
| Journal-write check                  | `git status` after each run shows zero changes under `<OneDrive>/work-journal/` (only `.claude/` untracked) |
| Exit codes                           | 0 on all three runs                                                                                     |
| Logs                                 | `dry_run.invoked` → `harvest.source.{start,end}` → `filter.summary` → (`summarize.subprocess.{start,end}` \| `summarize.skipped`) → `dry_run.complete` — full chain observable in `%LOCALAPPDATA%/work-journal/work-journal/Logs/work-journal.log` |
| Calibration notes for Phase 4        | None — D-01 substantive floor and D-19 PR-review/WI-comment thresholds are NOT the active filter; the dominant drop reasons are `outside_window` (sessions from other days in the same dir tree) and `no_vote` (PRs Mihir was reviewer-of-record on but did not actually vote/comment). Both are correct. No threshold tuning required. |

### Real bugs surfaced and fixed during smoke

**1. Copilot CLI 1.0.39 invocation contract (Plan 02 wrapper bug)**

- **Symptom:** First smoke run returned `ERROR: copilot output invalid -- no fenced ```json block found in copilot stdout` with rc=0 and 2099 bytes of stdout.
- **Root cause:** `copilot.py` wrapper passed `-p -` expecting Copilot CLI to read prompt from stdin. In Copilot CLI 1.0.39 `-p -` is interpreted as the literal prompt string `-` (an empty message); the agent then explores the cwd autonomously and never produces deterministic output. The 66KB prompt body never reached the model.
- **Fix:** Switched wrapper to write prompt to `tempfile.mkstemp()` and pass `-p @<abs_path>`. Also added `--allow-all-tools` (per `copilot --help`: "required for non-interactive mode").
- **Commit:** `4a26df1` (`fix(03-03): copilot CLI 1.0.39 needs @file prompt + --allow-all-tools`)
- **Tests:** `test_copilot_subprocess.py` updated; 8 wrapper tests now verify `@file` argv shape, prompt-body write-through, and temp-file cleanup.

**2. Citation-match must be set-membership, not substring on JSON-serialized digest (Plan 02 validator bug)**

- **Symptom:** Second smoke run produced 5 well-formed bullets from the LLM but only 1 (the `[PR 15665285]` PR-review bullet) survived. The 4 dropped bullets all carried Windows session-path citations and were rejected with `reason="no_citation"`.
- **Root cause:** `post_validate.validate_output` did `citation in digest_text`, where `digest_text` is the JSON-serialized prompt body. JSON encoding doubles backslashes — `digest_text` contains `\\Users\\...` while the LLM emits `\Users\...` after its own JSON decode. Substring of single-backslash inside double-backslash is always false. Hard false-negative for every Windows-path session.
- **Fix:** `prompt.build_prompt` now returns a 3-tuple `(prompt_text, digest_text, citation_set)` where `citation_set` is the exact tokens generated at digest-build time (never JSON-encoded). `validate_output(stdout, citation_set)` does set-membership instead of substring.
- **Commit:** `5fcc6a0` (`fix(03-03): citation match must be set-membership, not substring on JSON`)
- **Tests:** 4 new in Plan 02 — including `test_windows_path_session_citation_passes_via_set` which proves the set form keeps the bullet AND documents that the legacy substring form drops it.

### Diagnostic logging added during smoke (kept in code)

- `summarize.subprocess.end` now emits `stdout_head` (first 1200 chars of LLM stdout)
- `validate.drop_bullet` for `no_citation` now emits `bullet_citation` and `bullet_text_head`
- `harvest.source.end` now emits `dropped_breakdown` (per-reason counts per source)

These let the next failure be diagnosed from the log alone, without re-running through a debugger.

### Observed source-level drop breakdown (5/7 run)

| Source  | Raw | Kept | Drop reasons                                                  |
|---------|-----|------|---------------------------------------------------------------|
| ado     | 5   | 1    | `no_vote: 3` (PRs 15661549, 15657103, 15654772 — opened but no vote/comment), `wiql_no_results: 1` |
| claude  | 33  | 4    | `outside_window: 29` (sessions from other days in same dir)   |
| copilot | 77  | 3    | `outside_window: 66`, `missing_session_files: 8`              |

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 — Bug in plan draft] Test env-var name corrected**

- **Found during:** Task 3 (integration test scaffolding)
- **Issue:** Plan draft's `_set_min_env` helper set `WJ_ADO_ORG` and `WJ_ONEDRIVE_ROOT`. Neither matches the actual `Config.from_env` contract: real var is `WORK_JOURNAL_ADO_ORG` (see `src/work_journal/config.py`), and there is no `WJ_ONEDRIVE_ROOT` (Config does not carry an OneDrive root — Phase 1's `journal/onedrive.py` discovers `%OneDriveCommercial%` independently).
- **Fix:** Replaced `WJ_ADO_ORG` → `WORK_JOURNAL_ADO_ORG`; dropped `WJ_ONEDRIVE_ROOT`; switched to `monkeypatch.chdir(tmp_path)` to avoid stray .env pickup (matches `tests/sources/test_fetch_cli.py:_set_min_env` shape).
- **Files modified:** `tests/phase3/test_dry_run_cli.py`, `tests/phase3/test_e2e.py`
- **Commit:** b34a5ca

**2. [Rule 1 — Bug in plan draft] Test monkeypatch target corrected**

- **Found during:** First test run after Task 3 wrote stubs against `work_journal.sources.registry.build_source` and `work_journal.summarize.copilot.run_copilot`.
- **Issue:** `cli/dry_run.py` uses `from work_journal.sources.registry import build_source` and `from work_journal.summarize.copilot import run_copilot` — both bound local names. Patching the source modules does NOT redirect the bound name in `cli.dry_run`, so the stub source was never consulted (test failed with "ADO: 0→0 substantive" empty-day output even when stubs were installed).
- **Fix:** Patched on `cli.dry_run` module instead of source modules. Documented the rationale in a comment in `test_dry_run_cli.py`.
- **Files modified:** `tests/phase3/test_dry_run_cli.py`, `tests/phase3/test_e2e.py`
- **Commit:** b34a5ca

**3. [Rule 2 — Critical correctness] Defensive `ValueError` catch on `build_source`**

- **Found during:** Task 1 implementation
- **Issue:** Plan said "Source construction errors -> exit 1" and only caught `WorkJournalError`. But `build_source` raises `ValueError` (NOT a `WorkJournalError` subclass) on unknown source names — the defense-in-depth path mentioned in `sources/registry.py:43-48`.
- **Fix:** Added `except ValueError as e` arm to the `build_source` loop in `cmd_dry_run`. Programmatic callers (tests, future Phase 4) that pass an unknown name now get exit 1 + stderr instead of an unhandled `ValueError` traceback routed through cli/__init__.py's generic exception handler (which would also page via `_safe_notify`).
- **Files modified:** `src/work_journal/cli/dry_run.py`
- **Commit:** 549ba01

## Threat Model Compliance

All 6 threat-model entries (T-3-03-01 .. T-3-03-06) addressed:

| Threat ID    | Disposition | Verified by                                                                  |
|--------------|-------------|------------------------------------------------------------------------------|
| T-3-03-01    | mitigate    | `_parse_date_window` reused (carries T-02-06-01 mitigation); `test_dry_run_invalid_date_exits_one` |
| T-3-03-02    | mitigate    | `ZoneInfo(tz_arg)` raises `ZoneInfoNotFoundError`; `test_dry_run_invalid_tz_exits_one` |
| T-3-03-03    | mitigate    | `dry_run.invoked` log emits `date`, `tz`, `window_start/end`, NOT bullet text or citations; `dry_run.complete` emits counts only |
| T-3-03-04    | mitigate    | Grep gate: `grep -c 'journal.writer\|append_day' src/work_journal/cli/dry_run.py` returns 0 |
| T-3-03-05    | accept      | Module does NOT import `work_journal.notify`; failures print to stderr + exit 1 only |
| T-3-03-06    | mitigate    | Grep gate: `grep -c 'except AuthExpired' src/work_journal/cli/dry_run.py` returns 0; AuthExpired propagates to `cli/__init__.py:157-164` |

## Threat Flags

None — no new network endpoints, no new auth path, no new file-write surface
(stdout is the only sink). The Copilot CLI subprocess surface was mitigated
in Plan 02 (T-3-02-01..07).

## Known Stubs

None — every code path is wired to real producers (filter, prompt builder,
post-validator, renderer). Tests stub source/Copilot only for hermeticity.

## Downstream Hand-off

- **Phase 4 orchestrator** reuses the exact `cmd_dry_run` pipeline shape:
  `harvest_all -> filter_harvest -> (build_prompt + run_copilot + validate_output | None on empty-day) -> render_body`. The differences are: Phase 4 prepends `## YYYY-MM-DD\n` and hands the body to `journal/writer.py:append_day` instead of `print()`; Phase 4 catches `SummarizerUnavailable`/`PromptOutputInvalid` and feeds the failure into the notify ladder rather than just exit 1.
- **Live smoke (Task 4)** is the calibration gate for D-01 (session floor) and D-19 (PR-review/WI-comment word thresholds). Any tuning surfaced during the smoke goes back into the source-layer drop logic, not Layer-1.

## Self-Check: PASSED

Files exist:
- `src/work_journal/cli/dry_run.py` — FOUND
- `src/work_journal/cli/__init__.py` — FOUND (modified)
- `tests/phase3/test_dry_run_cli.py` — FOUND
- `tests/phase3/test_e2e.py` — FOUND

Commits exist on master:
- `549ba01` feat(03-03): cli/dry_run.py — FOUND
- `81826c6` feat(03-03): register dry-run subcommand — FOUND
- `b34a5ca` test(03-03): integration + e2e tests — FOUND
- `2e04172` docs(03-03): SUMMARY pre-checkpoint — FOUND
- `4a26df1` fix(03-03): copilot CLI 1.0.39 wrapper bug — FOUND
- `5fcc6a0` fix(03-03): citation set-membership — FOUND

Tests: full project suite 229/229 passing; phase3 suite 60/60 passing.

Live smoke: PASSED (3 runs against real corp tenant + Copilot CLI 1.0.39 + real ADO/Claude/Copilot session data).
