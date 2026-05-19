---
phase: 07-init-wizard
plan: 03
subsystem: cli
tags: [init-wizard, reconfigure, round-trip, e2e, init-06, d-09, d-10, d-11]
dependency_graph:
  requires:
    - "07-02 (wizard core, _run_wizard, _render_toml, _prompt_*, FakeQuestionary harness)"
  provides:
    - "`work-journal init --reconfigure` walks the 9-step wizard with current values pre-filled (D-09 + INIT-06)"
    - "D-10 inert sessions_path preservation when a source is flipped enabled=true -> false"
    - "Cross-plan coercion contract closed: pydantic-native types coerced to questionary-native shapes in _load_current_for_reconfigure (caller-side, not in prompt helpers)"
    - "ROADMAP SC #1 automated end-to-end: cmd_init happy-path -> cmd_doctor exits 0"
  affects:
    - "Phase 07 complete: all six INIT-* requirements now have automated test coverage"
tech_stack:
  added:
    - "(none — stdlib tomllib for raw TOML re-read; no new deps)"
  patterns:
    - "Caller-side type coercion at the pydantic/questionary boundary (keep prompt helpers single-purpose)"
    - "Optional kwarg with default=None to extend a renderer (_render_toml's inert_paths) without breaking the existing caller — Plan 02 regression-safe"
    - "RecordingFakeQuestionary that wraps the scripted-answer protocol and records (label, default) per prompt for D-09 annotation assertions"
    - "Per-boundary mocking for SC #1 E2E (auth.get_token, shutil.which, doctor.httpx.get, state.load) — no respx needed since httpx is module-attribute"
key_files:
  created: []
  modified:
    - "src/work_journal/cli/init.py (599 -> 730 lines; +131 lines for _load_current_for_reconfigure + render extension + reconfigure cmd_init branch + import tomllib)"
    - "tests/cli/test_init_wizard.py (586 -> 939 lines; +353 lines for 5 new tests + 2 helpers)"
decisions:
  - "Coerce pydantic-native types (bool, int, Path) into questionary-native shapes (str) INSIDE _load_current_for_reconfigure, NOT in the prompt helpers. Keeps prompt helpers single-purpose; bridges the boundary at the caller where the shape change actually originates."
  - "Re-read raw TOML via tomllib.loads to recover the LITERAL unresolved journal.output_dir template string (Pitfall 4); do not rely on cfg.journal.output_dir even though it is the raw string today — explicit re-read documents the contract."
  - "Extend _render_toml with optional inert_paths kwarg (default None). When None, the historical omit-on-disabled behavior is preserved exactly so Plan 02's test_claude_disabled_omits_sessions_path passes unchanged. When populated, the inert path is emitted in the rendered TOML even though enabled=false (D-10)."
  - "cmd_init reconfigure branch wraps both _load_current_for_reconfigure and _run_wizard in a KeyboardInterrupt guard mirroring the fresh-init branch — D-15 parity. _load_current_for_reconfigure does not do I/O beyond reading the existing config so a Ctrl-C at that phase is also clean (no draft file)."
  - "SC #1 E2E test uses monkeypatching at module attributes (auth.get_token, doctor_mod.httpx.get, doctor_mod.shutil.which) rather than respx — simpler and uses the same pattern already established in test_doctor_effective_config.py."
metrics:
  duration_minutes: ~30
  tasks_completed: 2
  files_created: 0
  files_modified: 2
  tests_added: 5
  tests_total_after: 357
  completed_date: "2026-05-19"
---

# Phase 07 Plan 03: Reconfigure + E2E Summary

Wave-3 capstone for the Phase 07 init wizard — lands the `--reconfigure` semantics (INIT-06 second half, D-09 pre-fill, D-10 inert-path preservation, D-11 always-validate) and the ROADMAP SC #1 end-to-end "init -> doctor green" automated smoke test. Plan 02's `cmd_init(reconfigure=True)` no longer raises `NotImplementedError` — it walks the same 9-step wizard with on-disk current values threaded through as both `[current: X]` annotations and questionary `default=` values.

## What Landed

### Files Modified

| Path | Change |
|------|--------|
| `src/work_journal/cli/init.py` | +131 lines: `_load_current_for_reconfigure()` helper (~80 lines), `_render_toml` signature extension (+ inert-path branch), `cmd_init` reconfigure branch implementation, `import tomllib`. Module docstring updated to drop the "Plan 03 NotImplementedError" stub note. |
| `tests/cli/test_init_wizard.py` | +353 lines: 5 new tests (`test_reconfigure_threads_bool_as_yes_no`, `test_reconfigure_pre_fills_current_values`, `test_reconfigure_flip_claude_enabled_preserves_inert_sessions_path`, `test_reconfigure_always_validates_kept_values`, `test_init_then_doctor_green`) + 2 helpers (`_RecordingFakeQuestionary`, `_write_seed_config`). |

### Files Created

None — Plan 03 extends existing artifacts from Plans 01 + 02.

## Commits

