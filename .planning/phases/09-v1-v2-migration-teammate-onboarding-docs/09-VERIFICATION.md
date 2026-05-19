---
phase: 09-v1-v2-migration-teammate-onboarding-docs
verified: 2026-05-19T00:00:00Z
status: human_needed
score: 6/6 must-haves verified (code+docs); 2 success criteria require human/real-machine confirmation
overrides_applied: 0
gaps: []
human_verification:
  - test: "Mihir's actual v1->v2 cutover on his laptop"
    expected: "Running `pipx install ./wheel` over the existing v1 install, then any `work-journal` subcommand: config.toml appears at %APPDATA%/work-journal/ populated from v1 env+state; state.json unchanged; exactly one `migrate.completed` log line in %LOCALAPPDATA%/work-journal/logs/; next daily run resumes without re-processing days."
    why_human: "Roadmap SC #1 is end-to-end behavioral — requires a real v1 install on Mihir's laptop. Unit tests prove the components (probe, infer, write, log emit, state-untouched invariant) but the integration runs only on his machine."
  - test: "Fresh teammate onboarding end-to-end in <15 min"
    expected: "Teammate with no prior install downloads wheel + onboard.ps1, runs `.\\onboard.ps1`, the 7 steps complete (pipx install -> az login -> Copilot CLI check -> init -> doctor -> BurntToast -> install-schedule), next day a journal entry appears in their OneDrive."
    why_human: "Roadmap SC #4. Plan 05 explicitly defers integration testing to Mihir's real-machine smoke; no automated test exists. Code review CR-01 calls out a likely failure mode: `pipx ensurepath` is not invoked, so on a fresh machine the `work-journal` shim is not on PATH for steps 4-7 -- highly likely to break this flow as currently shipped."
  - test: "Re-running migration when v2 config exists"
    expected: "On a machine with a v2 config.toml in place, running any subcommand triggers `migrate.already_v2` log line; config.toml bytes unchanged; no overwrite."
    why_human: "Roadmap SC #5. `tests/migrate/test_idempotent.py::test_migrate_already_v2_is_noop` proves the unit behavior; behavioral verification on a real laptop is left to Mihir's cutover. Note: SC #5 wording says log message should be 'config already migrated, skipping'; implementation emits the structured event `migrate.already_v2` with `config_path` — the contract is satisfied semantically (idempotent + greppable log) but the exact human-readable phrase from the roadmap is not present. Acceptable per RESEARCH event-taxonomy contract."
---

# Phase 9: v1->v2 Migration + Teammate Onboarding Docs — Verification Report

**Phase Goal:** Two parallel demos — (a) Mihir's v1 install upgrades in place on first v2 run; (b) a fresh teammate runs README from scratch through `pipx install` -> `init` -> `install-schedule` to next-day journal entry.

**Verified:** 2026-05-19
**Status:** human_needed
**Re-verification:** No — initial verification

## Goal Achievement

### Observable Truths (merged from ROADMAP Success Criteria + PLAN must_haves)

