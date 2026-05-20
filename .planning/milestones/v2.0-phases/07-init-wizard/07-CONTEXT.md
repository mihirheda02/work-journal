# Phase 7: Init Wizard - Context

**Gathered:** 2026-05-18
**Status:** Ready for planning

<domain>
## Phase Boundary

Deliver `work-journal init` — an interactive wizard that walks the teammate through ADO org/project/email, per-source enable + sessions paths (Claude, Copilot), journal output folder, IANA timezone, daily schedule time, and catch-up window, validates each input before advancing, and writes `config.toml` atomically to `%APPDATA%/work-journal/`. Two non-interactive companions: `--write-default` emits a commented template the user edits by hand, and `--reconfigure` walks the same wizard with existing values pre-filled.

**Phase 7 stops at:** the wizard, the `--write-default` template, and the `--reconfigure` flag wiring. The output contract is the Phase 6 pydantic schema; no schema changes happen here.

**Phase 7 does NOT include:** schedule-task registration (Phase 8 owns `install-schedule`), v1→v2 migration (Phase 9 owns auto-population from v1 env vars + state). Wizard treats the config file as fresh-or-replacing; it does NOT detect a v1 install and offer to migrate.

</domain>

<decisions>
## Implementation Decisions

### Prompt library + UX shell
- **D-01:** Use `questionary` (which pulls in `prompt_toolkit`). Adds 2 runtime deps. Justification: validation-loop ergonomics, native `default=` rendering, and `select` widgets cut ~5 lines of hand-rolled loop per prompt; the wizard runs ~once per teammate, so a heavier prompt library here is worth the dev clarity tax.
- **D-02:** Mixed widget style — `questionary.select` for boolean / finite-set answers (`claude.enabled` y/n, `copilot.enabled` y/n), `questionary.text` for free-text answers (ADO org/project/email, paths, timezone, schedule time, catchup days). Do NOT use `select` for high-cardinality answers like timezone or schedule time — type-default-then-edit is faster than scrolling a 400-entry list.
- **D-03:** Use questionary's default styling — cyan question marks, green answer checkmarks, grey defaults. No custom `Style` object. Justification: wizard is a one-shot UX surface; a custom theme would lock us into matching questionary's internal palette across upgrades for zero user value.

### Validation behavior (per step)
- **D-04:** ADO probe failure → in-loop re-prompt. The wizard assumes `az login` has already been done; if `az account get-access-token --resource 499b84ac-1321-427f-aa17-267ca6975798/.default` fails or `GET /_apis/connectionData?api-version=7.1-preview.1` returns non-2xx, print the failure detail + remediation message naming `az login`, then re-prompt the org/project triple. User stays inside the wizard — no half-written config, no hard exit. Cap retries at 3 with a final "exit and run `az login` manually" message to avoid infinite loops on a misconfigured tenant.
- **D-05:** `journal.output_dir` default value is the literal template string `${OneDriveCommercial}/work-journal` — written to `config.toml` verbatim so D-04's runtime expansion stays portable. Wizard resolves it once to validate (prints the resolved path + asks user to confirm), but stores the templated form.
- **D-06:** If the resolved journal output dir doesn't exist on disk → prompt `Create [resolved path]? (Y/n)` (default yes). If yes, `mkdir -p`. If no, re-prompt for an alternative path. This is the only path the wizard offers to create — sessions paths must already exist (re-prompt-only).
- **D-07:** Per-source enable/path UX — always ask `Do you use Claude Code? (y/n)` and `Do you use Copilot CLI? (y/n)` explicitly; do NOT auto-decide based on path probes. When the answer is yes, the subsequent path prompt is pre-filled with the well-known default (`~/.claude/projects/` for Claude, `~/.copilot/session-state/` for Copilot) which the user accepts or overrides. When the answer is no, skip the path prompt entirely and write `enabled = false` (omitting `sessions_path` is valid per Phase 6 D-05).
- **D-08:** Timezone field — default is `tzlocal.get_localzone_name()`. Validate via `zoneinfo.ZoneInfo(value)`. On parse failure, re-prompt with the failure message; no auto-suggest of similar names.

### --reconfigure semantics
- **D-09:** Existing values are surfaced via `[current: <value>]` annotation in the prompt label. Hit enter = keep current; type a new value = replace. Mirrors the unix-prompt convention; works cleanly with questionary's `default=` arg.
- **D-10:** On reconfigure, re-ask the per-source `enabled` y/n with `[current: y]` shown. If the user flips y→n on a previously-enabled source, write `enabled = false` and SKIP the path prompt. Do NOT strip the previously-stored `sessions_path` from the file — leave it inert (pydantic loader ignores `sessions_path` when `enabled = false` per Phase 6 D-05). This keeps the config diff minimal and lets re-enabling on a future reconfigure use the old path as default.
- **D-11:** Validate every field on every reconfigure run, even fields the user kept as-is. Catches drift between init runs (OneDrive path moved, az token now expired, sessions dir got deleted) without requiring a separate `doctor` invocation.

