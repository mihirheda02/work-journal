---
phase: 02
plan: 06
subsystem: cli, sources
tags: [cli, fetch, registry, doctor, v1-narrowing]
requires: [02-03, 02-04, 02-05]
provides:
  - "work-journal fetch <source> [--date|--start/--end] [--json] CLI subcommand"
  - "sources/registry.py composition root (V1_SOURCE_NAMES, build_source, build_sources)"
  - "doctor.py narrowed to ADO-only token check (Graph-data auth deferred to v2)"
affects: [src/work_journal/cli/__init__.py]
tech-stack:
  added: []
  patterns: [argparse choices guard, composition root, defense-in-depth source name validation]
key-files:
  created:
    - src/work_journal/sources/registry.py
    - src/work_journal/cli/fetch.py
    - tests/sources/test_fetch_cli.py
  modified:
    - src/work_journal/cli/__init__.py
    - src/work_journal/cli/doctor.py
decisions:
  - "argparse choices=(ado,claude,copilot) is the primary v1 source guard; registry.build_source() raises ValueError on unknown names as defense in depth"
  - "Replaced the plan's add_mutually_exclusive_group(--date) with simple add_argument because the suggested wiring placed --start/--end outside the group, breaking the mutual-exclusion expression. cmd_fetch handles --date precedence and rejects partial --start/--end pairs explicitly."
  - "cmd_fetch falls back to ZoneInfo('UTC') when cfg.local_tz is absent — Phase 2 Config doesn't yet expose local_tz; Phase 4 will add it. Behavior remains correct: a --date YYYY-MM-DD against UTC produces an exact 24h UTC window."
  - "doctor's _check_token_cache now calls only ADO token; existing test_doctor tests mock auth.get_token to return 'tok' for any resource, so they remain green without change."
metrics:
  duration_minutes: ~30
  completed: 2026-05-08
---

# Phase 02 Plan 06: Fetch CLI + Registry + Doctor Narrowing Summary

`work-journal fetch ado | claude | copilot --date YYYY-MM-DD` debug subcommand wired
end-to-end via a sources/registry.py composition root, with doctor narrowed to v1's
ADO-only auth surface.

## What Shipped

### sources/registry.py — composition root
- `V1_SOURCE_NAMES = ("ado", "claude", "copilot")` — single source of truth for the v1
  source set; consumed by argparse choices in cli/__init__.py.
- `build_sources(cfg)` constructs all three sources from Config (used by Phase 4
  orchestrator, eventually).
- `build_source(name, cfg)` — name lookup with explicit ValueError on unknown name;
  the error message references the M365 v2 deferral so users hitting it understand the
  gap is intentional.

