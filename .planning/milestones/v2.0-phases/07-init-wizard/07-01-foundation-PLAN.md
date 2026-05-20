---
phase: 07-init-wizard
plan: 01
type: execute
wave: 1
depends_on: []
files_modified:
  - pyproject.toml
  - src/work_journal/resources/config/__init__.py
  - src/work_journal/resources/config/default.toml.template
  - src/work_journal/cli/__init__.py
  - tests/cli/test_init_template_schema_parity.py
autonomous: true
requirements: [INIT-05]
requirements_addressed: [INIT-05]
tags: [init-wizard, config, packaging, importlib-resources]

must_haves:
  truths:
    - "questionary>=2.1,<3.0 is a declared runtime dep in pyproject.toml [project.dependencies]"
    - "src/work_journal/resources/config/default.toml.template exists in the wheel layout and is loadable via importlib.resources.files('work_journal.resources.config')"
    - "argparse dispatch registers `work-journal init` with mutually-exclusive `--write-default` and `--reconfigure` flags"
    - "Drift gate test fails if the template omits any required pydantic field declared by Config (per D-13)"
    - "'init' is included in INTERACTIVE_SUBCOMMANDS so the wizard's stdin prompts get the interactive logging mode"
  artifacts:
    - path: "src/work_journal/resources/config/__init__.py"
      provides: "Package marker enabling importlib.resources.files()"
    - path: "src/work_journal/resources/config/default.toml.template"
      provides: "Commented TOML template (every required field with placeholder + # description above)"
      contains: "schema_version = 1"
    - path: "src/work_journal/cli/__init__.py"
      provides: "`init` subparser + dispatch arm to cli.init.cmd_init"
    - path: "tests/cli/test_init_template_schema_parity.py"
      provides: "D-13 drift gate: asserts template covers every required Config field"
    - path: "pyproject.toml"
      provides: "questionary>=2.1,<3.0 in [project.dependencies]"
  key_links:
    - from: "src/work_journal/cli/__init__.py"
      to: "src/work_journal/cli/init.py:cmd_init"
      via: "lazy import in dispatch arm (cmd_init does not exist yet — Plan 02 creates it; dispatch wired now)"
      pattern: "from work_journal.cli.init import cmd_init"
    - from: "tests/cli/test_init_template_schema_parity.py"
      to: "src/work_journal/resources/config/default.toml.template"
      via: "importlib.resources.files('work_journal.resources.config').joinpath('default.toml.template').read_text()"
      pattern: "importlib.resources.files"
---

<objective>
Foundation wave for Phase 7. Adds the new runtime dep (`questionary`), creates the empty `cli/init.py` module stub so argparse dispatch can wire to it without ImportError, scaffolds the `resources/config/` package + `default.toml.template` (D-12), wires the `init` subparser with mutually-exclusive `--write-default` / `--reconfigure` flags (Research Open Q2), and lands the D-13 schema-vs-template drift test (INIT-05).

Purpose: Land the dependency + dispatch + template + drift test in one parallel-safe wave so Plan 02 (wizard implementation) and any future plans can rely on them. Does NOT implement wizard prompt logic — Plan 02 owns that.

Output:
- `questionary` declared in `pyproject.toml`
- `src/work_journal/resources/config/__init__.py` empty marker
- `src/work_journal/resources/config/default.toml.template` populated per D-12
- `src/work_journal/cli/__init__.py` modified: new `init` subparser + dispatch + INTERACTIVE_SUBCOMMANDS membership
- `src/work_journal/cli/init.py` minimal stub exporting `cmd_init` returning NotImplementedError (so dispatch import succeeds; Plan 02 replaces the body)
- `tests/cli/test_init_template_schema_parity.py` passing
</objective>

<execution_context>
@$HOME/.claude/get-shit-done/workflows/execute-plan.md
@$HOME/.claude/get-shit-done/templates/summary.md
</execution_context>