### --write-default + atomic write + abort
- **D-12:** `--write-default` content lives in a static template file under `src/work_journal/resources/config/default.toml.template`, loaded via `importlib.resources` (mirrors Phase 6 D-07/D-08 pattern). Contents: every field with a placeholder value (`org = "your-ado-org"`, etc.) and a `# <field description>` comment line above each. Human-edited and version-controlled.
- **D-13:** Add a unit test that asserts the template contains every required field the pydantic schema declares — catches schema-vs-template drift at PR time without runtime template generation.
- **D-14:** Atomic write contract — wizard accumulates ALL answers in memory, then writes ONCE to a sibling `.tmp` file followed by `Path.replace()` after every field has validated. NO incremental writes mid-wizard. Mirrors `state/store.py` and `journal/writer.py` patterns.
- **D-15:** Ctrl-C / KeyboardInterrupt mid-wizard → print `Aborted, no config written` and exit non-zero. No draft save, no resume flow. Wizard is expected to run ~once per teammate; a resume code path adds state-management surface area for no real user value.
- **D-16:** At wizard start: `mkdir -p` of `%APPDATA%/work-journal/` (no prompt — silent) so the temp+replace can land. Also unlink any stale `config.toml.tmp` from a prior aborted write to guarantee a clean target.

### Claude's Discretion
- Exact order of source-enable prompts (Claude before Copilot, or asked together as a multi-select) — keep them sequential and in INIT-01's stated order unless the layout looks awkward in practice.
- Whether to print a final "Here's what will be written" summary block before the actual write, with a final `Proceed? (Y/n)` confirm. Recommended (single sane confirmation gate) but not blocking.
- Where to source the well-known default paths for Claude / Copilot sessions — pick from `state/store.py` or `obs/logging.py` patterns; prefer reusing existing `platformdirs`-style helpers if they already exist, otherwise hardcode `Path.home() / ".claude/projects"` and `Path.home() / ".copilot/session-state"`.
- ADO probe retry cap exact value (currently D-04 says 3) — adjust based on first manual smoke if 3 feels off.
- Whether to add a `--non-interactive` failure-fast flag for CI scenarios — out of scope unless the planner discovers a test ergonomics need.

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Scope & requirements (mandatory)
- `.planning/ROADMAP.md` §Phase 7 — goal, depends-on, requirements list, 5 success criteria
- `.planning/REQUIREMENTS.md` §Init Wizard — verbatim text for INIT-01..06
- `.planning/PROJECT.md` §"Current Milestone: v2.0 Packaged & Portable" — wizard is the user-facing onboarding surface that makes a hand-written `config.toml` unnecessary
- `CLAUDE.md` §"Technology Stack" — `tzlocal`, `platformdirs`, `pydantic` versions locked. `questionary` is a NEW dep added in this phase (D-01); planner adds it to `pyproject.toml`.

### Locked output contract (mandatory)
- `.planning/phases/06-wheel-portable-config-foundation/06-CONTEXT.md` — Phase 6 owns the config schema. The wizard's job is to produce input the Phase 6 loader accepts. Specifically D-03 (path), D-04 (env-var template), D-05 (per-source enabled), D-06 (schema_version=1).
- `src/work_journal/config.py` — current pydantic v2 schema, validators, and `${VAR}` expansion logic. Wizard MUST NOT diverge from these field names or types; the round-trip is wizard-writes → `Config.load()` reads.
- `src/work_journal/exceptions.py` — `ConfigInvalid`, `ConfigMissing`, `MissingEnvVar`. Wizard prefers to surface friendly validation messages before invoking `Config.load()`, but any final validation failure routes through these.

### Existing patterns to reuse (mandatory)
- `src/work_journal/state/store.py` — atomic temp+`Path.replace()` pattern for D-14, and the `platformdirs(..., appauthor=False)` convention for resolving `%APPDATA%/work-journal/`.
- `src/work_journal/journal/writer.py` — same atomic-write pattern, second reference point.
- `src/work_journal/cli/doctor.py` — gains an upstream relationship (D-13 reuse): the wizard ultimately just produces a config that `doctor` validates. SC #1 ("`init` immediately makes `doctor` green") requires the wizard's validation cover the same checks `doctor` does. Read doctor before deciding validation depth.
- `src/work_journal/cli/__init__.py` — CLI dispatch / argparse registration. New subcommand `init` plugs in here with `--write-default` and `--reconfigure` flags.

### Resources to add (mandatory for D-12)
- `src/work_journal/resources/config/default.toml.template` — new file, contents per D-12. Hatch picks it up automatically via the existing `packages = ["src/work_journal"]` config.