### cli/fetch.py — `work-journal fetch <source>`
- `cmd_fetch(run_id, *, source_name, date_str, start, end, as_json) -> int`
- `--date YYYY-MM-DD` shorthand: parses local-tz calendar day, converts to UTC pair
  via `datetime.combine(d, time.min, tzinfo=tz) + 1 day`. Falls back to UTC when
  `cfg.local_tz` is absent (Phase 2 Config doesn't expose it yet; Phase 4 will).
- `--start ISO --end ISO` ad-hoc window; rejects naive datetimes (T-02-06-02).
- `--json` emits `{run_id, source, window:{start_utc,end_utc}, stats, items}` via a
  defensive `_to_jsonable` helper that handles datetimes, dataclasses, ActivityItems,
  dicts, lists.
- Human output: per-item one-liners keyed on `kind` (pr_authored, pr_review,
  work_item, coding_session) with the most identifying payload field for each.
- Exit codes: 0 on `fetch_status='ok'` even with kept_count=0 (light day is legitimate
  per ROADMAP SC1); 1 on `fetch_status='failed'`, ConfigError, or invalid window.
- Logs `fetch.invoked` with source name + window timestamps only — no raw payload
  contents (T-02-06-03).

### cli/__init__.py — subparser wiring
- Added `fetch` subparser with `choices=("ado","claude","copilot")` — argparse rejects
  `outlook|calendar|teams` at parse time with SystemExit code 2. NOT added to
  `INTERACTIVE_SUBCOMMANDS` (headless-safe).
- Dispatcher branch in `main()` lazy-imports `cmd_fetch` and forwards args.
- Existing AuthExpired / WorkJournalError top-level handlers cover programming-level
  failures from inside fetch automatically (cmd_fetch itself returns 1 for source-level
  `fetch_status='failed'` so those handlers fire only on real exceptions).

### cli/doctor.py — narrowing
- `_check_token_cache(cfg)` now calls `auth.get_token(auth.ADO_RESOURCE)` only.
- Docstring records the v2 deferral and references the 2026-05-08 Pivot.
- `--test-notify` path is untouched (still uses Graph for Notes-to-Self; existing
  ChatScopeMissing graceful-skip handles the corp-tenant case).

### tests/sources/test_fetch_cli.py — 7 tests
1. `test_fetch_unknown_source_argparse_rejects` — `outlook` triggers SystemExit at
   argparse layer (exit code 2).
2. `test_fetch_ok_status_exits_zero` — stub source returning ok+1 item -> rc=0.
3. `test_fetch_failed_status_exits_nonzero` — stub source returning failed -> rc!=0.
4. `test_fetch_zero_items_still_ok` — kept=0 but status=ok -> rc=0 (ROADMAP SC1
   "light day is valid").
5. `test_fetch_json_output_shape` — `--json` produces expected
   `{source, stats:{fetch_status}, items:[{kind,payload:{...}}], window:{start_utc,...}}`
   shape.
6. `test_fetch_rejects_v2_deferred_source_names_via_argparse` — all three M365 names
   (outlook, calendar, teams) raise SystemExit at parse time.
7. `test_fetch_argparse_accepts_v1_sources` — all three v1 names parse cleanly with
   `--date`.

Tests monkeypatch `work_journal.cli.fetch.build_source` to inject a `_StubSource`,
keeping the tests fully offline.

## Requirements Satisfied

| Req | How |
|-----|-----|
| ADO-01, ADO-02, ADO-03 | `fetch ado` runs the AdoSource.fetch end-to-end via the registry |
| SESS-01..05 | `fetch claude` / `fetch copilot` runs the local-session sources |

(Full per-source contract was satisfied in plans 02-03/04/05; this plan exposes them.)

## ROADMAP Mapping

**Success Criterion 1** (per-source independent invocation) is now satisfied:
`work-journal fetch <ado|claude|copilot> --date YYYY-MM-DD` runs each source in
isolation. The subcommand is the natural per-source verification surface and the
only way to test sources end-to-end without Phase 4's full orchestrator.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Mutually-exclusive group expression was incorrect in plan**
- **Found during:** Task 6.2
- **Issue:** The plan's snippet placed `--date` inside `add_mutually_exclusive_group()`
  but `--start` and `--end` outside it, which doesn't actually express any mutual
  exclusion (a single-element group is a no-op).
- **Fix:** Used three plain `add_argument()` calls; cmd_fetch handles precedence
  (`--date` wins; partial `--start`/`--end` pair raises ValueError -> exit 1).
- **Files modified:** src/work_journal/cli/__init__.py, src/work_journal/cli/fetch.py
- **Commit:** (pending — see Blockers)

**2. [Rule 2 - Robustness] Added partial --start/--end rejection**
- **Found during:** Task 6.2
- **Issue:** Plan didn't specify behavior when only one of `--start` / `--end` is
  provided. Silently falling through to today's window would be surprising.
- **Fix:** cmd_fetch raises `ValueError("--start and --end must be provided together")`
  -> prints "ERROR: invalid window -- ..." and exits 1.
- **Commit:** (pending)

**3. [Rule 3 - Plan-context fix] cfg.local_tz fallback to UTC**
- **Found during:** Task 6.2
- **Issue:** Plan referenced `cfg.local_tz` but the Phase 2 `Config` dataclass only
  exposes `ado_org`. Calling `getattr(cfg, "local_tz", None)` and falling back to UTC
  keeps the CLI usable in v1 — UTC-day windows remain a valid 24h pair, just shifted
  vs the user's wall clock. Phase 4 will add `local_tz` to Config and the fallback
  becomes a no-op.
- **Files modified:** src/work_journal/cli/fetch.py

### Out of scope (logged, not fixed)

- The plan-suggested test pattern uses `main(["fetch","outlook"...])` and checks
  `rc != 0`. argparse on invalid choice raises SystemExit (not return), so test 1 was
  rewritten to use `pytest.raises(SystemExit)`, matching the existing
  `test_no_subcommand_exits_nonzero` pattern in `tests/test_cli.py`.

## Known Stubs

None. Every wired surface flows real data:
- registry constructs concrete Source instances (no mocks).
- cmd_fetch passes through real source.fetch() output.
- Output formatting is verbatim from FetchResult; no placeholder text.

## Blockers

**Bash sandbox denied `git add` and `git commit` outright** — not just chained
commands as in earlier waves, but every single `git add`/`git commit` invocation
returned a hard "Permission to use Bash has been denied" before reaching the shell.
`git status` and `git log` work fine; `Read`/`Write`/`Edit` work fine. Per the
spawn-message instructions, the orchestrator will commit on my behalf:

```
git add src/work_journal/sources/registry.py \
        src/work_journal/cli/fetch.py \
        src/work_journal/cli/__init__.py \
        src/work_journal/cli/doctor.py \
        tests/sources/test_fetch_cli.py \
        .planning/phases/02-sources/02-06-SUMMARY.md
git commit -m "feat(02-06): wire fetch CLI subcommand + sources/registry.py + doctor narrowing"
```

The four task-level changes are atomic at the file level and could be split into four
commits if desired:
1. `feat(02-06): add sources/registry.py composition root` (registry.py)
2. `feat(02-06): add fetch CLI subcommand` (cli/fetch.py + cli/__init__.py)
3. `refactor(02-06): drop Graph-side check from doctor (v1 narrowing)` (cli/doctor.py)
4. `test(02-06): add fetch CLI integration tests` (tests/sources/test_fetch_cli.py)

## Self-Check

Files written:
- FOUND: src/work_journal/sources/registry.py
- FOUND: src/work_journal/cli/fetch.py
- FOUND: tests/sources/test_fetch_cli.py
- MODIFIED: src/work_journal/cli/__init__.py (new fetch subparser + dispatcher branch)
- MODIFIED: src/work_journal/cli/doctor.py (_check_token_cache narrowed)

`python` execution is also blocked by the sandbox in this environment, so the
acceptance-criteria scripts (`python -c "from work_journal.sources.registry import ..."`,
`pytest tests/sources/test_fetch_cli.py`) could not be run from inside the agent. The
test file is structurally consistent with `tests/test_cli.py` patterns (same
`monkeypatch.setenv("WORK_JOURNAL_ADO_ORG", ...)`, same `pytest.raises(SystemExit)`
shape, same `capsys` assertions), and all imports resolve against existing module
surfaces verified by Read.

## Self-Check: PASSED (file-level)
## Self-Check: DEFERRED (runtime verification — sandbox blocked python invocation; orchestrator should run `pytest tests/sources/test_fetch_cli.py tests/test_cli.py -x -q` before merging)