| # | Truth (SC source) | Status | Evidence |
|---|-------------------|--------|----------|
| 1 | SC #1: v1 install upgrades in place — config.toml populated from env+state, state.json preserved, no re-prompt | VERIFIED (code) / NEEDS HUMAN (real cutover) | `tests/migrate/test_detect.py::test_migrate_completed_all_signals` PASSES (8/8); `test_write.py::test_migrate_does_not_touch_state_json` proves MIG-03 invariant via byte+mtime equality; `Config.load()` splice at `src/work_journal/config.py:184-185` runs before `target.exists()` raise. End-to-end on real laptop is human verification. |
| 2 | SC #2: Clean teammate install -> no-op migration -> routes to `work-journal init` | VERIFIED | `tests/migrate/test_detect.py::test_migrate_no_v1_signals_is_noop` PASSES; `orchestrate.py:80-85` emits `migrate.no_v1_signals` then returns; `config.py:186-190` then raises `ConfigMissing` with `"Run \`work-journal init\` to create one."` remediation. |
| 3 | SC #3 / MIG-05: Exactly one log line per run summarizing what migrated | VERIFIED | `tests/migrate/test_log.py::test_migrate_log_line_field_completeness` asserts 9 fields present on `migrate.completed`; `test_migrate_one_log_per_process` asserts cardinality of 1 across two calls. `orchestrate.py:38-45,49-69` enforces two-stage idempotency (`_MIGRATION_ATTEMPTED` flag + `target.exists()` gate). |
| 4 | SC #4: Teammate follows README <15 min; common errors covers >=4 named errors | PARTIAL — docs verified; runtime flow has CR-01 risk; needs real-machine smoke | README.md has all 4 SC-named subsections (az login, OneDriveCommercial, Copilot CLI, ConfigInvalid/Missing/MissingEnvVar) at lines 51-65. `scripts/onboard.ps1` ships the 7-step orchestrator. **Risk:** Code review CR-01 (BLOCKER per reviewer) — onboard.ps1 never runs `pipx ensurepath` or refreshes `$env:Path`, so the `work-journal` shim is missing in steps 4-7 on fresh machines. |
| 5 | SC #5: Re-running migration when v2 config.toml exists is a no-op | VERIFIED (code) / NEEDS HUMAN (semantic phrasing) | `tests/migrate/test_idempotent.py::test_migrate_already_v2_is_noop` PASSES; `orchestrate.py:71-76` emits `migrate.already_v2` and returns when `target.exists()`. SC #5 specifies log text "config already migrated, skipping"; implementation emits structured event `migrate.already_v2` — semantically equivalent but not literal phrase. |
| 6 | MIG-01: v1 detection (state.json or `.env`) | VERIFIED | `detect.py:147-167` probes both flat and doubled state.json layouts; `detect.py:185-235` parses `.env` from 3 candidate paths with allow-listed keys. |
| 7 | MIG-02 (no re-asking): inferred answers populate config.toml | VERIFIED | `emit.py:59-143` `infer_fields()` maps `MigrationSources` to `_render_toml` answers dict; `emit.py:158-203` `write_migrated_config()` delegates to shared `cli/init._render_toml` + `_write_config_atomic` per D-05 pattern lock. |
| 8 | PKG-06: README documents teammate onboarding + common-errors | VERIFIED | README.md has H2 sections for Prerequisites, Onboarding (Path A + Path B), Daily use, Common errors (4 subsections), Uninstall, Deeper docs link. docs/REFERENCE.md exists at the linked path with Manual commands, Troubleshooting extended, Inspecting state and logs, Optional ergonomics, Uninstall manual cleanup, and "Cutting a release" with verbatim D-02 command. |

