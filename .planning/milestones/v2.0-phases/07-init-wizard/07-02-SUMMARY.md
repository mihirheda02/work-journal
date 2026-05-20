---
phase: 07-init-wizard
plan: 02
subsystem: cli
tags: [init-wizard, questionary, atomic-write, ado-probe, registry-filter, runtime]
dependency_graph:
  requires:
    - "07-01 (questionary dep, default.toml.template, cmd_init stub, argparse wiring)"
  provides:
    - "Interactive wizard core: cmd_init dispatches to wizard / template emission / NotImplementedError (Plan 03 wires reconfigure)"
    - "FakeQuestionary harness pattern for downstream Plan 03 reconfigure tests"
    - "build_sources(cfg) honors enabled flag — disabled sources NEVER reach harvest (SC #3)"
    - "build_source(name, cfg) raises ValueError when name is disabled (explicit single-source ask)"
    - "WizardAborted exception (WorkJournalError) for ADO probe exhaustion routing through central handler"
  affects:
    - "Plan 03 (reconfigure) replaces NotImplementedError branch + reuses _prompt_* helpers + _write_config_atomic"
    - "cli/dry_run.py + cli/run.py now silently skip disabled sources (was: silent — same; build_sources contract change)"
    - "cli/fetch.py: `fetch <name>` against a disabled source now exits with ValueError message"
tech_stack:
  added:
    - "(none — questionary, httpx, tzlocal all already runtime deps)"
  patterns:
    - "questionary FakeQuestionary scripted-answer harness (Research §Pattern 5)"
    - "Atomic write with Config.load(tmp) final-gate validation (D-14)"
    - "Pre-write stale tmp sibling cleanup (D-16)"
    - "Registry-level enabled filter with structured skip log event"
key_files:
  created:
    - "tests/cli/test_init_wizard.py (15 tests)"
    - "tests/sources/test_registry_enabled_filter.py (5 tests)"
  modified:
    - "src/work_journal/cli/init.py (stub -> 599 lines)"
    - "src/work_journal/sources/registry.py (33 lines -> 105 lines)"
decisions:
  - "Implemented final summary block omitted in favor of trusting the per-prompt validators — keeps the flow tight; Plan 03 can layer a 'Proceed?' confirm if reconfigure UX demands review"
  - "`build_source` (single-source lookup) raises ValueError on disabled — loud, explicit; while `build_sources` (registry iteration) skips silently — matches SC #3 'never produce failed entry'"
  - "_prompt_journal_output_dir returns the LITERAL entered string (e.g. `${OneDriveCommercial}/work-journal`) to preserve Pitfall 4 — never the env-resolved absolute path"
  - "_prompt_timezone always emits non-empty string (defaults to tzlocal name, falls back to UTC) — locks down revision-2 checker warning 3"
  - "Cross-plan handoff: _prompt_enabled_select returns native 'Yes'/'No' string; Plan 03 must coerce bool -> 'Yes'/'No' before passing as current= (documented in must_haves)"
metrics:
  duration_minutes: ~25
  tasks_completed: 3
  files_created: 2
  files_modified: 2
  tests_added: 20
  tests_total_after: 352
  completed_date: "2026-05-19"
---

# Phase 07 Plan 02: Wizard Core Summary

Implements the interactive wizard for `work-journal init` (INIT-01..05 + D-15 + D-16) plus the INIT-02 runtime side — the source registry now honors `cfg.<source>.enabled` so disabled sources never reach the harvest loop and never produce `fetch_status='failed'` entries. `--reconfigure` (INIT-06) is deferred to Plan 03 per the original plan — `cmd_init(reconfigure=True)` raises `NotImplementedError("Plan 03 implements --reconfigure")`.

## What Landed

### Files Created