| Task | Hash      | Type   | Subject                                                                |
| ---- | --------- | ------ | ---------------------------------------------------------------------- |
| 1    | `5d25c5d` | feat   | implement --reconfigure branch + D-10 inert path preservation          |
| 2    | `d09fbc2` | test   | reconfigure pre-fill + D-10 inert + D-11 always-validate + SC#1 E2E    |

## cli/init.py Symbol Map (additions only)

- `_load_current_for_reconfigure() -> dict[str, Any]` — loads `Config.load()` (D-11 spirit: fails fast on corruption), re-reads raw TOML to recover the literal unresolved `journal.output_dir` template string (Pitfall 4), coerces pydantic-native types into questionary-native shapes (bool->"Yes"/"No", int->str, Path->str), returns a flat `current` dict with all 11 keys. Raises `WizardAborted` when `default_config_path()` does not exist.
- `_render_toml(answers, *, inert_paths=None) -> str` — new optional `inert_paths: dict[str, str | None] | None` kwarg. When populated AND a source is enabled=false, the prior `sessions_path` is emitted even though enabled=false (D-10). When None (fresh-init path), the historical omit-on-disabled behavior is preserved exactly.
- `_run_wizard` reconfigure branch — builds `inert_paths` from the `current` dict only for flipped/already-disabled sources, threads through `_render_toml(answers, inert_paths=inert_paths)`. No changes to the prompt-call sequence (Plan 02 already threaded `current` through every helper).
- `cmd_init(reconfigure=True)` — replaces `NotImplementedError` with `_load_current_for_reconfigure()` + `_run_wizard(reconfigure=True, current=current)`. Wrapped in `KeyboardInterrupt` guard mirroring the fresh-init branch (D-15 parity).

## Test Count Delta

- Pre-Plan-03 baseline: 352 tests
- Post-Plan-03: 357 tests (+5)
- Plan target: 18+ wizard tests (Plan 02's 15 + Plan 03's 3-4). Plan exceeded by adding the explicit revision-2 coercion-contract test (test_reconfigure_threads_bool_as_yes_no, addresses checker warning 2).

Plan 03 test breakdown (`tests/cli/test_init_wizard.py` additions):

1. `test_reconfigure_threads_bool_as_yes_no` — revision-2 cross-plan coercion contract (checker warning 2). Direct unit test of `_load_current_for_reconfigure` returning `"No"` (not `False`) for a disabled source, and `"7"` (not `7`) for catchup; then proves `_prompt_claude_enabled(current="No")` threads the string through questionary's `default=` unchanged.
2. `test_reconfigure_pre_fills_current_values` — INIT-06 + D-09: every prompt label contains `[current: X]` annotation and default= equals the on-disk value. Asserts at least 5 prompts with non-empty defaults and 5 labels with the annotation. Round-trips a hit-enter walk and confirms the written config still parses.
3. `test_reconfigure_flip_claude_enabled_preserves_inert_sessions_path` — D-10: flips claude.enabled true->false, asserts the rendered TOML contains `[claude] enabled = false` AND `sessions_path = "<prior path>"` (forward-slash normalized), and that `Config.load()` accepts the inert path (the pydantic model_validator only enforces the inverse direction).
4. `test_reconfigure_always_validates_kept_values` — D-11: replaces `_probe_ado` with a `MagicMock`, runs reconfigure with hit-enter answers, asserts `call_count >= 1` proving the ADO probe re-fires even when the org is unchanged. Also confirms `ZoneInfo(cfg.local_tz.key)` round-trips, proving the timezone validator ran.
5. `test_init_then_doctor_green` — ROADMAP SC #1: full E2E. Stage 1 runs `cmd_init` happy-path with `FakeQuestionary`. Stage 2 monkeypatches every external dep (`auth.get_token`, `shutil.which`, `doctor_mod.httpx.get`, `state.load`) at their boundaries. Stage 3 asserts `cmd_doctor("r2", test_notify=False, as_json=True) == 0`. No fallback to `Config.load()`-only assertion (checker warning 5 closed).

## INIT-* Requirements Test Coverage

| Req ID  | Description | Test |
|---------|-------------|------|
| INIT-01 | 9-prompt wizard sequence | `test_wizard_happy_path_writes_expected_toml` (Plan 02) |
| INIT-02 | Per-source enabled + sessions_path contract; disabled never reaches harvest | `test_claude_disabled_omits_sessions_path` (Plan 02) + `test_disabled_source_skipped_silently_at_runtime` (Plan 02 registry tests) |
| INIT-03 | Re-prompt on bad input (timezone, journal dir, ADO probe) | `test_bad_timezone_reprompts`, `test_journal_dir_missing_create_no_reprompts`, `test_ado_probe_failure_reprompts_then_aborts` (Plan 02) |
| INIT-04 | Atomic write (temp + replace + validation gate) | `test_atomic_write_temp_then_replace`, `test_atomic_write_validation_failure_unlinks_tmp_no_replace`, `test_wizard_output_loads_cleanly` (Plan 02) |
| INIT-05 | `--write-default` emits template; refuses overwrite; D-13 schema drift gate | `test_write_default_emits_template`, `test_write_default_refuses_existing_config` (Plan 02) + `test_init_template_schema_parity.py` (Plan 01) |
| INIT-06 | No-clobber default + `--reconfigure` pre-fill walk | `test_existing_config_without_reconfigure_is_noop` (Plan 02) + `test_reconfigure_pre_fills_current_values`, `test_reconfigure_flip_claude_enabled_preserves_inert_sessions_path`, `test_reconfigure_always_validates_kept_values`, `test_reconfigure_threads_bool_as_yes_no` (Plan 03) |