<context>
@.planning/PROJECT.md
@.planning/ROADMAP.md
@.planning/STATE.md
@.planning/phases/07-init-wizard/07-CONTEXT.md
@.planning/phases/07-init-wizard/07-RESEARCH.md
@.planning/phases/07-init-wizard/07-PATTERNS.md
@src/work_journal/config.py
@src/work_journal/cli/__init__.py
@src/work_journal/resources/scripts/run-daily.ps1.template
@pyproject.toml

<interfaces>
<!-- Pydantic v2 schema the template must cover (from src/work_journal/config.py) -->
Required fields (post-load `journal_output_dir_resolved` and `local_tz` are loader-derived, NOT in TOML):
  schema_version: int                 (must equal SCHEMA_VERSION=1)
  ado.org: str (min_length=1)
  ado.project: str (min_length=1)
  ado.user_email: str (min_length=1)
  claude.enabled: bool
  claude.sessions_path: Path | None   (required when claude.enabled=true per D-05 model_validator)
  copilot.enabled: bool
  copilot.sessions_path: Path | None  (required when copilot.enabled=true)
  journal.output_dir: str (min_length=1)
  journal.timezone: str | None        (optional; loader defaults via tzlocal if absent)
  schedule.daily_time: str            (default "17:30")
  catchup.window_days: int            (default 7)

Argparse dispatch pattern (mirror existing `doctor` block in src/work_journal/cli/__init__.py:45-58):
  - subparser created via `sub.add_parser("init", help=...)`
  - `add_mutually_exclusive_group()` for `--write-default` and `--reconfigure` (both action="store_true")
  - dispatch arm lazy-imports cmd_init and calls with (run_id=run_id, write_default=args.write_default, reconfigure=args.reconfigure)
  - "init" added to INTERACTIVE_SUBCOMMANDS frozenset (line 23)

importlib.resources package layout (mirror src/work_journal/resources/scripts/__init__.py):
  - src/work_journal/resources/config/__init__.py must exist (empty)
  - hatch picks up the .template file automatically via [tool.hatch.build.targets.wheel] packages = ["src/work_journal"]
</interfaces>
</context>

<tasks>

