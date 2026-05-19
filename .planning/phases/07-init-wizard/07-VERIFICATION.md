---
phase: 07-init-wizard
verified: 2026-05-19T18:00:00Z
status: passed
score: 7/7 must-haves verified + 3/3 human UAT items passed
overrides_applied: 0
re_verification:
  previous_status: gaps_found
  previous_score: 6/7
  gaps_closed:
    - "End-to-end: init -> doctor green (CR-01: relative-path acceptance in _prompt_journal_output_dir)"
  gaps_remaining: []
  regressions: []
human_uat_results: "3/3 passed on Mihir's laptop 2026-05-19; see 07-HUMAN-UAT.md"
_human_verification_resolved_:
  - test: "Manual init -> doctor smoke on real laptop"
    expected: "`work-journal init` from scratch walks wizard, writes config; `work-journal doctor` exits 0 with all checks green against real ADO + real OneDrive + real Copilot CLI"
    why_human: "Automated E2E test mocks every external dependency (auth.get_token, httpx.get, shutil.which, state.load). Real corp CA, real az token, real OneDrive sync, real Copilot CLI binary discovery — none exercised in CI. SUMMARY.md explicitly defers this as the Phase 7 'Manual Smoke Gate'."
  - test: "Manual --reconfigure hit-enter byte-diff"
    expected: "`work-journal init --reconfigure`, hit Enter on every prompt; resulting config.toml is byte-identical to the previous file (modulo whitespace normalization)"
    why_human: "Tests prove the recorded `default=` values match, but only on-disk byte-equality after a real interactive hit-enter walk proves D-09 + D-11 actually preserve current values end-to-end through real questionary prompt rendering."
  - test: "Manual --reconfigure flip claude y->n inert preservation"
    expected: "After flipping claude.enabled from true to false via real prompts, the written config contains `[claude] enabled = false` AND `sessions_path = '<prior path>'` (D-10 inert path preserved)"
    why_human: "Test uses scripted FakeQuestionary; visual confirmation in real terminal that the prompt shows `[current: Yes]` and accepting `No` produces the inert-preservation behavior is part of the documented manual smoke gate."
---

# Phase 7: Init Wizard Verification Report (Re-Verification after 07-04 Gap Closure)

**Phase Goal:** Interactive `work-journal init` wizard that walks ADO + paths + schedule with explicit per-source enable flags and atomic config writes.
**Verified:** 2026-05-19T12:00:00Z
**Status:** human_needed
**Re-verification:** Yes — after CR-01 BLOCKER closure via plan 07-04

## Re-Verification Summary

- **Previous status:** `gaps_found` (6/7 truths verified) with single BLOCKER CR-01: `_prompt_journal_output_dir` accepted relative paths.
- **Plan executed:** 07-04 (commits `ce37c7f` impl + `6a911df` test + `b801c12` summary + `86246f8` review refresh).
- **Gap closed:** CR-01 — `is_absolute()` guard now present at `src/work_journal/cli/init.py:448` between env-var expansion and existence/create branch. Regression test `test_journal_output_dir_rejects_relative_path` at `tests/cli/test_init_wizard.py:298` passes.
- **Regressions introduced:** None — full Phase 7 suite went from 20 → 21 tests (the new regression test); no pre-existing tests broke.
- **Status flip rationale:** All 7 must-haves are now VERIFIED. The 3 Manual Smoke Gate items (untouched by 07-04) remain pending human testing → final status `human_needed` (NOT `passed`, per Step 9 decision tree: human items take priority).

## Goal Achievement

### Observable Truths