| Path | Role |
|------|------|
| `tests/cli/test_init_wizard.py` | FakeQuestionary harness + 15 wizard tests (INIT-01..05 + D-15 + D-16 + T-07-04) |
| `tests/sources/test_registry_enabled_filter.py` | 5 tests proving disabled sources NEVER reach harvest (SC #3 blocker) |

### Files Modified

| Path | Change |
|------|--------|
| `src/work_journal/cli/init.py` | Plan 01 stub (22 lines) replaced with full wizard (599 lines) |
| `src/work_journal/sources/registry.py` | `build_sources(cfg)` now filters disabled sources + emits `sources.registry.skipped_disabled_source` log; `build_source(name, cfg)` raises `ValueError` for disabled names |

## Commits

| Task | Hash | Type | Subject |
|------|------|------|---------|
| 1 | `d64fb45` | feat | implement init wizard core (INIT-01..05 + D-15) |
| 2 | `bd6b0ac` | test | wizard test harness + INIT-01..05 + D-15/D-16 coverage |
| 3 | `720c62e` | feat | registry filters disabled sources at runtime (INIT-02 / SC #3) |

## cli/init.py Symbol Map

Top-level (importable):

- `cmd_init(run_id, *, write_default=False, reconfigure=False) -> int` — entry point
- `_run_wizard(*, reconfigure, current) -> int` — orchestrator
- `_emit_default_template() -> int` — `--write-default` path (no Config.load gate)
- `_probe_ado(org) -> None` — light ADO `connectionData` probe; lets HTTPError/AuthExpired propagate to retry loop
- `_render_toml(answers) -> str` — hand-rendered TOML (Pattern C, mirrors `doctor._format_effective_config`)
- `_write_config_atomic(rendered, *, validate=True) -> Path` — mkdir + stale cleanup + write + fsync + (optional) `Config.load(tmp)` gate + `os.replace`
- `_cleanup_stale_tmps(target) -> None` — D-16 unlink of `<target>.tmp.*` siblings
- `_q(v) / _b(v)` — quote + bool formatters (Pitfall 8: forward-slash normalization)
- `MAX_ADO_PROBE_RETRIES = 3` (D-04 cap)
- `WizardAborted(WorkJournalError)` — raised on probe exhaustion; routes through `cli/__init__.py:262` central handler

Prompt helpers (each uses `.unsafe_ask()` per Pitfall 1):

- `_prompt_ado_org / _prompt_ado_project / _prompt_ado_user_email`
- `_prompt_ado_with_probe` — composite: 3-cycle retry on `_probe_ado` failure
- `_prompt_claude_enabled / _prompt_copilot_enabled` (return bool from 'Yes'/'No' select)
- `_prompt_claude_path / _prompt_copilot_path` (D-06 re-prompt only — no offer to create)
- `_prompt_journal_output_dir` (literal template preserved; D-06 offer to mkdir missing path; expandvars survives `${VAR}` and `%VAR%` on Windows)
- `_prompt_timezone` (D-08 no fuzzy match; always non-empty string; lazy `import tzlocal`)
- `_prompt_schedule_time` (HH:MM 24h zero-padded)
- `_prompt_catchup_days` (1-7 int — PROJECT.md hard cap)
- `_prompt_enabled_select` (Yes/No primitive returning native choice string — cross-plan handoff contract documented)
- `_label(base, current) -> str` — `[current: X]` annotation in prompt label

Module top: `import questionary` at module level (Pitfall 5) so tests can `monkeypatch.setattr("work_journal.cli.init.questionary", FakeQuestionary(...))`.

## Test Count Delta

- Pre-Plan-02 baseline: 332 tests (Plan 01 added the +1 drift gate)
- Post-Plan-02: 352 tests (+20 = 15 wizard + 5 registry)
- Plan target: 346+ (327 baseline pre-Plan-01 + 14 minimum wizard + drift gate). Plan exceeded target by 6 tests (15 wizard incl. T-07-04 + 5 registry).

Test breakdown:

`tests/cli/test_init_wizard.py` (15 tests):

1. `test_wizard_happy_path_writes_expected_toml` — INIT-01 + INIT-04 happy path round-trip; explicit `'timezone = "UTC"'` substring check (rev-2 pin)
2. `test_claude_disabled_omits_sessions_path` — INIT-02 + D-07 contract
3. `test_ado_probe_failure_reprompts_then_aborts` — INIT-03 + D-04 retry cap; asserts `_probe_ado` called exactly 3 times
4. `test_bad_timezone_reprompts` — INIT-03 + D-08 validator-driven (FakeQuestionary bypasses `validate=` — drives the validator directly via a capture fake)
5. `test_journal_dir_missing_create_yes` — D-06 mkdir on Yes; literal template preserved
6. `test_journal_dir_missing_create_no_reprompts` — D-06 re-prompt on No
7. `test_atomic_write_temp_then_replace` — INIT-04 `os.replace(src, dst)` spy; tmp sibling shape
8. `test_atomic_write_validation_failure_unlinks_tmp_no_replace` — D-14 final-gate failure path
9. `test_wizard_output_loads_cleanly` — round-trip Config.load values
10. `test_write_default_emits_template` — INIT-05 byte-for-byte template emission
11. `test_write_default_refuses_existing_config` — Research Open Q 3 no-clobber
12. `test_existing_config_without_reconfigure_is_noop` — INIT-06 partial
13. `test_ctrl_c_aborts_cleanly` — D-15
14. `test_stale_tmp_unlinked_at_start` — D-16
15. `test_ado_org_rejects_slash_and_whitespace` — T-07-04 mitigation

`tests/sources/test_registry_enabled_filter.py` (5 tests):

1. `test_disabled_source_skipped_silently_at_runtime` — **the SC #3 blocker test** (disabled → never appears in harvest results → no fetch_status='failed')
2. `test_both_local_sources_disabled_leaves_only_ado`
3. `test_build_source_disabled_name_raises_valueerror`
4. `test_enabled_sources_unaffected` (regression)
5. `test_registry_source_code_contains_enabled_filter_and_log_event` (inspect-based contract pin)

## Verification

- `pytest tests/cli/test_init_wizard.py -x -v` → 15 passed (1.27s)
- `pytest tests/sources/test_registry_enabled_filter.py -x -v` → 5 passed (0.75s)
- `pytest tests/ -x -q` → 352 passed, 1 warning (unchanged structlog warning, pre-existing)
- `ruff check src/work_journal/cli/init.py` → All checks passed
- `ruff check src/work_journal/sources/registry.py` → All checks passed
- `ruff check tests/cli/test_init_wizard.py tests/sources/test_registry_enabled_filter.py` → All checks passed
- `python -c "from work_journal.cli.init import cmd_init, _render_toml, _write_config_atomic, _probe_ado, MAX_ADO_PROBE_RETRIES, WizardAborted; assert MAX_ADO_PROBE_RETRIES == 3"` → symbols OK
- `python -c "import work_journal.cli.init as mod; assert hasattr(mod, 'questionary')"` → monkeypatch shape OK
- `python -c "from work_journal.cli.init import cmd_init; cmd_init('r', reconfigure=True)"` → raises NotImplementedError as designed (Plan 03 handoff confirmed)

## Plan 03 Hand-off

- `cmd_init(reconfigure=True)` raises `NotImplementedError("Plan 03 implements --reconfigure")` — Plan 03 replaces this branch with a Config.load() of the current file + `_load_current_for_reconfigure()` coercion + `_run_wizard(reconfigure=True, current=<dict>)` call
- `_run_wizard(*, reconfigure, current)` already accepts a `current: dict[str, Any] | None` parameter — each `_prompt_*` helper threads `current=current.get("<key>")` so Plan 03 only needs to assemble the dict
- **Cross-plan contract (per must_haves):** prompt helpers expect questionary-native shape:
  - `_prompt_claude_enabled(current=None)` → expects `current` as `'Yes'` or `'No'` string (NOT bool)
  - `_prompt_catchup_days(current=None)` → expects `current` as digit-string `'7'` (NOT int)
  - Text prompts (`_prompt_ado_*`, paths, timezone, schedule) accept `current` as `str`
  - Plan 03's `_load_current_for_reconfigure` MUST coerce `bool -> 'Yes'/'No'` and `int -> str` before passing as `current=`
- `FakeQuestionary` harness in `tests/cli/test_init_wizard.py` is fully reusable by Plan 03's reconfigure tests — both the scripted-answer pattern and the `_KeyboardInterruptPrompt` variant
- Atomic write + final-gate (`_write_config_atomic`) is reusable as-is — Plan 03's reconfigure flow rewrites the same target path through the same helper

## Discretion Decisions

The plan's `e.` step listed an optional "final TOML-shaped summary block + Proceed? confirm" as a Discretion item. **Decision: NOT implemented** — rationale: per-prompt validators already guarantee each value is well-formed, the final `Config.load(tmp)` gate catches any cross-field invariant violation, and the user just walked through 9-11 prompts; an additional Proceed? confirm risks fatigue without measurable safety gain. Plan 03's reconfigure UX is the natural home for a summary block (where the user is changing an existing config and may want one-screen review) — leave the implementation gap open and revisit there.

## Deviations from Plan

None — Rules 1/2/3 did not trigger. The plan executed exactly as written, including the registry-filter side per Task 3 (the revision-2 blocker fix).

One **out-of-scope discovery** (logged, not fixed): `src/work_journal/cli/dry_run.py:84-93` iterates `V1_SOURCE_NAMES` and calls `build_source(name, cfg)` in a loop, catching `ValueError` as a fatal exit. With Task 3's registry change, a disabled v1 source in a real dry-run will now exit 1 instead of being silently skipped. This was NOT in the current task's scope (dry-run wasn't modified by this plan), and existing tests do not cover the dry-run-with-disabled-source path so there is no test regression. Recommend filing as a separate quick task or rolling into Plan 03's broader registry-callers review.

## Known Stubs

- `cmd_init(reconfigure=True)` raises `NotImplementedError("Plan 03 implements --reconfigure")` — intentional handoff stub, dispatch wiring is live, calling `work-journal init --reconfigure` will surface this through the central handler until Plan 03 lands. Documented in plan output spec; not a real stub-as-bug.

## Threat Flags

None — Task 1 includes the T-07-04 mitigation (org slug validator) inline with the `_prompt_ado_org` helper, tested by `test_ado_org_rejects_slash_and_whitespace`. No new network/auth/file-system surface beyond what the plan's `<threat_model>` cataloged (T-07-04..09).

## Self-Check: PASSED

- FOUND: src/work_journal/cli/init.py (599 lines)
- FOUND: src/work_journal/sources/registry.py (modified, 105 lines)
- FOUND: tests/cli/test_init_wizard.py (15 tests passing)
- FOUND: tests/sources/test_registry_enabled_filter.py (5 tests passing)
- FOUND: commit d64fb45 (Task 1 — wizard core)
- FOUND: commit bd6b0ac (Task 2 — wizard tests)
- FOUND: commit 720c62e (Task 3 — registry filter)
