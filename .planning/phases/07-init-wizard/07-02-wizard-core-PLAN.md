---
phase: 07-init-wizard
plan: 02
type: execute
wave: 2
depends_on: [07-01]
files_modified:
  - src/work_journal/cli/init.py
  - src/work_journal/sources/registry.py
  - tests/cli/test_init_wizard.py
  - tests/sources/test_registry_enabled_filter.py
autonomous: true
requirements: [INIT-01, INIT-02, INIT-03, INIT-04, INIT-05]
requirements_addressed: [INIT-01, INIT-02, INIT-03, INIT-04, INIT-05]
tags: [init-wizard, interactive-prompts, atomic-write, questionary, ado-probe]

must_haves:
  truths:
    - "Running `work-journal init` walks the 9-step prompt sequence in INIT-01 order (ADO org → project → email → claude.enabled[+path] → copilot.enabled[+path] → journal.output_dir → timezone → schedule.daily_time → catchup.window_days), then writes config.toml atomically"
    - "When user answers 'no' to claude.enabled, the written config contains `enabled = false` and OMITS `sessions_path` from the [claude] section (per D-07 + Phase 6 D-05 inert-vs-omit contract)"
    - "ADO probe failure (httpx error or AuthExpired) re-prompts the ADO triple up to 3 times (D-04) then raises with a remediation message naming `az login`"
    - "An unparseable IANA timezone re-prompts (no fuzzy-match, no auto-suggest per D-08)"
    - "If the resolved journal output dir does not exist on disk, wizard prompts `Create [path]? (Y/n)` (default yes); on yes mkdir, on no re-prompts for an alternative path (D-06)"
    - "Wizard writes config.toml ATOMICALLY: in-memory accumulation → render → temp file with `.tmp.{pid}` sibling → fsync → `Config.load(path=tmp)` final-gate validation → `os.replace` → never a partial file (D-14)"
    - "At wizard start, `%APPDATA%/work-journal/` directory is mkdir-p'd silently AND any stale `config.toml.tmp.*` siblings are unlinked (D-16)"
    - "Ctrl-C / KeyboardInterrupt at any prompt prints `Aborted, no config written` to stderr and exits with code 1; no draft file remains on disk (D-15)"
    - "`work-journal init --write-default` reads the template via `importlib.resources` and writes it atomically to `default_config_path()`, skipping all prompts; refuses to overwrite an existing config (returns 0 with hint per Research Open Q 3)"
    - "`journal.output_dir` is WRITTEN as the literal template string `${OneDriveCommercial}/work-journal` (or user-entered template), never the env-resolved absolute path (Pitfall 4)"
    - "Windows paths in the rendered TOML use forward-slashes (Pitfall 8 — never `\\U`/`\\u` escape risks)"
    - "Wizard uses `.unsafe_ask()` on EVERY questionary prompt, never `.ask()` (Pitfall 1)"
    - "Module-level `import questionary` (not `from questionary import text`) so tests can monkeypatch `work_journal.cli.init.questionary` (Pitfall 5)"
    - "journal.timezone is ALWAYS written as a non-empty string: _prompt_timezone defaults to tzlocal.get_localzone_name() so the emitted line is `timezone = \"<non-empty>\"`, never `timezone = \"\"` (revision-2 pin per checker warning 3)"
    - "Cross-plan contract for prompt helpers (Plan 02 -> Plan 03 reconfigure handoff): each `_prompt_*` accepts and returns the questionary-native shape — `str` for text prompts, choice-string ('Yes'/'No') for select prompts, validated `str` digits for catchup. Reconfigure callers (Plan 03 `_load_current_for_reconfigure`) MUST coerce native pydantic types (bool->'Yes'/'No', int->str) before passing as `current=`. Helpers stay simple (revision-2 contract per checker warning 2)."
    - "INIT-02 RUNTIME contract (ROADMAP Phase 7 SC #3): `work_journal.sources.registry.build_sources(cfg)` returns ONLY enabled sources — when `cfg.claude.enabled is False`, the returned dict has NO 'claude' key (symmetric for copilot). The harvest loop never invokes a disabled source, and NO `fetch_status='failed'` is produced. A structured log event `sources.registry.skipped_disabled_source` is emitted per filtered source."
  artifacts:
    - path: "src/work_journal/cli/init.py"
      provides: "cmd_init entry, all _prompt_* helpers, _probe_ado, _render_toml, _write_config_atomic, _emit_default_template"
      min_lines: 200
    - path: "tests/cli/test_init_wizard.py"
      provides: "FakeQuestionary harness + unit/integration tests for INIT-01..05 + D-15"
      contains: "class FakeQuestionary"
    - path: "src/work_journal/sources/registry.py"
      provides: "build_sources(cfg) honors cfg.<source>.enabled by omitting disabled sources from the returned dict (INIT-02 runtime contract; SC #3)"
    - path: "tests/sources/test_registry_enabled_filter.py"
      provides: "test_disabled_source_skipped_silently_at_runtime — proves disabled Claude source is filtered BEFORE harvest, producing NO fetch_status=failed"
  key_links:
    - from: "src/work_journal/cli/init.py:_probe_ado"
      to: "src/work_journal/cli/bootstrap.py:ADO_PROBE_URL_TEMPLATE"
      via: "imported constant (NOT redefined — Pitfall 3)"
      pattern: "from work_journal.cli.bootstrap import ADO_PROBE_URL_TEMPLATE, PROBE_TIMEOUT_SEC"
    - from: "src/work_journal/cli/init.py:_write_config_atomic"
      to: "src/work_journal/config.py:Config.load"
      via: "final-gate validation on the temp file before os.replace"
      pattern: "Config.load(path=tmp)"
    - from: "src/work_journal/cli/init.py:default_config_path"
      to: "src/work_journal/config.py:default_config_path"
      via: "import (NOT direct platformdirs call — Pitfall: defeats tmp_state_dir fixture monkeypatching)"
      pattern: "from work_journal.config import default_config_path"
---