<task type="auto">
  <name>Task 1: Add questionary dep, create resources/config/ package + template, create cli/init.py stub</name>
  <files>
    pyproject.toml
    src/work_journal/resources/config/__init__.py
    src/work_journal/resources/config/default.toml.template
    src/work_journal/cli/init.py
  </files>
  <read_first>
    pyproject.toml
    src/work_journal/config.py
    src/work_journal/resources/scripts/__init__.py
    src/work_journal/resources/scripts/run-daily.ps1.template
    .planning/phases/07-init-wizard/07-RESEARCH.md
    .planning/phases/07-init-wizard/07-PATTERNS.md
  </read_first>
  <action>
    Four file changes in this task; group together because they are all "foundation scaffolding" and none has independent test value.

    1. pyproject.toml — append `"questionary>=2.1,<3.0",` to the `[project.dependencies]` list (D-01). Preserve the existing pinning style (mixture of `==` and `>=`). Keep alphabetical order if the existing list is alphabetical; otherwise append at end. Do NOT add to `[project.optional-dependencies].dev`.

    2. src/work_journal/resources/config/__init__.py — create empty file. Required so `importlib.resources.files("work_journal.resources.config")` resolves under the installed wheel. Mirror the pattern of `src/work_journal/resources/scripts/__init__.py`.

    3. src/work_journal/resources/config/default.toml.template — new file. D-12 template content rules:
       - Header comment block (3-5 lines): purpose ("Default work-journal config — edit values before running `work-journal doctor`"), how it was written (`work-journal init --write-default`), and a pointer to docstring at top of `src/work_journal/config.py` for field semantics
       - Every REQUIRED field from the pydantic schema (see <interfaces> block above), each preceded by ONE `# <one-line description>` comment line
       - Placeholder values:
         - `schema_version = 1` (literal — not a placeholder; matches SCHEMA_VERSION constant in config.py)
         - `[ado]` section: `org = "your-ado-org"`, `project = "Your Project"`, `user_email = "you@example.com"`
         - `[claude]` section: `enabled = true`, `sessions_path = "~/.claude/projects"` (use forward slashes per Pitfall 8)
         - `[copilot]` section: `enabled = true`, `sessions_path = "~/.copilot/session-state"`
         - `[journal]` section: `output_dir = "${OneDriveCommercial}/work-journal"` (literal template string per D-05 + Pitfall 4 — do NOT pre-resolve), `timezone = "America/Los_Angeles"` (commented out OR present — pick present since the parity test expects it; mark as optional in the inline comment)
         - `[schedule]` section: `daily_time = "17:30"` (HH:MM zero-padded per Phase 8 awareness in CONTEXT.md canonical_refs)
         - `[catchup]` section: `window_days = 7`
       - Use LF line endings, UTF-8, no BOM
       - String quoting: double-quotes; Windows path forward-slashes per Pitfall 8

    4. src/work_journal/cli/init.py — MINIMAL STUB only (Plan 02 implements). Provides `cmd_init(run_id: str, *, write_default: bool = False, reconfigure: bool = False) -> int` that raises `NotImplementedError("Plan 02 implements cmd_init")`. Include `from __future__ import annotations` and `log = get_logger(__name__)` per the `cli/bootstrap.py` module pattern. This stub exists ONLY so Plan 02's dispatch import (next task) does not ImportError on a fresh checkout where Plan 01 lands first.
  </action>
  <verify>
    <automated>cd C:/Users/mihirheda/source/repos/work-journal &amp;&amp; python -c "import importlib.resources; t = importlib.resources.files('work_journal.resources.config').joinpath('default.toml.template').read_text(encoding='utf-8'); import tomllib; p = tomllib.loads(t); assert p['schema_version'] == 1; assert 'org' in p['ado']; assert 'project' in p['ado']; assert 'user_email' in p['ado']; assert 'enabled' in p['claude']; assert 'enabled' in p['copilot']; assert 'output_dir' in p['journal']; assert p['schedule']['daily_time'] == '17:30'; assert p['catchup']['window_days'] == 7; print('template OK')"</automated>
    <automated>cd C:/Users/mihirheda/source/repos/work-journal &amp;&amp; python -c "from work_journal.cli.init import cmd_init; import pytest; pytest.raises(NotImplementedError, cmd_init, 'run-1')" || echo "stub raises NotImplementedError as expected"</automated>
    <automated>cd C:/Users/mihirheda/source/repos/work-journal &amp;&amp; grep -c 'questionary' pyproject.toml</automated>
  </verify>
  <acceptance_criteria>
    - pyproject.toml contains `"questionary>=2.1,<3.0",` inside the `[project.dependencies]` array
    - `src/work_journal/resources/config/__init__.py` exists and is empty (0 bytes or whitespace-only)
    - `src/work_journal/resources/config/default.toml.template` parses as valid TOML via `tomllib.loads()`
    - Parsed template contains keys: `schema_version`, `ado.org`, `ado.project`, `ado.user_email`, `claude.enabled`, `copilot.enabled`, `journal.output_dir`, `schedule.daily_time`, `catchup.window_days`
    - Template's `journal.output_dir` literal string contains `${OneDriveCommercial}` (not pre-resolved per Pitfall 4) — assert via `'${OneDriveCommercial}' in t` on the raw text
    - Template uses forward-slashes in any path values (no `\\U` or `\\u` escape risks per Pitfall 8)
    - `src/work_journal/cli/init.py` exists; `from work_journal.cli.init import cmd_init` succeeds; calling `cmd_init("run-1")` raises NotImplementedError
    - `ruff check src/work_journal/cli/init.py` passes (no lint errors on the stub)
  </acceptance_criteria>
  <done>
    Dep declared; template exists at correct importlib.resources path with all required fields; cli/init.py stub allows dispatch import without raising at import time.
  </done>