### Historical context (recommended)
- `.planning/phases/06-wheel-portable-config-foundation/06-DISCUSSION-LOG.md` — Phase 6's discussion around why `${OneDriveCommercial}` template strings are preferred over fully-resolved absolute paths (D-05 here mirrors Phase 6 D-04).
- `.planning/milestones/v1.0/phases/05-deployment-polish/` — Phase 5 PowerShell wrappers; Phase 8 will wire schedule registration. Phase 7 does NOT touch this surface but should not contradict it (e.g., schedule.daily_time format must be what the wrapper templates expect).

### Downstream-phase intent (read for awareness, do NOT implement)
- ROADMAP Phase 8 (install-schedule) — reads the `schedule.daily_time` and `catchup.window_days` fields the wizard writes. Wizard MUST produce values that satisfy Phase 8's parsing (e.g., `HH:MM` zero-padded for `daily_time`).
- ROADMAP Phase 9 (migration) — does its own population path; will NOT touch the wizard. But Phase 9's auto-populated config.toml must be readable by `--reconfigure` (round-trip), which it is by virtue of going through the same `Config.load()` validator.

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- **`tzlocal`** — already a runtime dep; `tzlocal.get_localzone_name()` returns the IANA name for the timezone-default per D-08.
- **`platformdirs(..., appauthor=False)`** — established in `state/store.py:26` and `obs/logging.py:50`. Wizard resolves `%APPDATA%/work-journal/` via `platformdirs.user_config_dir("work-journal", appauthor=False)` for D-16.
- **`importlib.resources`** — already used in Phase 6 D-07/D-08 for PS templates + Copilot prompt. Same pattern picks up `default.toml.template` for D-12.
- **Pydantic v2 schema** — `config.py` is the validator the wizard ultimately writes for. Wizard can call `Config.load()` from a temp path as a final-stage sanity gate before `Path.replace()`.
- **`questionary`** — NEW dep added per D-01. Planner adds to `pyproject.toml` runtime deps.

### Established Patterns
- **Atomic temp+replace** — `state/store.py`, `journal/writer.py`. Mirror exactly for D-14.
- **Frozen pydantic models** — `model_config = ConfigDict(frozen=True)`. Not directly relevant to wizard (it constructs strings, not models), but the validation gate at the end exercises this.
- **Lazy imports for monkeypatchability** — `config.py:40` lazy-imports `tzlocal`. Apply the same to `questionary` in `cli/init.py` so tests can swap it out cleanly.

### Integration Points
- **`cli/__init__.py`** — argparse dispatch. New entry point `work-journal init [--write-default | --reconfigure]`.
- **`Config.load()`** — wizard's terminal validation gate. After the wizard temp-writes config.toml, call `Config.load(path=temp_path)` to confirm everything pydantic-validates before the atomic rename.
- **Failure-notify ladder** — wizard errors that escape (e.g., disk full during write) should propagate through the existing `WorkJournalError`-rooted hierarchy so the notify pipeline catches them. Don't print stack traces directly.

</code_context>

<specifics>
## Specific Ideas

- Prompt order is fixed by INIT-01: ADO org → ADO project → ADO user email → Claude enabled (+ path if yes) → Copilot enabled (+ path if yes) → journal output dir → timezone → schedule time → catchup window.
- Default values:
  - ADO org / project / user email: no default; required from user
  - Claude/Copilot `enabled`: default `Yes` (most users use both)
  - Claude `sessions_path`: `~/.claude/projects/`
  - Copilot `sessions_path`: `~/.copilot/session-state/`
  - `journal.output_dir`: `${OneDriveCommercial}/work-journal`
  - `journal.timezone`: `tzlocal.get_localzone_name()`
  - `schedule.daily_time`: `17:30`
  - `catchup.window_days`: `7`
- The `--reconfigure` `[current: X]` annotation goes in the prompt label, NOT in the `default=` arg. questionary's `default=` then carries the literal current value so hit-enter accepts it.
- The wizard's final summary block (Claude's Discretion item) should print a TOML-shaped preview before the `Proceed? (Y/n)` confirm — matches doctor's effective-config block style (Phase 6 D-13) for visual consistency.

</specifics>

<deferred>
## Deferred Ideas

- **v1→v2 migration on first run** — explicitly Phase 9's job. Wizard does NOT detect a legacy state file and pre-populate; teammate runs the wizard fresh.
- **`--non-interactive` flag for CI** — only add if planner discovers a test ergonomics gap. Otherwise the wizard stays human-only.
- **Suggesting similar IANA names on tz parse failure** — fuzzy-match against `zoneinfo.available_timezones()` is a future polish. Phase 7 just re-prompts on failure.
- **`work-journal config show` / `config path` subcommand** — deferred from Phase 6, still deferred. `doctor` covers effective-config display.
- **Interactive editing of an existing config.toml without re-walking the wizard** — out of scope. `--reconfigure` is the supported edit path; freeform edit is "open the file in your editor."

</deferred>

---

*Phase: 7-Init Wizard*
*Context gathered: 2026-05-18*