<objective>
Implement the interactive wizard core. Replaces the Plan 01 stub in `src/work_journal/cli/init.py` with the full prompt walk, atomic write, ADO probe loop, `--write-default` template emission, and Ctrl-C abort handling. Covers INIT-01..05 + D-15.

`--reconfigure` (INIT-06) is deferred to Plan 03 — this plan's `cmd_init` accepts the `reconfigure` keyword but raises NotImplementedError when set (Plan 03 wires it).

Output:
- `src/work_journal/cli/init.py` replaces Plan 01 stub with production wizard
- `tests/cli/test_init_wizard.py` exercises happy path, per-prompt validators, ADO probe retry exhaustion, journal-dir create-prompt, atomic-write contract, Config.load round-trip, `--write-default` emission, existing-config no-clobber, and Ctrl-C abort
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
@.planning/phases/07-init-wizard/07-01-foundation-PLAN.md
@src/work_journal/config.py
@src/work_journal/cli/bootstrap.py
@src/work_journal/cli/doctor.py
@src/work_journal/state/store.py
@src/work_journal/journal/writer.py
@src/work_journal/exceptions.py
@src/work_journal/auth.py
@src/work_journal/cli/init.py
@tests/conftest.py
@tests/cli/test_doctor_effective_config.py

<interfaces>
<!-- Inputs the wizard consumes (already in-repo from earlier phases) -->

From src/work_journal/cli/bootstrap.py (Pitfall 3 — IMPORT, do not redefine):
  ADO_PROBE_URL_TEMPLATE: str = "https://dev.azure.com/{org}/_apis/connectionData?api-version=7.1-preview.1"
  PROBE_TIMEOUT_SEC: float = 15.0

From src/work_journal/auth.py:
  ADO_RESOURCE: str   (the GUID 499b84ac-1321-427f-aa17-267ca6975798/.default)
  get_token(resource: str) -> str   (raises AuthExpired)

From src/work_journal/config.py:
  default_config_path() -> Path   (returns %APPDATA%/work-journal/config.toml; honors tmp_state_dir fixture)
  Config.load(path: Path | None = None) -> Config   (raises ConfigMissing | ConfigInvalid | MissingEnvVar)
  CONFIG_FILENAME: str = "config.toml"

From src/work_journal/exceptions.py:
  AuthExpired, ConfigMissing, ConfigInvalid, MissingEnvVar, WorkJournalError

From src/work_journal/cli/doctor.py:
  Reference implementation of TOML hand-render: `_format_effective_config(cfg) -> str` at doctor.py:164-208. Wizard's `_render_toml(answers: dict) -> str` lifts the same `_q` and `_b` helpers and the same section ordering.

Atomic write pattern (src/work_journal/state/store.py:78-89):
  target.parent.mkdir(parents=True, exist_ok=True)
  tmp = target.with_name(f"{target.name}.tmp.{os.getpid()}")
  with open(tmp, "w", encoding="utf-8", newline="\n") as f:
      f.write(payload); f.flush(); os.fsync(f.fileno())
  os.replace(tmp, target)

Test fixtures (tests/conftest.py):
  tmp_state_dir (lines 11-28): monkeypatches platformdirs.user_data_dir, user_log_dir, user_config_dir to tmp_path subdirs
  fake_onedrive (lines 88-94): sets OneDriveCommercial env var to a tmp dir (REQUIRED whenever the wizard renders ${OneDriveCommercial}/... and runs Config.load gate — Pitfall 6)

questionary 2.1.1 surface used:
  questionary.text(label: str, default: str = "", validate: Callable[[str], bool | str] | None = None) -> Question
  questionary.select(label: str, choices: list[str], default: str | None = None) -> Question
  questionary.confirm(label: str, default: bool = True) -> Question
  Question.unsafe_ask() -> Any   (raises KeyboardInterrupt on Ctrl-C — MUST use this, NOT .ask())
</interfaces>
</context>

<tasks>