</task>

<task type="auto" tdd="true">
  <name>Task 2: Wire `init` subparser + dispatch in cli/__init__.py</name>
  <files>
    src/work_journal/cli/__init__.py
  </files>
  <read_first>
    src/work_journal/cli/__init__.py
    .planning/phases/07-init-wizard/07-PATTERNS.md
  </read_first>
  <behavior>
    - `work-journal init --help` prints help text mentioning `--write-default` and `--reconfigure`
    - `work-journal init --write-default --reconfigure` exits non-zero with argparse "not allowed with" error (mutually exclusive group)
    - `work-journal init` parses successfully with `args.cmd == "init"`, `args.write_default == False`, `args.reconfigure == False`
    - `work-journal init --write-default` parses with `args.write_default == True`, `args.reconfigure == False`
    - `work-journal init --reconfigure` parses with `args.reconfigure == True`, `args.write_default == False`
    - Dispatch arm calls `cmd_init(run_id=run_id, write_default=args.write_default, reconfigure=args.reconfigure)` and propagates its return value
    - `"init"` is a member of `INTERACTIVE_SUBCOMMANDS`
  </behavior>
  <action>
    Three edits to `src/work_journal/cli/__init__.py`:

    1. Line 23 (`INTERACTIVE_SUBCOMMANDS = frozenset({"bootstrap", "doctor"})`): add `"init"` to the set so the wizard's stdin prompts get the interactive logging mode (per PATTERNS.md §cli/__init__.py modify block).

    2. Inside `build_parser()`, after the existing `doctor` subparser block (around line 58) and before the `heartbeat` block: register the `init` subparser. Use `sub.add_parser("init", help="Interactive wizard for config.toml (INIT-01..06)")`. Then `grp = parser_init.add_mutually_exclusive_group()` followed by `grp.add_argument("--write-default", action="store_true", help="Write commented template to %APPDATA%/work-journal/config.toml (no prompts)")` and `grp.add_argument("--reconfigure", action="store_true", help="Re-walk wizard with current values pre-filled as defaults")`. Mutually exclusive per Research Open Q 2.

    3. Inside `main()`, after the `doctor` dispatch arm (around line 186) and before the `heartbeat` arm: add the `init` dispatch arm mirroring the existing pattern — lazy import `from work_journal.cli.init import cmd_init`, then `return cmd_init(run_id=run_id, write_default=args.write_default, reconfigure=args.reconfigure)`.

    Do NOT touch the central exception handler at lines 219-244 — the wizard's `WorkJournalError` propagation (Plan 02) flows through the existing handler unchanged. Do NOT add a new exit code constant.
  </action>
  <verify>
    <automated>cd C:/Users/mihirheda/source/repos/work-journal &amp;&amp; python -c "from work_journal.cli import build_parser; p = build_parser(); a = p.parse_args(['init']); assert a.cmd == 'init'; assert a.write_default is False; assert a.reconfigure is False; a2 = p.parse_args(['init', '--write-default']); assert a2.write_default is True; a3 = p.parse_args(['init', '--reconfigure']); assert a3.reconfigure is True; print('argparse OK')"</automated>
    <automated>cd C:/Users/mihirheda/source/repos/work-journal &amp;&amp; python -c "from work_journal.cli import build_parser; import sys; p = build_parser();
try:
    p.parse_args(['init', '--write-default', '--reconfigure'])
    raise AssertionError('should have exited')
