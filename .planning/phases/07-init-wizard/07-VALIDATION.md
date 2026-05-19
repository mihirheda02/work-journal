---
phase: 7
slug: init-wizard
status: draft
nyquist_compliant: false
wave_0_complete: false
created: 2026-05-18
---

# Phase 7 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution. Extracted from `07-RESEARCH.md §Validation Architecture` (lines 528-580).

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | `pytest>=8.0` (already in `[project.optional-dependencies].dev`) |
| **Config file** | `pyproject.toml` `[tool.pytest.ini_options]` (testpaths=`tests`, pythonpath=`src`) |
| **Quick run command** | `pytest tests/cli/test_init_wizard.py tests/cli/test_init_template_schema_parity.py -x` |
| **Full suite command** | `pytest` (currently 331 tests passing per `STATE.md`) |
| **Estimated runtime** | ~3s quick, ~25s full |

---

## Sampling Rate

- **After every task commit:** `pytest tests/cli/test_init_wizard.py tests/cli/test_init_template_schema_parity.py -x`
- **After every plan wave:** `pytest` (full suite — currently 331 tests).
- **Before `/gsd-verify-work`:** Full suite green + manual smoke (wizard actually walked once on Mihir's laptop, real `az` token, real `OneDriveCommercial`).
- **Max feedback latency:** < 5 seconds for the quick command.

---

## Per-Task Verification Map

| Req / Decision | Behavior | Test Type | Automated Command | File Exists | Status |
|----------------|----------|-----------|-------------------|-------------|--------|
| INIT-01 | Linear prompt order; each step records into the answer dict | unit (FakeQuestionary scripted answers) | `pytest tests/cli/test_init_wizard.py::test_wizard_happy_path_writes_expected_toml -x` | ❌ Wave 0 | ⬜ pending |
| INIT-02 (static) | `enabled = false` written when user answers "no"; `sessions_path` omitted | unit | `pytest tests/cli/test_init_wizard.py::test_claude_disabled_omits_sessions_path -x` | ❌ Wave 0 | ⬜ pending |
| INIT-02 (runtime skip-silently per SC #3) | Source registry skips disabled Claude source without producing `fetch_status="failed"`; emits structured log event for the skip | unit (registry-level — `build_sources` filter before harvest) | `pytest tests/sources/test_registry_enabled_filter.py::test_disabled_source_skipped_silently_at_runtime -x` | ❌ Wave 0 | ⬜ pending |
| INIT-03 (ADO) | Validator rejects bad ADO probe (HTTP failure / non-2xx); re-prompts up to 3x then exits | unit (mock `_probe_ado` raises) | `pytest tests/cli/test_init_wizard.py::test_ado_probe_failure_reprompts_then_aborts -x` | ❌ Wave 0 | ⬜ pending |
| INIT-03 (timezone) | `zoneinfo.ZoneInfo(value)` parse failure → re-prompt | unit | `pytest tests/cli/test_init_wizard.py::test_bad_timezone_reprompts -x` | ❌ Wave 0 | ⬜ pending |
| INIT-03 (journal dir) | Missing dir → confirm prompt to mkdir; "no" → re-prompt | unit | `pytest tests/cli/test_init_wizard.py::test_missing_journal_dir_offers_mkdir -x` | ❌ Wave 0 | ⬜ pending |
| INIT-04 (atomic) | Temp file appears, then `os.replace`; no `.tmp` survives after success | integration (tmp APPDATA) | `pytest tests/cli/test_init_wizard.py::test_atomic_write_temp_then_replace -x` | ❌ Wave 0 | ⬜ pending |
| INIT-04 (crash safety) | Simulated mid-write crash leaves original (or no file) intact; never partial | integration | `pytest tests/cli/test_init_wizard.py::test_atomic_write_crash_leaves_no_partial -x` | ❌ Wave 0 | ⬜ pending |
| INIT-04 (round-trip) | Wizard output round-trips through `Config.load()` cleanly | E2E | `pytest tests/cli/test_init_wizard.py::test_wizard_output_loads_cleanly -x` | ❌ Wave 0 | ⬜ pending |
| INIT-05 (template) | `--write-default` writes the bundled template verbatim to APPDATA | unit | `pytest tests/cli/test_init_wizard.py::test_write_default_emits_template -x` | ❌ Wave 0 | ⬜ pending |
| INIT-05 (drift gate / D-13) | Template covers every required pydantic field declared by `Config` | unit (pydantic v2 `model_fields` introspection) | `pytest tests/cli/test_init_template_schema_parity.py -x` | ❌ Wave 0 | ⬜ pending |
| INIT-06 (no clobber) | Existing config + no `--reconfigure` → prints hint and exits non-destructively | unit | `pytest tests/cli/test_init_wizard.py::test_existing_config_without_reconfigure_is_noop -x` | ❌ Wave 0 | ⬜ pending |
| INIT-06 (pre-fill) | `--reconfigure` shows `[current: X]` label substring; hit-enter returns current; types coerce (bool↔Yes/No, int↔str) | unit | `pytest tests/cli/test_init_wizard.py::test_reconfigure_pre_fills_current_values -x` | ❌ Wave 0 | ⬜ pending |
| INIT-06 (flip y→n preserves inert path per D-10) | Reconfigure flipping enabled y→n writes `enabled=false` AND leaves prior `sessions_path` inert in the file | unit | `pytest tests/cli/test_init_wizard.py::test_reconfigure_disable_preserves_inert_sessions_path -x` | ❌ Wave 0 | ⬜ pending |
| D-11 (always-validate) | Reconfigure run validates every field, including unchanged ones | unit | `pytest tests/cli/test_init_wizard.py::test_reconfigure_validates_unchanged_fields -x` | ❌ Wave 0 | ⬜ pending |
| D-15 (Ctrl-C) | KeyboardInterrupt mid-wizard → "Aborted, no config written" + exit 1; no `.tmp` left | unit (FakeQuestionary raises KeyboardInterrupt on Nth prompt) | `pytest tests/cli/test_init_wizard.py::test_ctrl_c_aborts_cleanly -x` | ❌ Wave 0 | ⬜ pending |
| D-16 (silent mkdir + stale tmp unlink) | APPDATA dir created on first run without prompt; stale `config.toml.tmp` from prior abort is removed before fresh write | unit | `pytest tests/cli/test_init_wizard.py::test_silent_mkdir_and_stale_tmp_unlink -x` | ❌ Wave 0 | ⬜ pending |
| SC #1 (doctor green) | End-to-end: `cmd_init` runs to completion → `cmd_doctor` returns 0 with mocked external deps | E2E | `pytest tests/cli/test_init_wizard.py::test_init_then_doctor_green -x` | ❌ Wave 0 | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

- [ ] `tests/cli/test_init_wizard.py` — covers INIT-01..06 + D-10/D-11/D-15/D-16
- [ ] `tests/cli/test_init_template_schema_parity.py` — covers D-13
- [ ] `FakeQuestionary` helper class — lives in `test_init_wizard.py` initially (promote to `tests/cli/_questionary_fake.py` only if reused across files)
- [ ] New conftest fixture: `mock_ado_probe` that monkeypatches `work_journal.cli.init._probe_ado` (no-op or parametrized raise) so tests never hit real ADO
- [ ] No new framework install required (`pytest` already present)

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| Real-tenant ADO probe handshake | INIT-03 | Mocking the probe defeats the test of the actual `az` token + connectionData endpoint contract — required once per phase to certify wiring | On Mihir's laptop: `az login`; `work-journal init`; complete wizard with real org/project/email; confirm config written and `work-journal doctor` returns 0 |
| Real OneDrive env-var resolution | INIT-04 | `${OneDriveCommercial}` is set only on a real corp Windows session; the wizard prints the resolved path mid-validation — verify it points to the expected synced folder | After the manual ADO smoke above, confirm the resolved `journal.output_dir` in the wizard's printed summary block matches `%OneDriveCommercial%\work-journal` |
| Real Ctrl-C terminal behavior | D-15 | `prompt_toolkit` handles signals differently across Windows Terminal vs ConEmu vs VS Code's integrated terminal — automated test mocks the interrupt | Run `work-journal init` in Windows Terminal, press Ctrl-C mid-prompt, confirm "Aborted, no config written" prints and exit code is non-zero (`echo %ERRORLEVEL%` = 1) |

---

## Validation Sign-Off

- [ ] All tasks have `<automated>` verify or Wave 0 dependencies
- [ ] Sampling continuity: no 3 consecutive tasks without automated verify
- [ ] Wave 0 covers all MISSING references
- [ ] No watch-mode flags
- [ ] Feedback latency < 5s for quick command
- [ ] `nyquist_compliant: true` set in frontmatter once Wave 0 lands

**Approval:** pending