<task type="auto" tdd="true">
  <name>Task 1: Implement cli/init.py — prompt helpers, render, atomic write, cmd_init dispatch</name>
  <files>
    src/work_journal/cli/init.py
  </files>
  <read_first>
    src/work_journal/cli/init.py
    src/work_journal/cli/bootstrap.py
    src/work_journal/cli/doctor.py
    src/work_journal/config.py
    src/work_journal/state/store.py
    src/work_journal/journal/writer.py
    src/work_journal/exceptions.py
    src/work_journal/auth.py
    .planning/phases/07-init-wizard/07-RESEARCH.md
    .planning/phases/07-init-wizard/07-PATTERNS.md
    .planning/phases/07-init-wizard/07-CONTEXT.md
  </read_first>
  <behavior>
    1. `cmd_init(run_id, *, write_default=False, reconfigure=False) -> int` is the entry point.
       - If `reconfigure=True`: raise NotImplementedError("Plan 03 implements --reconfigure"). Plan 03 replaces this branch.
       - If `write_default=True`: route to `_emit_default_template()`. Per Research Open Q 3: refuse to overwrite an existing config; print hint "config exists at <path>; use `init --reconfigure` to overwrite" and return 0. Otherwise atomically write the template and return 0.
       - Else: route to `_run_wizard(reconfigure=False, current=None)`.
    2. `_emit_default_template()` reads the template via `importlib.resources.files("work_journal.resources.config").joinpath("default.toml.template").read_text(encoding="utf-8")`, then writes atomically using the same `_write_config_atomic` helper. Distinction from the wizard path: the template emission BYPASSES the `Config.load` final-gate because the template contains placeholder values like `"your-ado-org"` that won't pass the ADO probe but DO pass the pydantic schema — but the placeholder `output_dir` value `${OneDriveCommercial}/work-journal` will trigger MissingEnvVar on machines without that var set. Implementation choice: do NOT call `Config.load(tmp)` on template-emission path; the user is expected to edit the template and re-run `work-journal doctor` per INIT-05.
    3. `_run_wizard(reconfigure: bool, current: dict | None) -> int` orchestrates:
       a. Silent `mkdir -p` of `default_config_path().parent` (D-16)
       b. Unlink any stale `{CONFIG_FILENAME}.tmp.*` siblings (D-16)
       c. Check `default_config_path().exists()` — if yes AND not reconfigure → print "config exists at <path>; use `init --reconfigure` to overwrite" and return 0 (INIT-06 no-clobber for plain `init`; Plan 03 may refactor)
       d. Walk the 9 prompts in INIT-01 order, accumulating into `answers: dict[str, Any]`
       e. (Optional Discretion item from CONTEXT — recommended) print a final TOML-shaped summary block, then `questionary.confirm("Proceed?", default=True).unsafe_ask()`; if False → print "Aborted, no config written" and return 1
       f. `rendered = _render_toml(answers)`
       g. `_write_config_atomic(rendered)` (which includes the `Config.load(tmp)` final-gate per D-14)
       h. Print "Config written to <path>. Run `work-journal doctor` to verify." and return 0
    4. Each `_prompt_*` helper uses `questionary.X(...).unsafe_ask()` (Pitfall 1). Helpers:
       - `_prompt_ado_org(current=None) -> str`: questionary.text; validator rejects empty / contains `/` or space
       - `_prompt_ado_project(current=None) -> str`: questionary.text; validator rejects empty (allow spaces — project names can have them)
       - `_prompt_ado_user_email(current=None) -> str`: questionary.text; validator requires `@` in value
       - `_prompt_ado_with_probe(current: dict | None) -> dict` (composite): loops up to MAX_ADO_PROBE_RETRIES=3 (D-04 cap), each iteration asks org/project/email and then calls `_probe_ado(org)`. On success returns the dict. On exhaustion raises a `WorkJournalError` subclass (define `WizardAborted(WorkJournalError)` locally OR reuse `AuthExpired`/`ConfigInvalid` if semantically right — prefer a new local exception so it routes through the central WorkJournalError handler at cli/__init__.py:231)
       - `_prompt_claude_enabled(current=None) -> bool`: questionary.select with choices `["Yes", "No"]`; default "Yes" per CONTEXT.md §specifics; map to bool
       - `_prompt_claude_path(current=None) -> str`: questionary.text; default `str(Path.home() / ".claude/projects")` per Discretion item; validator requires path exists (`Path(value).expanduser().exists()`); D-06 contract: sessions paths must already exist (re-prompt only — no offer to create)
       - `_prompt_copilot_enabled` / `_prompt_copilot_path`: symmetric to claude; default path `str(Path.home() / ".copilot/session-state")`
       - `_prompt_journal_output_dir(current=None) -> str`: questionary.text; default `"${OneDriveCommercial}/work-journal"` (D-05 literal template); on each entered value: expand `${VAR}` via `os.path.expandvars` (note: works for `${VAR}` on Windows in Python 3.x); if expansion fails (i.e. literal `${VAR}` still present after expand because env var is unset) → re-prompt with explicit "env var <NAME> not set; either define it or enter an absolute path"; if resolved Path does not exist → `questionary.confirm(f"Create {resolved}? (Y/n)", default=True).unsafe_ask()`; on yes `mkdir(parents=True, exist_ok=True)`, on no re-prompt for an alternative (D-06). Return the LITERAL ENTERED STRING (the unresolved template) — never the resolved path (Pitfall 4).
       - `_prompt_timezone(current=None) -> str`: questionary.text; default `tzlocal.get_localzone_name()` (lazy import); validator runs `zoneinfo.ZoneInfo(value)` and returns the exception message on failure (no fuzzy-match per D-08)
       - `_prompt_schedule_time(current=None) -> str`: questionary.text; default `"17:30"`; validator regex `^([01]\d|2[0-3]):[0-5]\d$` (HH:MM zero-padded — Phase 8 awareness)
       - `_prompt_catchup_days(current=None) -> int`: questionary.text; default `"7"`; validator parses to int in `[1, 7]` (hard cap per PROJECT.md "Catch-up window: hard cap 7 days")
    5. `_probe_ado(org: str) -> None`: imports `ADO_PROBE_URL_TEMPLATE` and `PROBE_TIMEOUT_SEC` from `work_journal.cli.bootstrap` (Pitfall 3 — do NOT redefine). Calls `auth.get_token(auth.ADO_RESOURCE)`, then `httpx.get(url, headers={"Authorization": f"Bearer {token}"}, timeout=PROBE_TIMEOUT_SEC).raise_for_status()`. Lets `AuthExpired` and `httpx.HTTPError` propagate to the retry loop.
    6. `_render_toml(answers: dict) -> str`: hand-render mirroring `doctor._format_effective_config` (PATTERNS.md Pattern C):
       - Local `_q(v)` adds double-quotes + replaces `\` with `/` (Pitfall 8)
       - Local `_b(v)` returns lowercase `true`/`false`
       - Section order: `schema_version` (top-level), `[ado]`, `[claude]`, `[copilot]`, `[journal]`, `[schedule]`, `[catchup]`
       - Per-source: emit `enabled = ...`; emit `sessions_path = ...` ONLY when enabled=true (D-07 + Phase 6 D-05)
       - `journal.output_dir` rendered AS-IS (literal template string per Pitfall 4); `journal.timezone` always emitted as `_q(answers["journal_timezone"])`
       - `schema_version = 1` as the first line
    7. `_write_config_atomic(rendered_toml: str) -> Path`: mirror `state/store.py:78-89` PLUS the D-16 pre-write cleanup AND the D-14 `Config.load(tmp)` final-gate:
       ```
       target = default_config_path()
       target.parent.mkdir(parents=True, exist_ok=True)
       for stale in target.parent.glob(f"{target.name}.tmp.*"):
           try: stale.unlink()
           except OSError: pass
       tmp = target.with_name(f"{target.name}.tmp.{os.getpid()}")
       with open(tmp, "w", encoding="utf-8", newline="\n") as f:
           f.write(rendered_toml); f.flush(); os.fsync(f.fileno())
       try:
           Config.load(path=tmp)
       except Exception:
           try: tmp.unlink()
           except OSError: pass
           raise
       os.replace(tmp, target)
       return target
       ```
    8. Top-level `cmd_init` wraps the wizard walk in `try: ... except KeyboardInterrupt: print("Aborted, no config written", file=sys.stderr); return 1` (D-15). Do NOT catch `WorkJournalError`/`ConfigInvalid`/`MissingEnvVar` — let them propagate to the central handler in `cli/__init__.py:231` (PATTERNS.md Pattern E).
  </behavior>
  <action>
    Replace the Plan 01 stub `src/work_journal/cli/init.py` with the full implementation per the <behavior> block above. Module structure:

    1. Module docstring (mirror bootstrap.py:1-10 style): state purpose ("Interactive wizard for config.toml; INIT-01..06"), `from __future__ import annotations`, list which decisions cover which feature.
    2. Imports: stdlib (`os`, `sys`, `importlib.resources`, `re`, `zoneinfo`, `pathlib.Path`, `typing.Any`); third-party (`httpx`, `questionary` — module-level import per Pitfall 5); local (`work_journal.auth`, `work_journal.config.Config`, `work_journal.config.default_config_path`, `work_journal.cli.bootstrap.ADO_PROBE_URL_TEMPLATE`, `work_journal.cli.bootstrap.PROBE_TIMEOUT_SEC`, `work_journal.exceptions.WorkJournalError`, `work_journal.exceptions.AuthExpired`, `work_journal.obs.get_logger`).
    3. Module constants: `MAX_ADO_PROBE_RETRIES = 3` (D-04 cap).
    4. Local exception: `class WizardAborted(WorkJournalError): pass` (so it routes through the central WorkJournalError handler; named for clarity in log lines).
    5. Helpers in this order: `_q`, `_b`, `_render_toml`, `_write_config_atomic`, `_emit_default_template`, `_probe_ado`, `_prompt_ado_org`, `_prompt_ado_project`, `_prompt_ado_user_email`, `_prompt_ado_with_probe`, `_prompt_claude_enabled`, `_prompt_claude_path`, `_prompt_copilot_enabled`, `_prompt_copilot_path`, `_prompt_journal_output_dir`, `_prompt_timezone`, `_prompt_schedule_time`, `_prompt_catchup_days`, `_run_wizard`, `cmd_init`.
    6. Lazy import for `tzlocal` INSIDE `_prompt_timezone` (mirror config.py:204-207 pattern).
    7. Logging: use `log = get_logger(__name__)` at module top. Log key events: `log.info("init.start", reconfigure=..., write_default=...)`, `log.info("init.ado_probe_ok", org=...)`, `log.warning("init.ado_probe_failed", attempt=..., remaining=...)`, `log.info("init.config_written", path=str(target))`, `log.info("init.aborted_ctrl_c")`.

    Total expected size: ~280-330 lines. If it exceeds ~400 lines, consider extracting prompt helpers into a sibling module (out of scope for this plan unless it materializes).
  </action>
  <verify>
    <automated>cd C:/Users/mihirheda/source/repos/work-journal &amp;&amp; python -c "from work_journal.cli.init import cmd_init, _render_toml, _write_config_atomic, _probe_ado, MAX_ADO_PROBE_RETRIES, WizardAborted; assert MAX_ADO_PROBE_RETRIES == 3; print('symbols OK')"</automated>
    <automated>cd C:/Users/mihirheda/source/repos/work-journal &amp;&amp; python -c "import work_journal.cli.init as mod; assert hasattr(mod, 'questionary'), 'questionary must be module-level for monkeypatching'; print('lazy-import shape OK')"</automated>
    <automated>cd C:/Users/mihirheda/source/repos/work-journal &amp;&amp; python -c "from work_journal.cli.init import _render_toml; out = _render_toml({'ado_org':'org','ado_project':'proj','ado_user_email':'me@x.com','claude_enabled':True,'claude_sessions_path':'C:/a','copilot_enabled':False,'copilot_sessions_path':None,'journal_output_dir':'\${OneDriveCommercial}/work-journal','journal_timezone':'UTC','schedule_daily_time':'17:30','catchup_window_days':7}); import tomllib; p = tomllib.loads(out); assert p['schema_version']==1; assert p['claude']['enabled'] is True; assert 'sessions_path' in p['claude']; assert p['copilot']['enabled'] is False; assert 'sessions_path' not in p['copilot']; assert '\${OneDriveCommercial}' in out; assert '\\\\' not in out, 'backslash leaked into TOML'; print('render OK')"</automated>
    <automated>cd C:/Users/mihirheda/source/repos/work-journal &amp;&amp; ruff check src/work_journal/cli/init.py</automated>
  </verify>
  <acceptance_criteria>
    - `from work_journal.cli.init import cmd_init` succeeds
    - Module exposes (importable) symbols: `cmd_init`, `_run_wizard`, `_probe_ado`, `_render_toml`, `_write_config_atomic`, `_emit_default_template`, `MAX_ADO_PROBE_RETRIES`, `WizardAborted`
    - `questionary` is a module-level attribute on `work_journal.cli.init` (monkeypatchable via `monkeypatch.setattr("work_journal.cli.init.questionary", FakeQuestionary)`)
    - `_render_toml` output parses as valid TOML via `tomllib.loads()`
    - `_render_toml` output omits `sessions_path` when `enabled=False`, includes it when `enabled=True`
    - `_render_toml` output contains literal `${OneDriveCommercial}` when input has it (Pitfall 4)
    - `_render_toml` output contains NO backslashes (Pitfall 8 — verify via `'\\' not in out`)
    - `_probe_ado` imports `ADO_PROBE_URL_TEMPLATE` and `PROBE_TIMEOUT_SEC` from `work_journal.cli.bootstrap` (grep finds the import; constant NOT redefined locally)
    - `_write_config_atomic` performs the sequence: mkdir parent → glob+unlink stale tmps → open tmp → write → fsync → `Config.load(tmp)` → os.replace
    - `cmd_init(run_id, reconfigure=True)` raises NotImplementedError (Plan 03 replaces this branch)
    - `ruff check src/work_journal/cli/init.py` exits 0
  </acceptance_criteria>
  <done>
    Wizard module is feature-complete for INIT-01..05 + D-15 in production code; ready for Task 2 test coverage.
  </done>
</task>

<task type="auto" tdd="true">
  <name>Task 2: Test harness + INIT-01..05 + D-15 coverage in tests/cli/test_init_wizard.py</name>
  <files>
    tests/cli/test_init_wizard.py
  </files>
  <read_first>
    src/work_journal/cli/init.py
    tests/cli/test_doctor_effective_config.py
    tests/conftest.py
    .planning/phases/07-init-wizard/07-RESEARCH.md
    .planning/phases/07-init-wizard/07-PATTERNS.md
  </read_first>
  <behavior>
    Tests (each named to make INIT-NN mapping obvious):

    1. `test_wizard_happy_path_writes_expected_toml` (INIT-01, INIT-04): test setUp mkdirs the OneDrive subdir AND the claude/copilot session paths so all existence-check side-effects are deterministic (revision-2 — no confirm prompt in HAPPY_PATH_ANSWERS); all 9 prompts scripted with valid answers; FakeQuestionary returns answers in INIT-01 order; mocks `_probe_ado` to no-op; asserts `cmd_init` returns 0; asserts `default_config_path()` exists and parses; asserts every section + field is present with expected values; asserts no `.tmp.*` sibling files remain. EXPLICIT REVISION-2 ASSERTION: scan the raw rendered TOML text for the substring `timezone = "UTC"` (and verify `timezone = ""` does NOT appear) — proves _prompt_timezone never emits an empty string (checker warning 3).
    2. `test_claude_disabled_omits_sessions_path` (INIT-02 + D-07): user answers "No" to claude.enabled; asserts written `[claude]` table has `enabled = false` and NO `sessions_path` key; asserts copilot still has both (asymmetric per-source enabling works); `Config.load()` of the written file succeeds.
    3. `test_ado_probe_failure_reprompts_then_aborts` (INIT-03 + D-04): mock `_probe_ado` to always raise `httpx.HTTPError("simulated 401")`; script the FakeQuestionary with enough answers for 3 full ADO triple cycles; assert `cmd_init` raises `WizardAborted` (or returns non-zero — depends on whether top-level handler catches; verify by checking `pytest.raises(WizardAborted)`); assert no config file written; assert `_probe_ado` called exactly 3 times.
    4. `test_bad_timezone_reprompts` (INIT-03 + D-08): script answers where the first timezone answer is `"Not/A/Real_Zone"` and the second is `"UTC"`; assert wizard advances past the prompt (no abort, no further behavior change); assert written `journal.timezone == "UTC"`.
    5. `test_journal_dir_missing_create_yes` (INIT-03 + D-06) — REVISION-2: use `fake_onedrive` fixture; do NOT pre-mkdir the target subdir; build an answer list that INCLUDES the Y/n confirm slot set to True (this test owns the create-confirm path). Script wizard to enter `"${OneDriveCommercial}/work-journal-new"` (subdir that does not exist); the confirm prompt returns True; assert the directory is created and config written with the LITERAL template string (not resolved). Parametrization is per-test (path-missing answer list is local to tests #5/#6, not shared via HAPPY_PATH_ANSWERS).
    6. `test_journal_dir_missing_create_no_reprompts` (D-06): same setup but Y/n returns False; second journal_output_dir answer is a path that DOES exist (e.g. `str(tmp_path)`); assert config written with the second answer; assert the first-attempted path was NOT created.
    7. `test_atomic_write_temp_then_replace` (INIT-04 + D-14): monkeypatch `os.replace` to record calls; run happy path; assert `os.replace` called exactly once with (`<config>.tmp.<pid>`, `<config>`) shape; assert the tmp file existed at time of os.replace call and was a sibling of target.
    8. `test_atomic_write_validation_failure_unlinks_tmp_no_replace` (INIT-04 final-gate): monkeypatch `Config.load` to raise `ConfigInvalid` once; run wizard with all valid answers; assert `os.replace` NOT called; assert no `.tmp.*` file remains in APPDATA dir; assert the original config (if pre-existing) is unchanged; assert `ConfigInvalid` propagates out of `cmd_init` (not caught).
    9. `test_wizard_output_loads_cleanly` (INIT-04 round-trip): happy-path wizard run; then `from work_journal.config import Config; cfg = Config.load(); assert cfg.ado.org == answers[0]; assert cfg.schedule.daily_time == "17:30"; ...`.
    10. `test_write_default_emits_template` (INIT-05): run `cmd_init(run_id="t", write_default=True)` with no existing config; assert `default_config_path()` exists; assert its content equals (byte-for-byte except for normalized line endings) the importlib-resources-loaded template; assert no `.tmp.*` sibling remains.
    11. `test_write_default_refuses_existing_config` (Research Open Q 3): pre-seed a `config.toml` at `default_config_path()`; run `cmd_init(run_id="t", write_default=True)`; assert return code 0; assert the existing file content is UNCHANGED (read before + after, compare bytes); assert stdout contains "config exists" hint.
    12. `test_existing_config_without_reconfigure_is_noop` (INIT-06 — partial coverage; Plan 03 extends): pre-seed config; run `cmd_init(run_id="t")` (no flags); assert return code 0; assert existing file unchanged; assert stdout contains the "use `init --reconfigure`" hint.
    13. `test_ctrl_c_aborts_cleanly` (D-15): script the FakeQuestionary to raise `KeyboardInterrupt` on the 3rd `unsafe_ask()` call (mid-wizard, after ADO answers); assert `cmd_init` returns 1; assert stderr contains `"Aborted, no config written"`; assert no config file at `default_config_path()`; assert no `.tmp.*` sibling.
    14. `test_stale_tmp_unlinked_at_start` (D-16): pre-create a fake stale tmp file at `default_config_path().parent / "config.toml.tmp.99999"`; run happy path; assert the stale tmp is gone after success; assert the new config exists.

    Harness:
    - `class FakeQuestionary` with `_ScriptedPrompt` dataclass per Research §Code Examples §"Fake questionary for tests" — lift verbatim. Constructor takes a `list[Any]` of pre-scripted answers; `.text/.select/.confirm` all return `_ScriptedPrompt(next(iter))`. `_ScriptedPrompt.unsafe_ask()` returns the answer. Add a `_KeyboardInterruptPrompt` variant whose `unsafe_ask` raises `KeyboardInterrupt` for the D-15 test.
    - Pytest fixture `mock_ado_probe(monkeypatch)`: by default monkeypatches `work_journal.cli.init._probe_ado` to a no-op `lambda org: None`. Tests that exercise the failure path override.
    - Always use `tmp_state_dir` (auto-monkeypatches APPDATA) + `fake_onedrive` (sets `OneDriveCommercial`) — both already exist in conftest.

    Test data — happy-path answer sequence (revision-2: deterministic, NO conditional confirm slot):
    ```
    HAPPY_PATH_ANSWERS = [
        "myorg", "MyProject", "test@example.com",            # 3 ADO
        "Yes", "<claude_path_str>",                            # claude enabled + path (test substitutes existing dir)
        "Yes", "<copilot_path_str>",                           # copilot enabled + path (test substitutes existing dir)
        "${OneDriveCommercial}/work-journal",                 # journal output dir (literal template)
        # NO Y/n create-confirm slot here — happy-path test MUST mkdir the OneDrive
        # subdir in setUp so the wizard's path-exists check passes silently (D-06 path).
        "UTC",                                                 # timezone
        "17:30",                                               # schedule
        "7",                                                   # catchup days (text input -> str)
        True,                                                  # final "Proceed? (Y/n)" if recommended summary is implemented
    ]
    ```
    REVISION-2 NOTE (checker warning 1): The conditional confirm-prompt slot was REMOVED from HAPPY_PATH_ANSWERS to eliminate iterator desync risk. The happy-path test MUST explicitly `mkdir -p` the OneDrive subdir (e.g. `(tmp_path / "OneDriveCommercial" / "work-journal").mkdir(parents=True, exist_ok=True)`) BEFORE invoking the wizard so the existence check in `_prompt_journal_output_dir` deterministically skips the "Create [path]? (Y/n)" confirm. The path-missing branch is covered by a SEPARATE parametrized test (`test_journal_dir_missing_create_yes` / `test_journal_dir_missing_create_no_reprompts`) which builds its own answer list with the confirm slot included.

    For the claude/copilot path validators: test must mkdir those paths too (or monkeypatch `Path.home` to a tmp dir whose `.claude/projects` and `.copilot/session-state` subdirs exist).
  </behavior>
  <action>
    Create `tests/cli/test_init_wizard.py` with the 14 tests + FakeQuestionary harness + `mock_ado_probe` fixture per the <behavior> block.

    Conventions:
    - `from __future__ import annotations` at top
    - One module-level constant `HAPPY_PATH_ANSWERS` (list[Any]) shared across happy-path tests; failure-path tests build their own answer lists
    - Use `monkeypatch.setattr("work_journal.cli.init.questionary", FakeQuestionary(answers))` (Pitfall 5 — module reference, not member)
    - Use `monkeypatch.setattr("work_journal.cli.init._probe_ado", lambda org: None)` for happy-path tests
    - Mock `Path.home()` to `tmp_state_dir` for tests that exercise the claude/copilot path validators (so default paths exist) — use `monkeypatch.setattr(Path, "home", lambda: tmp_state_dir)`
    - Capture stderr via `capsys.readouterr().err` for the D-15 abort message assertion
    - For `test_write_default_emits_template`: load expected text via `importlib.resources.files("work_journal.resources.config").joinpath("default.toml.template").read_text(encoding="utf-8")`, compare to `default_config_path().read_text(encoding="utf-8")` after normalizing line endings via `.replace("\\r\\n", "\\n")`

    Each test should be `< 40 lines` to remain readable. If a test grows beyond, consider extracting setup into a helper.
  </action>
  <verify>
    <automated>cd C:/Users/mihirheda/source/repos/work-journal &amp;&amp; python -m pytest tests/cli/test_init_wizard.py -x -v</automated>
    <automated>cd C:/Users/mihirheda/source/repos/work-journal &amp;&amp; python -m pytest tests/ -x -q 2>&amp;1 | tail -10</automated>
  </verify>
  <acceptance_criteria>
    - `pytest tests/cli/test_init_wizard.py -x -v` exits 0 with 14 tests passing (or more if test_atomic_write was split)
    - Full suite (`pytest tests/ -x -q`) total green; pre-Plan-07 baseline was 331 tests → new total ≥ 331 + drift-gate(Plan 01) + 14 = 346
    - No test exercises real `questionary` (no hang risk per Pitfall 2)
    - No test hits real network (no real ADO probe calls)
    - No test touches the user's real APPDATA (all use `tmp_state_dir` fixture)
    - `test_atomic_write_validation_failure_unlinks_tmp_no_replace` proves the D-14 final-gate semantics: temp file cleaned up on validation failure, no os.replace called
    - `test_ctrl_c_aborts_cleanly` proves the D-15 contract: stderr message + exit 1 + no draft file
    - `test_write_default_emits_template` proves INIT-05 emission path round-trips the template byte-for-byte
    - `test_existing_config_without_reconfigure_is_noop` proves the INIT-06 no-clobber default
  </acceptance_criteria>
  <done>
    Full test coverage for INIT-01..05 and D-15 lands; test_init_template_schema_parity (Plan 01) and test_init_wizard (this task) together verify INIT-05 from both directions (template content + emission path).
  </done>
</task>

<task type="auto" tdd="true">
  <name>Task 3: INIT-02 runtime — sources/registry.py honors enabled=false (REVISION-2 BLOCKER)</name>
  <files>
    src/work_journal/sources/registry.py
    tests/sources/test_registry_enabled_filter.py
  </files>
  <read_first>
    src/work_journal/sources/registry.py
    src/work_journal/sources/harvest.py
    src/work_journal/cli/run.py
    src/work_journal/config.py
    tests/sources/conftest.py
    tests/sources/test_harvest.py
  </read_first>
  <behavior>
    - `build_sources(cfg)` returns a dict containing ONLY enabled sources. ADO is always present (no `ado.enabled` flag — ADO is mandatory per the v1 contract). `claude` is included iff `cfg.claude.enabled is True`. `copilot` is included iff `cfg.copilot.enabled is True`.
    - Filtered (disabled) sources emit a single structured log event at INFO level: `sources.registry.skipped_disabled_source` with field `source=<name>` and `reason="enabled=false in config"`.
    - The harvest loop (`harvest_all` in sources/harvest.py) iterates the dict and therefore never sees a disabled source — no `Source.fetch` is invoked, no `FetchResult` is produced for it, and crucially NO `fetch_status="failed"` entry appears in the orchestrator's results.
    - `build_source(name, cfg)` (single-source lookup used by the `fetch` CLI subcommand) preserves existing ValueError behavior for unknown names. When `name` refers to a disabled source, it raises a clear `ValueError(f"source {name!r} is disabled in config; set [{name}].enabled = true to use it")` so the CLI surfaces it explicitly (single-source lookup is an explicit user ask — silent skip would be confusing).
  </behavior>
  <action>
    1. Edit `src/work_journal/sources/registry.py`:
       - Import `from work_journal.obs import get_logger`; add `log = get_logger(__name__)` at module level (mirror harvest.py pattern).
       - In `build_sources(cfg)`: build the full dict, then filter:
         ```
         all_sources = {
             "ado": AdoSource(org=cfg.ado.org),
             "claude": ClaudeSource(),
             "copilot": CopilotSource(),
         }
         enabled_flags = {"ado": True, "claude": cfg.claude.enabled, "copilot": cfg.copilot.enabled}
         result = {}
         for name, src in all_sources.items():
             if enabled_flags[name]:
                 result[name] = src
             else:
                 log.info("sources.registry.skipped_disabled_source", source=name, reason="enabled=false in config")
         return result
         ```
       - In `build_source(name, cfg)`: after the existing `V1_SOURCE_NAMES` check, check the enabled flag for claude/copilot and raise `ValueError` with the message above if disabled.
    2. Create `tests/sources/test_registry_enabled_filter.py` with these tests:
       - `test_disabled_source_skipped_silently_at_runtime` (THE BLOCKER TEST per VALIDATION.md): build a `Config` instance with `claude.enabled=False`, `copilot.enabled=True`. Call `build_sources(cfg)`. Assert: `"claude" not in result`, `"copilot" in result`, `"ado" in result`. Then call `harvest_all(window=(t0, t1), sources=result)` (use the existing harvest test fixture from tests/sources/test_harvest.py to fake the remaining sources OR monkeypatch CopilotSource.fetch / AdoSource.fetch to no-op FetchResult). Assert: `"claude" not in harvest_results` (proves the disabled source NEVER produced any FetchResult — not even one with fetch_status="failed"). Optionally capture log output (use `caplog` with `structlog` testing helper from existing test patterns) and assert the `sources.registry.skipped_disabled_source` event fired exactly once with `source="claude"`.
       - `test_both_local_sources_disabled_leaves_only_ado`: `claude.enabled=False`, `copilot.enabled=False`; assert `set(build_sources(cfg).keys()) == {"ado"}`; assert harvest produces only an ado result.
       - `test_build_source_disabled_name_raises_valueerror`: call `build_source("claude", cfg)` with `claude.enabled=False`; assert `ValueError` raised with message containing "disabled".
       - `test_enabled_sources_unaffected`: when both flags True, `build_sources(cfg)` returns all three keys (regression — preserves existing v1 contract).
    3. Use the existing Config fixture pattern from tests/sources/conftest.py (or build inline via the same pattern as tests/cli/test_doctor_effective_config.py). Mock external network/filesystem calls — these tests must run offline.
  </action>
  <verify>
    <automated>cd C:/Users/mihirheda/source/repos/work-journal &amp;&amp; python -m pytest tests/sources/test_registry_enabled_filter.py -x -v</automated>
    <automated>cd C:/Users/mihirheda/source/repos/work-journal &amp;&amp; python -m pytest tests/sources/ -x -q 2>&amp;1 | tail -5</automated>
    <automated>cd C:/Users/mihirheda/source/repos/work-journal &amp;&amp; python -c "from work_journal.sources.registry import build_sources; import inspect; src = inspect.getsource(build_sources); assert 'enabled' in src and 'skipped_disabled_source' in src, 'registry must filter by enabled flag and log skip'; print('registry contract OK')"</automated>
  </verify>
  <acceptance_criteria>
    - `tests/sources/test_registry_enabled_filter.py::test_disabled_source_skipped_silently_at_runtime` passes (BLOCKER — checker requirement_coverage closed)
    - `build_sources(cfg)` source code (verified via inspect) contains both `enabled` keying and the `sources.registry.skipped_disabled_source` log event
    - Harvest results dict (from `harvest_all`) contains NO key for any disabled source — proven by the test assertion `"claude" not in harvest_results` when `claude.enabled=False`
    - NO `FetchResult` with `fetch_status="failed"` is produced for a disabled source (this is the SC #3 contract — disabled sources are silently absent, not loudly failed)
    - `build_source("claude", cfg)` with `claude.enabled=False` raises `ValueError` with "disabled" in the message
    - Full sources test suite green; no regression in tests/sources/test_harvest.py or tests/sources/test_fetch_cli.py
    - `ruff check src/work_journal/sources/registry.py` exits 0
  </acceptance_criteria>
  <done>
    INIT-02 runtime side (SC #3) is now exercised by an automated test. `build_sources` filters at the registry boundary BEFORE the harvest loop sees the source, so a disabled source can never produce a `fetch_status="failed"` row.
  </done>
</task>

</tasks>

<threat_model>
## Trust Boundaries

| Boundary | Description |
|----------|-------------|
| User stdin → wizard prompts | Untrusted text input crosses here; flows into TOML output + ADO HTTP probe + file path operations |
| Wizard → `az` subprocess | `auth.get_token` shells out to `az`; org name flows into URL (not az command line); existing primitive (Phase 1) sanitizes |
| Wizard → file system (APPDATA) | Atomic write to `%APPDATA%/work-journal/config.toml` |
| Wizard → ADO HTTPS endpoint | `httpx.get` with bearer token to `dev.azure.com/{org}/_apis/connectionData` |

## STRIDE Threat Register

| Threat ID | Category | Component | Disposition | Mitigation Plan |
|-----------|----------|-----------|-------------|-----------------|
| T-07-04 | Tampering / Injection | User-entered ADO `org` flows into URL via `ADO_PROBE_URL_TEMPLATE.format(org=org)` | mitigate | `_prompt_ado_org` validator rejects values containing `/` or whitespace; ensures `org` is a single slug, eliminating URL-path injection risk. Acceptance criterion: validator regression test in Task 2 (`test_ado_org_rejects_slash_and_whitespace` — add as 15th test). |
| T-07-05 | Tampering / Path traversal | User-entered `sessions_path` / `output_dir` flows into Path operations + TOML output | mitigate | Path values are NEVER passed to a shell. `mkdir(parents=True, exist_ok=True)` and `Path.exists()` are the only filesystem operations; both are safe with arbitrary path strings. TOML output uses `_q()` quoting + forward-slash normalization (Pitfall 8). Acceptance criterion: `_render_toml` test ensures no backslash leaks. |
| T-07-06 | Information disclosure | ADO probe failure error message could leak bearer token if `httpx.HTTPError` stringifies the request | mitigate | `httpx.HTTPError.__str__` does NOT include headers by default; bearer token lives in `request.headers["Authorization"]` and is not formatted into the exception message. `_prompt_ado_with_probe` prints `str(e)` to stdout — verified by inspection. Wider mitigation: token-redaction processor in `structlog` setup (Phase 1 OBS-01) catches any logged token. |
| T-07-07 | Tampering / Race | Concurrent wizard invocations could clobber each other's `.tmp.{pid}` files | accept | Two wizard processes on the same machine is an absurd scenario for a one-shot setup CLI. PID-suffixed tmp file isolates pids; final `os.replace` is atomic at the filesystem layer. D-16 stale-cleanup runs at start of each run. |
| T-07-08 | Denial of service | Hostile ADO endpoint hangs the probe | mitigate | `PROBE_TIMEOUT_SEC = 15.0` (imported from bootstrap — already enforced). Wizard's retry loop caps at 3 attempts → 45 sec worst case. |
| T-07-09 | Information disclosure | Wizard writes `ado.user_email` (PII) to disk in plain text | accept | `config.toml` lives in user-owned `%APPDATA%/work-journal/` (per-user dir, NTFS ACL restricts to owner). Same trust model as state.json and the journal itself. No secret values written — emails are user's own and surfaced not hidden (per doctor.py docstring lines 10-13). |
</threat_model>

<verification>
- `pytest tests/cli/test_init_wizard.py -x -v` → 14+ tests pass
- `pytest tests/ -x -q` → full suite green (≥ 346 tests)
- `ruff check src/work_journal/cli/init.py tests/cli/test_init_wizard.py` → exits 0
- Manual smoke (deferred to Plan 03 + phase wrap): run `work-journal init` on Mihir's real laptop after Plan 03 lands; verify Ctrl-C produces clean abort + non-zero exit; verify happy-path produces a `doctor`-green config
- `python -c "from work_journal.cli.init import cmd_init; cmd_init('r', write_default=False)"` from a clean APPDATA → walks the wizard (manual; not in CI)
</verification>

<success_criteria>
- All Task 1 acceptance criteria pass (module shape + render + atomic write + probe import)
- All Task 2 acceptance criteria pass (14+ tests green covering INIT-01..05 + D-15)
- INIT-01: 9 prompts in order, scripted happy path test green
- INIT-02: `enabled=false` written without `sessions_path` (test #2 green)
- INIT-03: ADO probe failure, bad tz, missing journal dir all re-prompt or abort cleanly (tests #3, #4, #5, #6 green)
- INIT-04: Atomic write contract proven via temp+replace and validation-failure-no-replace tests (#7, #8); round-trip through Config.load proven (#9)
- INIT-05: `--write-default` writes template verbatim and refuses to overwrite (#10, #11); template-vs-schema parity already proven in Plan 01
- D-15: Ctrl-C abort proven (#13)
- D-16: Stale tmp cleanup proven (#14)
- T-07-04 mitigation verified by `_prompt_ado_org` validator test
- INIT-02 runtime (SC #3): `build_sources` filters disabled sources; `test_disabled_source_skipped_silently_at_runtime` green (revision-2 blocker closed)
- timezone never emitted as empty string: explicit assertion in `test_wizard_happy_path_writes_expected_toml`
- Cross-plan handoff contract documented in must_haves.truths so Plan 03 caller coercion is anchored
</success_criteria>

<output>
After completion, create `.planning/phases/07-init-wizard/07-02-SUMMARY.md` summarizing:
- New `cli/init.py` module size (lines) + symbol map
- Test count delta (+14 tests minimum)
- Confirm `cmd_init(reconfigure=True)` raises NotImplementedError so Plan 03 has a clear handoff
- Surface any decisions made under Claude's Discretion (e.g., final "Proceed?" confirm — implemented or not, with rationale)
- Note: `INIT-06` is only partially landed (no-clobber default works; `--reconfigure` is Plan 03)
</output>