All 6 INIT requirements have automated test coverage.

## Decision Coverage

| Decision | Description | Test |
|----------|-------------|------|
| D-09 | `[current: X]` label + questionary default= | `test_reconfigure_pre_fills_current_values` (Plan 03) |
| D-10 | Flip-enabled inert preservation | `test_reconfigure_flip_claude_enabled_preserves_inert_sessions_path` (Plan 03) |
| D-11 | Always re-validate on reconfigure | `test_reconfigure_always_validates_kept_values` (Plan 03) |
| D-15 | Ctrl-C aborts cleanly | `test_ctrl_c_aborts_cleanly` (Plan 02) — reconfigure branch shares the same KeyboardInterrupt guard pattern by inspection |

## ROADMAP Success Criterion #1

`work-journal init` produces a config that immediately makes `work-journal doctor` green. Automated via `test_init_then_doctor_green` — full `cmd_init` + `cmd_doctor` round-trip with all external dependencies mocked at their boundaries. **Manual smoke gate still required at phase wrap** (see below).

## Verification

- `pytest tests/cli/test_init_wizard.py -x -v` → **20 passed** (Plan 02's 15 + Plan 03's 5)
- `pytest tests/ -x -q` → **357 passed, 1 warning** (unchanged pre-existing structlog warning)
- `ruff check src/work_journal/cli/init.py` → All checks passed
- `ruff check tests/cli/test_init_wizard.py` → All checks passed (2 minor issues auto-fixed: import ordering + `datetime.UTC` alias)
- Smoke test (Task 1 verify): inert-path emission honored in `_render_toml`; standard omit retained when `inert_paths=None`

## Manual Smoke Gate (Phase Wrap)

The automated E2E test mocks every external dep — it proves the wiring is correct but does NOT exercise the real `az login` / OneDrive / Copilot CLI / network. Per the plan's verification section, before declaring Phase 7 complete, on Mihir's real laptop:

1. `work-journal init` from scratch — walk wizard, confirm config written, `work-journal doctor` exits 0
2. `work-journal init --reconfigure` — confirm each prompt shows `[current: X]`, hit Enter on all, confirm config unchanged on disk (byte-diff)
3. `work-journal init --reconfigure` — flip claude `enabled` y→n, confirm new config has `enabled = false` AND retains old `sessions_path` (D-10)

## Out-of-Scope Discovery (Plan 02 Carryover)

Plan 02's SUMMARY logged an out-of-scope finding: `src/work_journal/cli/dry_run.py:84-93` iterates `V1_SOURCE_NAMES` and calls `build_source(name, cfg)` in a loop, catching `ValueError` as a fatal exit. With Plan 02's registry change, a disabled v1 source in a real dry-run will exit 1 instead of being silently skipped.

**Plan 03 did NOT exercise the dry-run path during the SC #1 E2E test** (the test exits at `cmd_doctor`, never invokes dry-run). The finding is unchanged from Plan 02 — neither the wizard nor doctor touches dry-run. It remains an open quick-task for future work (recommend filing as a separate plan; the fix is one-line — catch `ValueError` and continue instead of raising).

## Deviations from Plan

None — Rules 1/2/3 did not trigger.

The plan executed exactly as written. One coercion: during initial implementation the Edit tool wrote my changes to the MAIN repo's `src/work_journal/cli/init.py` instead of the worktree's copy (absolute-path safety issue per #3099 — the `Read` tool's "Additional working directories" list pointed at the main repo's path). Recovered by `git checkout --` on the main repo (no commits affected, working tree only) and re-applying all edits via the worktree's explicit absolute path. No code or behavior change resulted; the issue was purely about which file received the edit.

## Threat Flags

None — no new network surface, no new auth paths. `_load_current_for_reconfigure` re-reads the on-disk config via `tomllib.loads` (safe parser) + `Config.load()` (existing pydantic validation path). The T-07-10..12 threats cataloged in the plan are addressed by reusing the runtime config-load path (no new attack surface introduced).

## Known Stubs

None — `cmd_init(reconfigure=True)` is now fully implemented; the Plan 02 NotImplementedError stub is gone.

## Self-Check: PASSED

- FOUND: src/work_journal/cli/init.py (730 lines, contains `_load_current_for_reconfigure` and `inert_paths`)
- FOUND: tests/cli/test_init_wizard.py (939 lines, contains all 5 new test names)
- FOUND: commit 5d25c5d (Task 1 — reconfigure implementation)
- FOUND: commit d09fbc2 (Task 2 — reconfigure + SC #1 E2E tests)
- FOUND: 357 tests pass (was 352 baseline)
