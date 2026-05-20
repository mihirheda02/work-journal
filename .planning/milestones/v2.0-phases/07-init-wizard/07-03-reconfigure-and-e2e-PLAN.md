---
phase: 07-init-wizard
plan: 03
type: execute
wave: 3
depends_on: [07-02]
files_modified:
  - src/work_journal/cli/init.py
  - tests/cli/test_init_wizard.py
autonomous: true
requirements: [INIT-06]
requirements_addressed: [INIT-06]
tags: [init-wizard, reconfigure, round-trip, e2e]

must_haves:
  truths:
    - "`work-journal init --reconfigure` walks the same 9-step wizard with current values pre-filled as defaults (questionary `default=` arg carries the literal current value per D-09)"
    - "Cross-plan coercion contract (revision-2 per checker warning 2): `_load_current_for_reconfigure` coerces native pydantic types into questionary-native shapes BEFORE threading into helpers — bool→'Yes'/'No' for select prompts, int→str for the catchup text prompt, str pass-through for all text prompts. Prompt helpers stay simple (accept the shape they emit). Test `test_reconfigure_threads_bool_as_yes_no` proves bool=False threads through `_prompt_claude_enabled(current='No')` and preserves the 'No' default."
    - "Each prompt label includes `[current: <value>]` annotation when reconfigure is active (D-09 mirrors unix-prompt convention)"
    - "Hitting Enter at any prompt during reconfigure keeps the current value (questionary's default-acceptance semantics)"
    - "When user flips claude.enabled or copilot.enabled from y→n during reconfigure, the written config has `enabled = false` and OMITS `sessions_path` from the live render — but `_render_toml` does NOT see or preserve a previously-stored disabled-source `sessions_path` because the wizard's in-memory state is rebuilt from scratch (the existing on-disk `sessions_path` for an already-disabled source is preserved per D-10 by reading it in via `current` and re-emitting it unchanged if `enabled` stays `False`)"
    - "Every field is re-validated on every `--reconfigure` run even when the user accepts the current value (D-11 — catches OneDrive moved, az token expired, sessions dir deleted)"
    - "End-to-end smoke test: `cmd_init` happy-path followed by `cmd_doctor(test_notify=False, as_json=True)` returns exit code 0 (SC #1 — init produces a doctor-green config)"
  artifacts:
    - path: "src/work_journal/cli/init.py"
      provides: "_run_wizard reconfigure branch, _load_current_for_reconfigure helper, [current: X] label generator"
    - path: "tests/cli/test_init_wizard.py"
      provides: "Reconfigure pre-fill tests + flip-enabled tests + D-11 always-validate test + init→doctor SC #1 E2E test"
  key_links:
    - from: "src/work_journal/cli/init.py:_run_wizard (reconfigure branch)"
      to: "src/work_journal/config.py:Config.load"
      via: "loads current config to populate `current: dict[str, Any]` for prompt pre-fill"
      pattern: "Config.load(path=default_config_path())"
    - from: "tests/cli/test_init_wizard.py::test_init_then_doctor_green"
      to: "src/work_journal/cli/doctor.py:cmd_doctor"
      via: "after wizard run, call cmd_doctor and assert exit 0"
      pattern: "from work_journal.cli.doctor import cmd_doctor"
---