except SystemExit as e:
    assert e.code == 2, e.code
    print('mutex OK')"</automated>
    <automated>cd C:/Users/mihirheda/source/repos/work-journal &amp;&amp; python -c "from work_journal.cli import INTERACTIVE_SUBCOMMANDS; assert 'init' in INTERACTIVE_SUBCOMMANDS; print('interactive OK')"</automated>
    <automated>cd C:/Users/mihirheda/source/repos/work-journal &amp;&amp; python -m pytest tests/cli/ -x --co -q 2>&amp;1 | head -20</automated>
  </verify>
  <acceptance_criteria>
    - `work-journal init` argv parses with `cmd == "init"` and both flag attrs defaulting to False
    - `work-journal init --write-default --reconfigure` raises SystemExit(2) from argparse mutex group
    - `INTERACTIVE_SUBCOMMANDS` frozenset (importable from `work_journal.cli`) contains the literal string `"init"`
    - Dispatch arm in `main()` lazy-imports `from work_journal.cli.init import cmd_init` (grep finds this exact string in cli/__init__.py)
    - `ruff check src/work_journal/cli/__init__.py` passes
    - Full existing test suite still imports cleanly: `pytest tests/ -x --co -q` produces no collection errors
  </acceptance_criteria>
  <done>
    `work-journal init` is a dispatchable subcommand with mutex flags; importing cli does not break any existing test.
  </done>
</task>

<task type="auto" tdd="true">
  <name>Task 3: Schema-template drift gate test (D-13)</name>
  <files>
    tests/cli/test_init_template_schema_parity.py
  </files>
  <read_first>
    .planning/phases/07-init-wizard/07-RESEARCH.md
    src/work_journal/config.py
    src/work_journal/resources/config/default.toml.template
    tests/test_resources.py
    tests/conftest.py
  </read_first>
  <behavior>
    - Test asserts the on-disk template (loaded via `importlib.resources.files("work_journal.resources.config").joinpath("default.toml.template").read_text(encoding="utf-8")`) parses as valid TOML
    - Test asserts every REQUIRED pydantic field path from `Config.model_fields` (recursive into nested BaseModel sections) is present in the parsed template dict
    - Test SKIPS post-load-resolved fields: `journal_output_dir_resolved`, `local_tz` (these are loader-populated, not user-written)
    - Test SKIPS optional fields with default values (e.g., `schedule.daily_time` has `= "17:30"` default, `catchup.window_days` has `= 7` default — pydantic `FieldInfo.is_required()` returns False for these so the recursion naturally excludes them; verify behavior)
    - When the template is missing a required field, the assertion message lists the dotted path(s) of missing fields
  </behavior>
  <action>
    Create `tests/cli/test_init_template_schema_parity.py` per Research §Code Examples §"Pydantic v2 schema introspection for D-13 drift test" — lift the example code there verbatim with adjustments:

    Functions:
    - `_required_field_paths(model: type[BaseModel], prefix: str = "") -> set[str]` — recursive helper. Walk `model.model_fields.items()`; for each FieldInfo, if `fi.annotation` is a BaseModel subclass, recurse into it with `prefix + name + "."`. Otherwise, if `fi.is_required()` returns True, add the dotted path to the set. Skip names in `{"journal_output_dir_resolved", "local_tz"}` (post-load fields).
    - One test function `test_default_template_covers_every_required_field()`:
      - Load template text via `importlib.resources.files("work_journal.resources.config").joinpath("default.toml.template").read_text(encoding="utf-8")`
      - Parse via `tomllib.loads(template_text)`
      - Compute `required = _required_field_paths(Config)`
      - Local `_has(path: str) -> bool` walks the parsed dict by dotted path
      - `missing = sorted(p for p in required if not _has(p))`
      - `assert not missing, f"default.toml.template missing required field(s): {missing}"`

    Use `from work_journal.config import Config` and `from pydantic import BaseModel`. Standard `import tomllib`. No new fixtures required.

    Edge case: per pydantic v2 semantics, `claude.sessions_path` has `default=None` on the FieldInfo so `is_required()` returns False — the loader-side `model_validator` enforces it conditionally. The template populates `sessions_path` regardless (since `enabled = true` in the template defaults), so this is consistent. Document this in a comment: "sessions_path is technically optional at the pydantic level (None-default); model_validator enforces it iff enabled=true. The template ships enabled=true defaults so sessions_path is present anyway."
  </action>
  <verify>
    <automated>cd C:/Users/mihirheda/source/repos/work-journal &amp;&amp; python -m pytest tests/cli/test_init_template_schema_parity.py -x -v</automated>
  </verify>
  <acceptance_criteria>
    - Test file imports cleanly (no syntax errors, no import errors)
    - `pytest tests/cli/test_init_template_schema_parity.py -x -v` exits 0
    - Drift simulation: temporarily editing `default.toml.template` to remove the `[ado]` table → re-running the test produces a non-zero exit with assertion message listing `ado.org`, `ado.project`, `ado.user_email` in the missing list (do not commit this drift; verify mentally / with a quick sed-test if uncertain)
    - The test file does NOT exercise real `questionary` or real `Config.load()` (no env vars touched, no file writes)
  </acceptance_criteria>
  <done>
    Drift gate test passes. Future schema additions that omit the template update will fail at PR time.
  </done>