| # | Truth | Status | Evidence |
|---|-------|--------|----------|
| 1 | `work-journal init` interactive wizard runs and prompts in correct order (INIT-01) | VERIFIED | `_run_wizard` walks ADO triple via `_prompt_ado_with_probe` -> claude.enabled[+path] -> copilot.enabled[+path] -> journal.output_dir -> timezone -> schedule -> catchup; argparse dispatch wired in cli/__init__.py; `test_wizard_happy_path_writes_expected_toml` passes |
| 2 | Per-source `enabled` flags set explicitly; disabled sources skipped silently at runtime (INIT-02) | VERIFIED | `_render_toml` omits `sessions_path` when enabled=false; `build_sources` (registry.py) filters disabled sources; tests `test_claude_disabled_omits_sessions_path`, `test_disabled_source_skipped_silently_at_runtime`, `test_both_local_sources_disabled_leaves_only_ado` pass |
| 3 | Each input validated before proceeding; ADO probe runs; timezone parses (INIT-03) | **VERIFIED (was FAILED)** | CR-01 closed: `_prompt_journal_output_dir` (init.py:448) now rejects relative paths with `if not resolved.is_absolute(): print(...); continue`. ADO probe loop re-prompts up to 3x; timezone validator uses `zoneinfo.ZoneInfo(v)`. Regression test `test_journal_output_dir_rejects_relative_path` proves loop re-prompts and stderr contains "absolute" + raw input. |
| 4 | Atomic config.toml write to %APPDATA%/work-journal/ — never partial file (INIT-04) | VERIFIED | `_write_config_atomic`: mkdir parent -> cleanup stale tmps -> open `.tmp.<pid>` -> write+flush+fsync -> `Config.load(tmp)` final-gate -> os.replace; tests `test_atomic_write_temp_then_replace`, `test_atomic_write_validation_failure_unlinks_tmp_no_replace`, `test_wizard_output_loads_cleanly`, `test_stale_tmp_unlinked_at_start` pass |
| 5 | `--write-default` non-interactive template emission (INIT-05) | VERIFIED | `_emit_default_template` reads via `importlib.resources.files('work_journal.resources.config')`, atomically writes, refuses overwrite with hint; `default.toml.template` exists; tests `test_write_default_emits_template`, `test_write_default_refuses_existing_config`, `test_default_template_covers_every_required_field` pass |
| 6 | Re-running `init` is non-destructive by default; `--reconfigure` pre-fills current values (INIT-06) | VERIFIED | Plain `init` early-returns when target exists; `--reconfigure` routes through `_load_current_for_reconfigure` (coerces pydantic types + re-reads raw TOML for literal `${VAR}` recovery); D-10 inert preservation via `inert_paths` kwarg; tests `test_existing_config_without_reconfigure_is_noop`, `test_reconfigure_pre_fills_current_values`, `test_reconfigure_flip_claude_enabled_preserves_inert_sessions_path`, `test_reconfigure_always_validates_kept_values`, `test_reconfigure_threads_bool_as_yes_no` pass |
| 7 | End-to-end: `init` -> `doctor` green (ROADMAP SC #1) | VERIFIED (with HUMAN gate) | `test_init_then_doctor_green` runs `cmd_init` happy-path then `cmd_doctor`, asserts exit 0. Real-laptop proof remains a documented Manual Smoke Gate (human verification item #1). CR-01 threat to durability now eliminated: relative paths can no longer slip into TOML. |

**Score:** 7/7 truths verified

### Required Artifacts

| Artifact | Expected | Status | Details |
|----------|----------|--------|---------|
| `src/work_journal/cli/init.py` | Wizard module: cmd_init + all _prompt_* + _probe_ado + _render_toml + _write_config_atomic + _emit_default_template + _load_current_for_reconfigure | VERIFIED | `_prompt_journal_output_dir` now contains `is_absolute()` guard at line 448 (commit ce37c7f); all other symbols intact |
| `src/work_journal/cli/__init__.py` | argparse `init` subparser with --write-default/--reconfigure mutex; dispatch arm; INTERACTIVE_SUBCOMMANDS membership | VERIFIED | Mutex enforced (SystemExit code=2); dispatch wired |
| `src/work_journal/resources/config/default.toml.template` | Commented TOML template with all required Config fields | VERIFIED | Parses via tomllib; D-13 drift gate test enforces parity |
| `src/work_journal/sources/registry.py` | `build_sources(cfg)` honors enabled flags, omits disabled sources, logs skip event | VERIFIED | Filter + log + skipped_disabled_source event |
| `tests/cli/test_init_wizard.py` | All wizard tests + new CR-01 regression test | VERIFIED | 21 tests pass (was 20); new `test_journal_output_dir_rejects_relative_path` at line 298 |
| `tests/cli/test_init_template_schema_parity.py` | D-13 drift gate test | VERIFIED | Passes |
| `tests/sources/test_registry_enabled_filter.py` | Disabled source never produces fetch_status=failed | VERIFIED | All 4 tests pass |
| `pyproject.toml` | questionary>=2.1,<3.0 in [project.dependencies] | VERIFIED | Declared |

### Key Link Verification

| From | To | Via | Status |
|------|----|----|--------|
| `cli/__init__.py:main` | `cli/init.py:cmd_init` | lazy import in dispatch | WIRED |
| `cli/init.py:_probe_ado` | `cli/bootstrap.py:ADO_PROBE_URL_TEMPLATE,PROBE_TIMEOUT_SEC` | module-level import | WIRED |
| `cli/init.py:_write_config_atomic` | `config.py:Config.load` | final-gate validation on tmp | WIRED |
| `cli/init.py:_emit_default_template` | `work_journal.resources.config:default.toml.template` | `importlib.resources.files(...)` | WIRED |
| `cli/init.py:_load_current_for_reconfigure` | `config.py:Config.load` + raw TOML re-read | tomllib.loads + Config.load | WIRED |
| `sources/registry.py:build_sources` | `cfg.<source>.enabled` filter + log skip | filter + log | WIRED |
| `cli/init.py:_prompt_journal_output_dir` | `Path(expanded).expanduser().is_absolute()` | new guard at line 448 (CR-01 closure) | WIRED — confirmed by regression test |

### Behavioral Spot-Checks

| Behavior | Command | Result | Status |
|----------|---------|--------|--------|
| CR-01 regression test (new) | `pytest tests/cli/test_init_wizard.py::test_journal_output_dir_rejects_relative_path -xvs` | PASS | PASS |
| Full Phase 7 wizard suite | `pytest tests/cli/test_init_wizard.py -q` | 21 passed (was 20) | PASS |
| `is_absolute` guard present | `grep -n is_absolute src/work_journal/cli/init.py` | matches inside `_prompt_journal_output_dir` (line 448) | PASS |
| No `.resolve()` in `_prompt_journal_output_dir` | function-body inspection | no `.resolve()` calls — CR-01 rationale honored | PASS |
| Pre-fix reproducer no longer slips | Relative path `relative/dir` -> stderr `Path must be absolute (got 'relative/dir')...` + loop re-prompts | Confirmed by `_idx == 2` assertion in regression test | PASS |

### Requirements Coverage

| Requirement | Source Plan | Description | Status | Evidence |
|-------------|------------|-------------|--------|----------|
| INIT-01 | 07-02 | 9-prompt wizard order | SATISFIED | `_run_wizard` ordering + happy-path test |
| INIT-02 | 07-02 | Per-source enabled flag; disabled skipped silently at runtime | SATISFIED | `_render_toml` omit-on-disabled + `build_sources` filter |
| INIT-03 | 07-02, 07-04 | Each input validated before proceeding (paths, ADO probe, tz) | **SATISFIED (was BLOCKED)** | CR-01 closed by 07-04: `is_absolute()` guard + regression test |
| INIT-04 | 07-02 | Atomic config.toml write to %APPDATA% | SATISFIED | `_write_config_atomic` temp+fsync+Config.load gate+os.replace |
| INIT-05 | 07-01, 07-02 | `--write-default` template emission | SATISFIED | `_emit_default_template` + template + D-13 drift gate |
| INIT-06 | 07-03 | Non-destructive default + `--reconfigure` pre-fill | SATISFIED | No-clobber + `_load_current_for_reconfigure` + D-10 inert preservation |

All 6 requirement IDs accounted for; no orphans.

### Anti-Patterns Found

CR-01 BLOCKER **CLOSED**. Remaining warning/info-class items from 07-REVIEW.md (WR-01..06, IN-01..05) are explicitly out-of-scope per 07-04 plan and do not threaten phase goal. No `TBD`/`FIXME`/`XXX` debt markers found in modified files. No new anti-patterns introduced by 07-04.

### Human Verification Required

Unchanged from prior verification — 07-04 did not address these (intentionally; they require a real Windows laptop with corp ADO, OneDrive sync, and Copilot CLI):

#### 1. Manual init -> doctor smoke on real laptop
**Test:** Run `work-journal init` from scratch on Mihir's actual Windows laptop; walk all prompts with real values; then run `work-journal doctor`.
**Expected:** Wizard completes; doctor exits 0 with all checks green against real corp ADO, real OneDrive, real Copilot CLI.
**Why human:** Automated `test_init_then_doctor_green` mocks `auth.get_token`, `httpx.get`, `shutil.which`, `state.load`. Real az token acquisition through corp CA, real OneDrive path resolution, real Copilot CLI binary discovery require a live environment.

#### 2. Manual --reconfigure hit-enter byte-diff
**Test:** After a successful init, run `work-journal init --reconfigure`, hit Enter on every prompt.
**Expected:** Resulting config.toml is byte-identical to the previous file (modulo trailing whitespace normalization).
**Why human:** Tests prove `default=` plumbing in scripted form; only real questionary rendering + real terminal Enter-keypress + real on-disk byte diff proves D-09 + D-11 end-to-end.

#### 3. Manual --reconfigure flip claude y->n inert preservation
**Test:** `work-journal init --reconfigure`; flip claude `enabled` from Yes to No.
**Expected:** Written config contains `[claude] enabled = false` AND `sessions_path = "<prior path>"`.
**Why human:** D-10 inert preservation needs visual confirmation in real terminal that `[current: Yes]` annotation appears and that the inert path persists after a real interactive flip.

### Gaps Summary

**No remaining BLOCKERs.** CR-01 closed by plan 07-04 (commits `ce37c7f` + `6a911df`). All 7 must-haves now VERIFIED.

Phase 7 is technically complete from an automated-verification standpoint. Final phase exit gated only on the 3 documented Manual Smoke Gate items, which are intentional human-verification touchpoints carried over from Plan 03 SUMMARY and unchanged by the CR-01 fix.

---

_Re-verified: 2026-05-19T12:00:00Z_
_Verifier: Claude (gsd-verifier)_