**Score:** 6 of 6 PLAN must-haves verified by code/test; 2 of 5 ROADMAP success criteria require real-machine human confirmation (SC #1 and SC #4); SC #5 has a semantic-vs-literal-phrasing note but is functionally satisfied.

### Required Artifacts

| Artifact | Expected | Status | Details |
|----------|----------|--------|---------|
| `src/work_journal/migrate/__init__.py` | Re-export `migrate_v1_if_needed` | VERIFIED | Line 14 imports from `orchestrate`. |
| `src/work_journal/migrate/detect.py` | Probe surface + 7 probes + `MigrationSources` + `_MIGRATION_ATTEMPTED` | VERIFIED | 379 lines; all 8 source-tag constants present; `MigrationSources` frozen dataclass at line 82; all 7 probe helpers + `probe_v1_signals` orchestrator. No `shell=True`; subprocess timeouts present; `.env` parser uses allow-list. |
| `src/work_journal/migrate/emit.py` | `infer_fields` + `write_migrated_config`; imports init helpers | VERIFIED | 204 lines; `infer_fields` produces literal `${OneDriveCommercial}/work-journal` template (line 121); lazy `tzlocal` import (line 130); `write_migrated_config` lazy-imports `_render_toml`/`_write_config_atomic` from cli.init (line 186). No state-file touch. |
| `src/work_journal/migrate/orchestrate.py` | `migrate_v1_if_needed` + 4-event taxonomy + 2-stage idempotency | VERIFIED | 132 lines; all 4 events (`migrate.already_v2`, `migrate.no_v1_signals`, `migrate.completed`, `migrate.partial`); module-attribute mutation pattern `_detect._MIGRATION_ATTEMPTED = True` at line 69. |
| `src/work_journal/config.py` (splice) | Lazy `from work_journal.migrate import migrate_v1_if_needed` + call before `ConfigMissing` raise | VERIFIED | Lines 184-185 — lazy import inside `load()`, call before line 186 `if not target.exists():`. |
| `scripts/onboard.ps1` | 7-step D-05 orchestrator | VERIFIED (structure) / WARNING (CR-01) | 120 lines; 7 steps in D-05 order with `Write-Step`/`Write-StepOk`/`Write-StepFail` helpers; D-04 single-wheel glob (line 39); final summary block (lines 109-119). **WR: no `pipx ensurepath` call after step 1 install — CR-01 from review.** |
| `README.md` | Teammate-first per D-06/D-07/D-08 | VERIFIED | 79 lines; all D-07 sections present; 0 occurrences of `Mihir`, `for me`, `single-user tool`, `future-Mihir` (grep below); core-value paragraph preserved verbatim (line 5). |
| `docs/REFERENCE.md` | Manual commands + extended troubleshooting + release notes | VERIFIED | 132 lines; all sections (Manual commands, Troubleshooting extended, Inspecting state and logs, Optional ergonomics, Uninstall manual cleanup, Cutting a release); D-02 release command verbatim at lines 124-129. |
| `tests/migrate/` (6 files) | conftest + 4 test files + `__init__.py` | VERIFIED | 8 tests collected and all PASS; xfail markers removed per Plan 04 Task 3. |

### Key Link Verification

| From | To | Via | Status | Details |
|------|-----|-----|--------|---------|
| `config.py::load` | `migrate.migrate_v1_if_needed` | lazy import inside function | WIRED | Lines 184-185; called before `target.exists()` check. |
| `migrate/emit.py` | `cli/init.py` helpers | lazy `from work_journal.cli.init import _render_toml, _write_config_atomic` | WIRED | emit.py:186 (inside `write_migrated_config`). |
| `migrate/orchestrate.py` | `migrate/detect.py` | module-import + attribute mutation | WIRED | `_detect._MIGRATION_ATTEMPTED` flipped at orchestrate.py:69. |
| `scripts/onboard.ps1` | Phase 8 `work-journal install-schedule` | step 7 native invoke | WIRED | line 103. |
| `scripts/onboard.ps1` | D-04 wheel discovery | `Get-ChildItem -Path $PSScriptRoot -Filter 'work_journal-*.whl'` | WIRED | line 39. |
| `README.md` | `docs/REFERENCE.md` | explicit markdown links | WIRED | 3 link occurrences; target file exists. |

### Behavioral Spot-Checks

| Behavior | Command | Result | Status |
|----------|---------|--------|--------|
| Migration tests pass | `python -m pytest tests/migrate -x` | 8 passed in 0.85s | PASS |
| Full test suite | `python -m pytest tests/` | 394 passed in 57.30s (1 unrelated structlog UserWarning) | PASS |
| Migrate package importable | `python -c "from work_journal.migrate import migrate_v1_if_needed"` | (implicit in test pass) | PASS |
| All 8 migration tests run as real assertions (no xfail) | grep on test files | 0 `xfail` markers in `tests/migrate/test_*.py` | PASS |
| PSScriptAnalyzer on onboard.ps1 | bash shell-out garbled the `$` variable expansion | Not executed cleanly; structural grep checks pass | SKIP |

### Requirements Coverage

| Requirement | Source Plan | Description | Status | Evidence |
|-------------|------------|-------------|--------|----------|
| PKG-06 | Plans 05, 06 | README teammate onboarding + common-errors troubleshooting | SATISFIED | README.md sections + scripts/onboard.ps1; common-errors covers all 4 SC #4 named items (CR-01 risk on actual fresh-machine flow noted under human verification). |
| MIG-01 | Plans 02, 03 | First-v2-run detects v1 install via state.json or .env | SATISFIED | `detect._probe_state_json` + `_probe_dotenv` + `probe_v1_signals`; test `test_migrate_completed_all_signals` exercises the full positive path. |
| MIG-02 | Plans 03, 04 | Migration populates config.toml from env+`.env`+state without re-asking | SATISFIED | `emit.infer_fields` + `write_migrated_config`; orchestrator gates and `Config.load()` splice; tests `test_migrate_writes_loadable_config` + `test_migrate_already_v2_is_noop` both PASS. |
| MIG-03 | Plan 03 | Migration preserves existing state.json (watermarks, last_successful_run) | SATISFIED | `emit.py` has explicit comment + grep-verified no `state.json` write paths; `test_migrate_does_not_touch_state_json` proves byte+mtime equality. |
| MIG-04 | Plans 02, 04 | No-op when no v1 install — routes to `work-journal init` | SATISFIED | `orchestrate.py:80-85` emits `migrate.no_v1_signals`; `config.py:187-190` then raises `ConfigMissing` pointing at `work-journal init`. Test `test_migrate_no_v1_signals_is_noop` PASSES. |
| MIG-05 | Plan 04 | Exactly one log line per run summarizing what was migrated | SATISFIED | Two-stage idempotency gate in `orchestrate.py:67-76`; 4-event taxonomy; tests `test_migrate_log_line_field_completeness` and `test_migrate_one_log_per_process` PASS. |

### Anti-Patterns Found

| File | Line | Pattern | Severity | Impact |
|------|------|---------|----------|--------|
| `scripts/onboard.ps1` | (entire script, after line 47) | Missing `pipx ensurepath` + `$env:Path` refresh after `pipx install` | Warning (per code review CR-01 — reviewer labeled critical for the user-experience, not for goal-completion in the unit sense) | On fresh machines, steps 4-7 (init/doctor/install-schedule) will fail with CommandNotFoundException for `work-journal`. Threatens Roadmap SC #4 ("end-to-end in <15 min"). Documented in 09-REVIEW.md as advisory; user explicitly directed to treat as advisory, not as a verification gate. |
| `src/work_journal/migrate/orchestrate.py` | 124-130 | Dead `migrate.partial` post-write branch | Info (WR-04 from review) | `infer_fields` only appends pydantic-required field paths to `missing`, and `required_fields_satisfied` is True iff `missing` is empty. The `if missing:` branch after a successful write is unreachable today. Not a goal-blocker; design tightness only. |
| `src/work_journal/migrate/detect.py` | 227-235 | `_probe_dotenv` walks `Path.cwd()` + `Path.cwd().parent` | Info (WR-03 from review) | Allows a malicious `.env` in a writable cwd to steer `ado.org`/`ado.project`/`ado.user_email`. Mitigated by allow-list + first-run-only `target.exists()` short-circuit. Not a goal-blocker; security tightness only. |
| `src/work_journal/cli/init.py` (interaction with splice) | n/a | Wizard's `_write_config_atomic` validation gate triggers `migrate.already_v2` log against `.tmp.<pid>` path | Info (WR-01 from review) | Pollutes MIG-05 event taxonomy on init runs; functionally a no-op. Confuses log forensics but does not break the migration goal. |

No `TBD`/`FIXME`/`XXX` markers introduced in Phase 9 files; debt-marker gate is clean.

### Deferred Items

Items not yet met but explicitly addressed in later milestone phases.

Phase 9 is the last v2.0 phase; no later phases exist to defer to. All gaps are either VERIFIED, addressed by override implicit in advisory-only review findings, or surfaced as `human_verification` items.

### Human Verification Required

#### 1. Real-machine v1->v2 cutover (SC #1)

**Test:** On Mihir's laptop with a working v1 install, run `pipx install ./work_journal-*.whl` over the top, then `work-journal run` (or any subcommand).
**Expected:** `%APPDATA%/work-journal/config.toml` exists and validates; `%LOCALAPPDATA%/work-journal/state.json` byte-identical pre/post; `%LOCALAPPDATA%/work-journal/logs/` contains exactly one `event="migrate.completed"` log line with all 9 fields populated; next daily run resumes without re-processing days.
**Why human:** End-to-end integration on the only machine with a real v1 install. Unit tests cover the components individually; the cutover is the integration.

#### 2. Fresh teammate onboarding (SC #4)

**Test:** On a machine with no prior install (or a clean test VM), download the latest release `work_journal-*.whl` + `onboard.ps1` into the same folder, run `.\onboard.ps1`, complete the 7 steps interactively, then wait for the next scheduled fire (or run `work-journal run` immediately to simulate).
**Expected:** All 7 steps print `==> Step n/7: <name>` and `✓ Step n done`; final `==> Onboarding complete.` line; the next day a journal entry appears in `<OneDrive>\work-journal\YYYY\MM.md`.
**Why human:** Plan 05 explicitly defers integration testing to "Mihir's real-machine smoke." Likely failure mode flagged by code review CR-01: between steps 1 and 4, the `work-journal` shim may not be on `$env:Path` because `pipx ensurepath` is not invoked and the current PowerShell session's PATH is not refreshed. This may force a "open a new shell and re-run" workaround that violates SC #4's "under 15 minutes, end-to-end."

#### 3. Re-run migration when v2 config exists (SC #5)

**Test:** With a valid `%APPDATA%/work-journal/config.toml` in place, run any `work-journal` subcommand.
**Expected:** A single `event="migrate.already_v2"` log record with `config_path=<absolute>` field; config.toml file bytes unchanged.
**Why human:** Unit test proves the behavior; behavioral verification on a real laptop is part of Mihir's cutover. Cosmetic note: the roadmap wording asks for log text "config already migrated, skipping"; implementation emits the structured event `migrate.already_v2`. Acceptable per RESEARCH event-taxonomy contract, but worth confirming once Mihir greps real logs.

### Gaps Summary

No gaps that block goal achievement at the code level. All 6 must-haves (truths + artifacts + key links) are VERIFIED. All 6 requirement IDs (PKG-06, MIG-01..05) are SATISFIED by passing tests and code evidence. Full test suite (394 passed) and migration test suite (8 passed, zero xfail) are green.

What prevents a clean PASS is end-to-end real-machine behavior — specifically:

1. SC #1 requires a real v1 install on Mihir's laptop to demonstrate that migration writes a working config and the state.json is preserved across a real run.
2. SC #4 requires a fresh machine to demonstrate teammate onboarding completes in under 15 minutes. The Phase 9 code-review finding CR-01 (missing `pipx ensurepath` in onboard.ps1) is a likely failure point — user instructions classify CR-01 as advisory, so this verifier does not mark it BLOCKER but flags it sharply in `human_verification` so the real-machine smoke is performed before declaring the phase truly complete.
3. SC #5's literal log-text phrasing ("config already migrated, skipping") is satisfied semantically by `migrate.already_v2` but not literally — confirm in real-log forensics.

---

_Verified: 2026-05-19_
_Verifier: Claude (gsd-verifier)_