<objective>
Land the `--reconfigure` semantics (INIT-06 second half) plus the end-to-end "init → doctor green" smoke test (ROADMAP SC #1).

Plan 02 already lands INIT-06's no-clobber default ("config exists, use `--reconfigure` to overwrite"). This plan extends `_run_wizard` to handle the `reconfigure=True` branch: load the current config, derive a `current: dict[str, Any]` mapping, thread current values into each `_prompt_*` helper as both a `current=` annotation hint AND a `default=` accepting Enter, and re-validate every field per D-11. Also lands the SC #1 E2E test that proves the round-trip wizard→doctor works.

This plan modifies `cli/init.py` and `test_init_wizard.py` AFTER Plan 02 has written the production module + happy-path tests. File overlap with Plan 02 forces wave 3 (sequential after Plan 02).

Output:
- `src/work_journal/cli/init.py` — `cmd_init(reconfigure=True)` branch implemented (replaces Plan 02's NotImplementedError)
- `tests/cli/test_init_wizard.py` — 4 new tests covering INIT-06 pre-fill + flip-enabled + D-11 + SC #1 E2E
</objective>

<execution_context>
@$HOME/.claude/get-shit-done/workflows/execute-plan.md
@$HOME/.claude/get-shit-done/templates/summary.md
</execution_context>

<context>
@.planning/PROJECT.md
@.planning/phases/07-init-wizard/07-CONTEXT.md
@.planning/phases/07-init-wizard/07-RESEARCH.md
@.planning/phases/07-init-wizard/07-PATTERNS.md
@.planning/phases/07-init-wizard/07-02-wizard-core-PLAN.md
@src/work_journal/config.py
@src/work_journal/cli/init.py
@src/work_journal/cli/doctor.py
@tests/cli/test_init_wizard.py
@tests/cli/test_doctor_effective_config.py
@tests/conftest.py

<interfaces>
<!-- Plan 02 establishes these symbols; this plan extends them -->

From src/work_journal/cli/init.py (post-Plan-02):
  cmd_init(run_id: str, *, write_default: bool = False, reconfigure: bool = False) -> int
    - reconfigure=True branch: currently raises NotImplementedError; THIS PLAN replaces with real impl
  _run_wizard(reconfigure: bool, current: dict | None) -> int
    - already accepts both params from Plan 02; reconfigure path needs current-aware label generation + default= threading
  _prompt_ado_org / _prompt_ado_project / _prompt_ado_user_email / _prompt_claude_enabled / _prompt_claude_path / _prompt_copilot_enabled / _prompt_copilot_path / _prompt_journal_output_dir / _prompt_timezone / _prompt_schedule_time / _prompt_catchup_days
    - all already accept `current=None` keyword (Plan 02 contract); when current is non-None, label includes `[current: <value>]` and `default=` is the current value

From src/work_journal/config.py:
  Config (frozen pydantic model with fields: schema_version, ado, claude, copilot, journal, schedule, catchup, journal_output_dir_resolved, local_tz)
  Config.load(path: Path | None = None) -> Config

From src/work_journal/cli/doctor.py:
  cmd_doctor(run_id: str, *, test_notify: bool = False, as_json: bool = False) -> int
  - returns 0 if ALL checks healthy; 1 otherwise

current dict shape (this plan defines): the wizard reads the on-disk config and flattens it to a dict matching the _prompt_*'s `current=` kwarg names:
  # REVISION-2: shapes are QUESTIONARY-NATIVE (coerced from pydantic types here, NOT in helpers)
  {
    "ado_org": cfg.ado.org,                                          # str
    "ado_project": cfg.ado.project,                                  # str
    "ado_user_email": cfg.ado.user_email,                            # str
    "claude_enabled": "Yes" if cfg.claude.enabled else "No",         # COERCED bool->select-choice str
    "claude_sessions_path": str(cfg.claude.sessions_path) if cfg.claude.sessions_path else None,
    "copilot_enabled": "Yes" if cfg.copilot.enabled else "No",       # COERCED bool->select-choice str
    "copilot_sessions_path": str(cfg.copilot.sessions_path) if cfg.copilot.sessions_path else None,
    "journal_output_dir": <RAW UNRESOLVED string from on-disk TOML — NOT cfg.journal.output_dir if that's been touched>,
    "journal_timezone": cfg.journal.timezone or cfg.local_tz.key,    # str
    "schedule_daily_time": cfg.schedule.daily_time,                  # str "HH:MM"
    "catchup_window_days": str(cfg.catchup.window_days),             # COERCED int->str for questionary.text
  }

  CRITICAL: "journal_output_dir" must be the LITERAL TEMPLATE STRING from disk (e.g. "${OneDriveCommercial}/work-journal"), NOT the resolved Path (Pitfall 4). Re-read the raw TOML via `tomllib.loads(default_config_path().read_text())` to recover the unresolved string.
</interfaces>
</context>

<tasks>

<task type="auto" tdd="true">
  <name>Task 1: Implement --reconfigure branch in cli/init.py</name>
  <files>
    src/work_journal/cli/init.py
  </files>
  <read_first>
    src/work_journal/cli/init.py
    src/work_journal/config.py
    .planning/phases/07-init-wizard/07-RESEARCH.md
    .planning/phases/07-init-wizard/07-CONTEXT.md
  </read_first>
  <behavior>
    1. `cmd_init(run_id, reconfigure=True)` no longer raises NotImplementedError — it routes to `_run_wizard(reconfigure=True, current=_load_current_for_reconfigure())`.
    2. New helper `_load_current_for_reconfigure() -> dict[str, Any]`:
       - If `default_config_path()` does NOT exist: print "no config to reconfigure; run `work-journal init` to create one" to stderr; raise `WizardAborted("no config to reconfigure")` so it routes through the central WorkJournalError handler with non-zero exit
       - Else: load via `Config.load()` to validate the existing config parses (D-11 spirit — catch corruption early); ALSO re-read the raw TOML via `tomllib.loads(default_config_path().read_text(encoding="utf-8"))` to recover the unresolved `journal.output_dir` template string (Pitfall 4)
       - Build and return the `current` dict per the <interfaces> block shape
       - REVISION-2 (per checker warning 2): caller-side coercion — convert `cfg.claude.enabled` (bool) to `"Yes"`/`"No"` strings; convert `cfg.catchup.window_days` (int) to `str` (for the questionary.text catchup prompt default). Prompt helpers themselves accept and emit questionary-native shapes (str-for-text, choice-str-for-select); they do NOT coerce. This keeps helpers single-purpose and pushes the shape-bridging into the reconfigure caller where the pydantic→prompt boundary actually lives.
    3. `_run_wizard(reconfigure=True, current=<dict>)` — Plan 02 already threads `current` through all `_prompt_*` helpers; in this plan the helpers' `current=` annotation + `default=` semantics drive the UX. Verify Plan 02's existing helper signatures accept `current=` for every field; if any helper is missing the `current` keyword (Plan 02 may not have added all), add them now with the `[current: X]` label injection per PATTERNS.md Pattern 4.
    4. NO-CLOBBER bypass: when `reconfigure=True`, the "existing config exists, use --reconfigure" early-return path from Plan 02 MUST be skipped — the user explicitly asked to reconfigure.
    5. D-10 — flip-enabled handling:
       - When user toggles `claude_enabled` from `True` (current) to `False` (new answer), `_prompt_claude_path` is skipped (Plan 02 already handles this in the wizard's prompt sequence — confirm)
       - On the RENDER side: `_render_toml` already omits `sessions_path` when `enabled=False` (Plan 02). D-10 says "do NOT strip the previously-stored `sessions_path` from the file — leave it inert." This is a SUBTLE behavior contradicting the standard render. Reconcile:
         * Option A: When flipping y→n, EMIT `sessions_path` in the rendered TOML even though enabled=false (preserves the value for future re-enable)
         * Option B: Drop it (clean render; user must re-enter on re-enable)
         * D-10 mandates Option A. Implementation: extend `_render_toml` to accept an optional `inert_paths: dict[str, str | None]` arg; when populated, emit those `sessions_path` lines even when the corresponding `enabled` is false. Pass `inert_paths={"claude": current["claude_sessions_path"], "copilot": current["copilot_sessions_path"]}` from the reconfigure path; pass `None` from the fresh-init path so the standard omit-on-disabled behavior is preserved.
       - Symmetrically when copilot is flipped.
       - When user keeps `enabled=False` (was already false), the existing on-disk `sessions_path` (if any) is similarly preserved by the same `inert_paths` mechanism.
    6. D-11 — always-validate: every field is re-prompted and re-validated even when the user hits Enter to keep current. This emerges naturally from the wizard's design (each `_prompt_*` runs its validator on the returned value regardless of whether it equals current). For ADO specifically: the probe loop fires unconditionally on every reconfigure run (already true in Plan 02). For paths: validators (existence check) re-run. For timezone: `ZoneInfo()` re-parses. No new code needed beyond confirming Plan 02 doesn't short-circuit on "answer matches current."
    7. Tighten the `current` dict propagation: each `_prompt_*` call inside `_run_wizard` now passes `current=current["<field>"] if current else None` (instead of always passing None). Add this threading.
  </behavior>
  <action>
    Edit `src/work_journal/cli/init.py`:

    1. Add `_load_current_for_reconfigure() -> dict[str, Any]` helper (above `_run_wizard` for readability). Logic per <behavior> point 2.

    2. Replace the `cmd_init` body's `reconfigure=True` branch (Plan 02 left it as `raise NotImplementedError(...)`) with:
       ```
       current = _load_current_for_reconfigure()
       return _run_wizard(reconfigure=True, current=current)
       ```

    3. Modify `_run_wizard` (only the reconfigure branch — fresh-init path stays identical):
       - Skip the "existing config exists" early-return when `reconfigure=True` (the no-clobber gate is for plain `init` only).
       - Thread `current` into each `_prompt_*` call: e.g., `ado_org = _prompt_ado_org(current=current["ado_org"] if current else None)`. Repeat for all 9 (or however many helpers Plan 02 emitted).
       - For `_prompt_ado_with_probe`: the existing signature accepts `current: dict | None`; pass the relevant `{"org", "project", "user_email"}` sub-dict.

    4. Extend `_render_toml(answers: dict, *, inert_paths: dict[str, str | None] | None = None)`:
       - New optional kwarg `inert_paths` defaulting to None
       - When rendering `[claude]`: if `claude_enabled=False` and `inert_paths and inert_paths.get("claude")` is a non-empty string, emit `sessions_path = {_q(inert_paths["claude"])}` AFTER the `enabled = false` line (D-10 preserve-inert contract). When `inert_paths` is None (fresh init path) or the inert value is None/empty, the existing "omit when disabled" behavior is retained.
       - Symmetric for `[copilot]`.
       - The on-disk effect: `Config.load(tmp)` happily accepts a `sessions_path` when `enabled=false` — the pydantic model_validator only enforces `sessions_path` REQUIRED when `enabled=true` (not the inverse). Verify via the Plan 03 test (Task 2).

    5. In `_run_wizard` reconfigure branch, after collecting all answers but before render, build `inert_paths`:
       ```
       inert_paths = None
       if reconfigure and current:
           inert_paths = {
               "claude": current.get("claude_sessions_path") if not answers["claude_enabled"] else None,
               "copilot": current.get("copilot_sessions_path") if not answers["copilot_enabled"] else None,
           }
       rendered = _render_toml(answers, inert_paths=inert_paths)
       ```

    6. Log addition: `log.info("init.reconfigure_loaded_current", fields=sorted(current.keys()))` after `_load_current_for_reconfigure()` succeeds.
  </action>
  <verify>
    <automated>cd C:/Users/mihirheda/source/repos/work-journal &amp;&amp; python -c "from work_journal.cli.init import _load_current_for_reconfigure, _render_toml; out = _render_toml({'ado_org':'o','ado_project':'p','ado_user_email':'e@x','claude_enabled':False,'claude_sessions_path':None,'copilot_enabled':False,'copilot_sessions_path':None,'journal_output_dir':'\${OneDriveCommercial}/wj','journal_timezone':'UTC','schedule_daily_time':'17:30','catchup_window_days':7}, inert_paths={'claude':'C:/old/claude','copilot':None}); import tomllib; p = tomllib.loads(out); assert p['claude']['enabled'] is False; assert p['claude']['sessions_path'] == 'C:/old/claude', 'inert claude path should be preserved'; assert 'sessions_path' not in p['copilot'], 'no inert copilot path means standard omit'; print('inert OK')"</automated>
    <automated>cd C:/Users/mihirheda/source/repos/work-journal &amp;&amp; ruff check src/work_journal/cli/init.py</automated>
  </verify>
  <acceptance_criteria>
    - `_load_current_for_reconfigure` is exported from `work_journal.cli.init`
    - `_load_current_for_reconfigure` returns a flat dict with all 12 keys per <interfaces> when given a valid config; raises `WizardAborted` when config absent
    - `_load_current_for_reconfigure` recovers the LITERAL UNRESOLVED `journal_output_dir` template string (not the resolved Path) — verify via a test where the on-disk file contains `${OneDriveCommercial}/...` and the returned dict's `journal_output_dir` equals that exact string
    - `_render_toml(..., inert_paths={"claude": "C:/old", "copilot": None})` emits `[claude] enabled = false` followed by `sessions_path = "C:/old"`, and `[copilot] enabled = false` with NO `sessions_path` line
    - `_render_toml(...)` without `inert_paths` (or with all None) retains Plan 02's omit-on-disabled behavior unchanged (regression-test via Plan 02's `test_claude_disabled_omits_sessions_path` still passing)
    - `cmd_init(run_id, reconfigure=True)` no longer raises NotImplementedError; routes through `_load_current_for_reconfigure` + `_run_wizard`
    - `ruff check src/work_journal/cli/init.py` exits 0
    - All Plan 02 tests still pass (no regression): `pytest tests/cli/test_init_wizard.py -x -v`
    - REVISION-2 EXPLICIT REGRESSION: `test_claude_disabled_omits_sessions_path` (from Plan 02) passes unchanged after the `_render_toml` signature extension — the new `inert_paths` kwarg defaults to `None`, preserving the fresh-init omit-on-disabled behavior. Verified by running `pytest tests/cli/test_init_wizard.py::test_claude_disabled_omits_sessions_path -x -v` and confirming exit 0.
  </acceptance_criteria>
  <done>
    `--reconfigure` is functional in production code; D-10 inert-path preservation correctly distinguishes the reconfigure path from fresh init.
  </done>
</task>

<task type="auto" tdd="true">
  <name>Task 2: Reconfigure tests + D-10 inert-path test + SC #1 init→doctor E2E test</name>
  <files>
    tests/cli/test_init_wizard.py
  </files>
  <read_first>
    src/work_journal/cli/init.py
    src/work_journal/cli/doctor.py
    tests/cli/test_init_wizard.py
    tests/cli/test_doctor_effective_config.py
    tests/conftest.py
    .planning/phases/07-init-wizard/07-CONTEXT.md
  </read_first>
  <behavior>
    Add 4 tests to the existing `tests/cli/test_init_wizard.py` (do NOT create a new file — keep the wizard test surface in one module per Plan 02's structure):

    1. `test_reconfigure_pre_fills_current_values` (INIT-06 + D-09):
       - Pre-seed a valid `config.toml` with known values via the helper from `test_doctor_effective_config.py` (or build inline; see <interfaces>)
       - Build a FakeQuestionary that, for each text/select prompt, records the `default=` kwarg and the prompt label as a side-effect (use a `_RecordingPrompt` variant)
       - Script answers as the current values (simulating "hit Enter on every prompt")
       - Monkeypatch `_probe_ado` to no-op
       - Run `cmd_init(run_id="t", reconfigure=True)`
       - Assert: each recorded label contains the substring `[current: <value>]` for the corresponding field
       - Assert: each recorded `default=` value equals the on-disk current value
       - Assert: written config exists and matches the pre-seeded values (round-trip — hit-enter changes nothing)

    2. `test_reconfigure_flip_claude_enabled_preserves_inert_sessions_path` (D-10):
       - Pre-seed config with `claude.enabled = true` and `claude.sessions_path = "/path/that/exists"` (use `tmp_path` subdir, mkdir it)
       - Script answers: keep ADO triple, flip claude `enabled` to "No" (answer "No" at the claude_enabled prompt), keep copilot, keep journal, keep tz, keep schedule, keep catchup
       - Run `cmd_init(run_id="t", reconfigure=True)`
       - Re-read the written config raw text; assert it contains `[claude]` table with `enabled = false` AND `sessions_path = "/path/that/exists"` (forward-slash normalized)
       - Load via `Config.load()`; assert `cfg.claude.enabled is False` and `cfg.claude.sessions_path == Path("/path/that/exists")` (the pydantic model accepts the inert path)

    3. `test_reconfigure_always_validates_kept_values` (D-11):
       - Pre-seed config with a valid `journal.timezone = "UTC"`
       - Pre-seed `_probe_ado` mock that always succeeds (validates ADO triple gets re-probed even on keep)
       - Use the recording FakeQuestionary
       - Run reconfigure with hit-enter answers
       - Assert: `_probe_ado` was called at least once (validates D-11 — ADO probe fires even when org is unchanged). Use `unittest.mock.MagicMock` for the patched `_probe_ado` to count calls.
       - Additionally: assert that `ZoneInfo(returned_tz)` succeeds (proxy for "validator ran")

    5. `test_reconfigure_threads_bool_as_yes_no` (REVISION-2 per checker warning 2 — cross-plan coercion contract): pre-seed a valid config with `claude.enabled = false`. Call `_load_current_for_reconfigure()` directly; assert the returned dict has `current["claude_enabled"] == "No"` (NOT `False`) and `current["catchup_window_days"] == "7"` (NOT `7`). Then call `_prompt_claude_enabled(current="No")` via a recording FakeQuestionary; assert the questionary `default=` kwarg received was the string `"No"` (not bool `False`). This proves the coercion happens caller-side and the helper accepts the questionary-native shape.

    4. `test_init_then_doctor_green` (ROADMAP SC #1 E2E):
       - Use `fake_onedrive` fixture (sets `OneDriveCommercial`)
       - Use `tmp_state_dir` fixture (APPDATA isolation + state dir)
       - Monkeypatch `Path.home` to `tmp_state_dir` so default claude/copilot paths can be created
       - Pre-create the claude + copilot path subdirs
       - Monkeypatch `work_journal.cli.init._probe_ado` to no-op
       - Monkeypatch `work_journal.auth.get_token` to return a fake token string (so doctor's own ADO check inside `cmd_doctor` doesn't try a real call) — and monkeypatch `httpx.get` to return a 200 response for the connectionData URL (use `respx` if simpler; respx is already a dev dep per pyproject)
       - Monkeypatch `shutil.which("copilot")` to return a fake path so the Copilot CLI doctor check passes
       - Monkeypatch any other doctor-side network calls (Graph probe) as needed
       - Run `cmd_init(run_id="r1")` with HAPPY_PATH_ANSWERS (FakeQuestionary)
       - Assert `cmd_init` returns 0
       - Run `cmd_doctor(run_id="r2", test_notify=False, as_json=True)`
       - Assert `cmd_doctor` returns 0 (i.e., all doctor checks green per SC #1)
       - REVISION-2 (checker warning 5): the `cmd_doctor` invocation is NON-NEGOTIABLE. SC #1 demands doctor-green, not config-load-green. Mock all external dependencies — DO NOT downscope. If a dependency proves unmockable during execution, escalate via checkpoint.
  </behavior>
  <action>
    Append the 4 tests to `tests/cli/test_init_wizard.py`. Reuse `FakeQuestionary` and `HAPPY_PATH_ANSWERS` from Plan 02. Add new helpers:

    - `_RecordingPrompt` dataclass with `unsafe_ask()` that returns the answer AND records `(label, default)` into a shared list — for the pre-fill assertion test
    - `_RecordingFakeQuestionary` class that wraps FakeQuestionary and exposes `.recorded: list[tuple[str, str]]` (label, default) for each prompt invocation
    - Module-level helper `_write_seed_config(tmp_state_dir: Path, **overrides) -> Path` that builds a TOML string from a default template + overrides and writes it to `default_config_path()` — borrow the pattern from `tests/cli/test_doctor_effective_config.py` `_write_config` helper

    For the `test_init_then_doctor_green` test, use `respx` for HTTP mocking (already a dev dep): `respx.get("https://dev.azure.com/myorg/_apis/connectionData").mock(return_value=httpx.Response(200, json={"authenticatedUser":{"providerDisplayName":"test"}}))`. Also mock the Graph `/me` probe. Wrap the test in `@respx.mock` decorator.

    REVISION-2 (checker warning 5): NO FALLBACK PERMITTED. ROADMAP Phase 7 SC #1 requires "...immediately makes `work-journal doctor` green" — `Config.load()` succeeding is necessary but NOT sufficient. The test MUST invoke `cmd_doctor(run_id="r2", test_notify=False, as_json=True)` and assert exit code 0. All external dependencies (ADO connectionData probe via `respx`, OneDrive resolution via `fake_onedrive` fixture, Copilot CLI presence via `shutil.which` monkeypatch, az token via `work_journal.auth.get_token` monkeypatch, any Graph probes) MUST be mocked at their boundaries. If during execution the executor finds an external dependency that cannot be cleanly mocked, escalate via `checkpoint:decision` — DO NOT silently downscope to a `Config.load()`-only assertion. The full doctor invocation IS the SC #1 acceptance gate.
  </action>
  <verify>
    <automated>cd C:/Users/mihirheda/source/repos/work-journal &amp;&amp; python -m pytest tests/cli/test_init_wizard.py -x -v</automated>
    <automated>cd C:/Users/mihirheda/source/repos/work-journal &amp;&amp; python -m pytest tests/ -x -q 2>&amp;1 | tail -10</automated>
  </verify>
  <acceptance_criteria>
    - `pytest tests/cli/test_init_wizard.py -x -v` exits 0 with 19+ tests passing (Plan 02's 14+ plus 4 reconfigure/E2E tests plus 1 coercion-contract test added in revision-2)
    - Full suite `pytest tests/ -x -q` green
    - `test_reconfigure_pre_fills_current_values`: at least 5 recorded prompts have non-empty `default=` values matching the pre-seeded config
    - `test_reconfigure_pre_fills_current_values`: at least 5 recorded labels contain the substring `[current: `
    - `test_reconfigure_flip_claude_enabled_preserves_inert_sessions_path`: written file's `[claude]` section is `enabled = false` AND contains `sessions_path` (inert preservation — D-10)
    - `test_reconfigure_flip_claude_enabled_preserves_inert_sessions_path`: `Config.load()` on the written file succeeds (validates pydantic accepts the inert path)
    - `test_reconfigure_always_validates_kept_values`: `_probe_ado` MagicMock has `call_count >= 1` after hit-enter reconfigure (D-11 proof)
    - `test_init_then_doctor_green` (REVISION-2 — no fallback): `cmd_init` happy-path returns 0, then `cmd_doctor(run_id="r2", test_notify=False, as_json=True)` returns 0 with all external deps mocked at their boundaries (ADO probe via respx, az token via monkeypatch, Copilot CLI via shutil.which monkeypatch, OneDrive via fake_onedrive). NO `Config.load`-only fallback permitted (checker warning 5 closed). If mocking is infeasible, executor escalates via checkpoint — does NOT silently downscope.
    - No regression: all Plan 01 + Plan 02 tests still pass
  </acceptance_criteria>
  <done>
    INIT-06 fully covered: pre-fill works, flip-enabled preserves inert paths, every field re-validates. SC #1 round-trip from wizard to doctor-green config is proven in automated form (or documented as a manual smoke gate at phase wrap).
  </done>
</task>

</tasks>

<threat_model>
## Trust Boundaries

| Boundary | Description |
|----------|-------------|
| On-disk `config.toml` → wizard reconfigure path | Existing config could be tampered with between wizard runs (e.g., user hand-edits, malware modifies); wizard re-parses via tomllib + pydantic before pre-filling |
| Wizard render with `inert_paths` → on-disk TOML | Inert paths from old config are written verbatim to new config; if the old path string was malicious, it would persist |

## STRIDE Threat Register

| Threat ID | Category | Component | Disposition | Mitigation Plan |
|-----------|----------|-----------|-------------|-----------------|
| T-07-10 | Tampering | `_load_current_for_reconfigure` reads on-disk config | mitigate | Uses the same `Config.load()` path as the runtime — pydantic + tomllib reject malformed input. Raw TOML re-read for `journal.output_dir` recovery uses `tomllib.loads()` (safe parser). Acceptance: test `test_reconfigure_aborts_on_corrupt_config` (add if scope permits — out of scope if Plan 02's `_load_current_for_reconfigure` already raises cleanly on `ConfigInvalid`/`ConfigMissing`). |
| T-07-11 | Information disclosure | Inert `sessions_path` written into new config | accept | Inert path is the user's OWN previous setting; preservation is the documented D-10 behavior. No new exposure. |
| T-07-12 | Tampering | `_render_toml` with attacker-controlled `inert_paths` | mitigate | `inert_paths` is only ever populated from `_load_current_for_reconfigure` (which loads from the user's APPDATA — same trust as the runtime). `_q()` helper still quotes/normalizes; no shell injection vector. |
</threat_model>

<verification>
- `pytest tests/cli/test_init_wizard.py -x -v` → ≥ 18 tests pass
- `pytest tests/ -x -q` → full suite green
- `ruff check src/work_journal/cli/init.py tests/cli/test_init_wizard.py` → exits 0
- Manual smoke (phase wrap, not in CI):
  - On Mihir's machine, run `work-journal init` from scratch → walk wizard → confirm config written → `work-journal doctor` exits 0
  - `work-journal init --reconfigure` → confirm each prompt shows `[current: X]` → hit Enter on all → confirm config unchanged on disk (byte-diff)
  - `work-journal init --reconfigure` → flip claude `enabled` y→n → confirm new config has `enabled = false` AND retains old `sessions_path`
</verification>

<success_criteria>
- INIT-06 fully implemented and tested (no-clobber default already in Plan 02; this plan adds --reconfigure walk with pre-fill, flip-enabled inert preservation, always-validate)
- D-09 (`[current: X]` label + questionary `default=`) proven by `test_reconfigure_pre_fills_current_values`
- D-10 (flip-enabled inert preservation) proven by `test_reconfigure_flip_claude_enabled_preserves_inert_sessions_path`
- D-11 (always-validate on reconfigure) proven by `test_reconfigure_always_validates_kept_values`
- ROADMAP SC #1 (init → doctor green) proven by `test_init_then_doctor_green` (full or "lite" form)
- All 6 INIT requirement IDs are now satisfied across Plan 01 (INIT-05 drift gate) + Plan 02 (INIT-01..05 + D-15) + Plan 03 (INIT-06)
- Cross-plan coercion contract proven by `test_reconfigure_threads_bool_as_yes_no` (revision-2 checker warning 2 closed)
- SC #1 enforced as full `cmd_doctor` invocation (revision-2 checker warning 5 closed — no fallback path)
- Plan 02 regression `test_claude_disabled_omits_sessions_path` still green after `_render_toml` signature extension (revision-2 checker warning 4 closed)
- No regression in existing 331+ tests
</success_criteria>

<output>
After completion, create `.planning/phases/07-init-wizard/07-03-SUMMARY.md` summarizing:
- `cli/init.py` size delta (lines added for `_load_current_for_reconfigure` + render extension + cmd_init branch)
- Test count delta (+4 tests)
- Confirm all 6 INIT requirement IDs (INIT-01..06) have automated test coverage (cite the test name for each)
- Note the manual-smoke gate for phase wrap (run `work-journal init` and `--reconfigure` on Mihir's real laptop before declaring Phase 7 complete)
- Surface any deviations from D-10 inert-preservation behavior (e.g., if pydantic actually rejects inert `sessions_path` with `enabled=false` and we had to adjust)
</output>