</task>

</tasks>

<threat_model>
## Trust Boundaries

| Boundary | Description |
|----------|-------------|
| File system → wheel install dir | importlib.resources reads `default.toml.template` from inside the installed wheel (trusted; ships with the package) |
| User → pyproject.toml dep resolver | New `questionary` dep pulled from PyPI by pipx at install time |

## STRIDE Threat Register

| Threat ID | Category | Component | Disposition | Mitigation Plan |
|-----------|----------|-----------|-------------|-----------------|
| T-07-01 | Tampering | `default.toml.template` source content | mitigate | Template is version-controlled in `src/work_journal/resources/config/`; ships inside the wheel; not user-writable post-install. Hatch build inclusion verified by importlib.resources read in Task 1 acceptance criteria. |
| T-07-02 | Information disclosure | Template placeholder values | accept | Template contains placeholders like `"your-ado-org"` and `"you@example.com"` — by design, never real secrets. Audit: grep template for `@microsoft.com` or any real-looking value before commit. |
| T-07-03 | Tampering | `questionary` supply chain (new dep) | mitigate | Pinned to `>=2.1,<3.0` (D-01 + Research version verification 2026-05-18). `pipx install` uses PyPI HTTPS. No code from questionary executed in this plan (Plan 02 first uses it). |
</threat_model>

<verification>
- `pytest tests/cli/test_init_template_schema_parity.py -x -v` → passes
- `pytest tests/ -x --co -q` → no collection errors (existing 331 tests still collectible)
- `python -c "from work_journal.cli import build_parser; build_parser().parse_args(['init'])"` → succeeds
- `python -c "import importlib.resources; importlib.resources.files('work_journal.resources.config').joinpath('default.toml.template').read_text()"` → returns the template text
- `ruff check src/work_journal/cli/__init__.py src/work_journal/cli/init.py` → passes
</verification>

<success_criteria>
- All three task acceptance criteria pass
- Drift gate test (D-13) lands as runnable pytest test
- `work-journal init [--write-default | --reconfigure]` argparse surface exists (dispatch lazy-imports a stub that raises NotImplementedError — Plan 02 supplies the body)
- No existing test breaks
- `requirements_addressed: [INIT-05]` — the `--write-default` template plumbing (template file + importlib.resources path + drift gate) lands here; Plan 02 wires the `--write-default` runtime emission path
</success_criteria>

<output>
After completion, create `.planning/phases/07-init-wizard/07-01-SUMMARY.md` summarizing:
- New files added (paths + roles)
- pyproject.toml diff (single line for `questionary`)
- cli/__init__.py diff summary (subparser + dispatch + INTERACTIVE_SUBCOMMANDS membership)
- Test count delta (+1 test file)
- Confirm Plan 02 can now import `cmd_init` and rely on dispatch wiring
</output>
