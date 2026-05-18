# Phase 6: Wheel & Portable Config Foundation - Context

**Gathered:** 2026-05-18
**Status:** Ready for planning

<domain>
## Phase Boundary

Replace the v1 "clone repo + `pip install -e .` from repo root + `.env` in cwd" install model with a real pipx-installable wheel that resolves a per-user `config.toml` from `%APPDATA%/work-journal/`. Every existing CLI subcommand (`bootstrap`, `doctor`, `run`, `dry-run`, `show`, `heartbeat`) succeeds from any working directory; runtime resources (Copilot prompt, PowerShell wrapper templates, config schema) load via `importlib.resources` from the installed wheel.

**Phase 6 stops at:** wheel builds, config.toml loads + validates, all subcommands cwd-independent, doctor surfaces effective config, runtime resources load from installed package.
**Phase 6 does NOT include:** the `init` wizard (Phase 7), the `install-schedule` subcommand (Phase 8), v1→v2 migration (Phase 9). Mihir hand-writes his first config.toml before next daily run — no env-var fallback shim.

</domain>

<decisions>
## Implementation Decisions

### Cutover for existing v1 install
- **D-01:** Phase 6 hard-requires `config.toml`. No `WORK_JOURNAL_ADO_ORG` env-var fallback shim. Mihir hand-writes `%APPDATA%/work-journal/config.toml` between Phase 6 ship and Phase 9 migration; daily run will hard-fail with `ConfigMissing` until he does. Justification: a transitional dual-source path doubles the validator surface, and Phase 9 will rewrite the migration logic anyway — keeping Phase 6 cutover-clean avoids two rounds of shim-then-rip.
- **D-02:** `ConfigMissing` (no file at resolved path) and `ConfigInvalid` (pydantic validation failure) are distinct exception classes. Both route through the existing failure-notify ladder (Teams self-DM → toast → OneDrive `FAILURE-*.md` → Event Log → log) with a remediation message naming `work-journal init` (Phase 7) — not a Python stack trace.

### Config schema & resolution
- **D-03:** Config file path is `platformdirs.user_config_dir("work-journal", appauthor=False)` → `%APPDATA%/work-journal/config.toml` (Roaming AppData). State stays at `user_data_dir(..., appauthor=False)` → `%LOCALAPPDATA%/work-journal/state.json` (sync-conflict guard preserved from v1). Mixed Roaming/Local is intentional: config is hand-edited and benefits from roaming; state must never roam (race-y sync).
- **D-04:** `journal.output_dir` accepts **both** representations:
  - Env-var template string like `"${OneDriveCommercial}/work-journal"` — loader detects `${VAR}` syntax, expands, raises `MissingEnvVar(var_name)` (named, not generic) when unresolved.
  - Fully-resolved absolute path string — used as-is.
  Loader heuristic: presence of `${` triggers expansion path; otherwise validate as absolute path.
- **D-05:** Per-source disable contract — **explicit `enabled: bool` required** on `[claude]` and `[copilot]` sections. `[ado]` has no `enabled` field (always-on; ADO is the load-bearing source). If `enabled = true` but `sessions_path` missing → `ConfigInvalid` at load. If `enabled = false`, `sessions_path` may be omitted (not validated). Runtime checks `cfg.claude.enabled` / `cfg.copilot.enabled` and skips fetch silently when false (log line, not `fetch_status="failed"`).
- **D-06:** `schema_version: int` is required from day one, value `1`. Future v3 migrations gate on it. Pydantic validator hard-fails on unknown schema_version with a remediation message ("upgrade work-journal or run a migrate command").

### Packaging & resources
- **D-07:** PowerShell wrapper templates (`run-daily.ps1.template`, `run-heartbeat.ps1.template`) move from `scripts/` into `src/work_journal/resources/scripts/` and ship via `importlib.resources.files("work_journal.resources.scripts")`. Phase 8's `install-schedule` will load via that API, render, and write to `%LOCALAPPDATA%/work-journal/scripts/run-daily.ps1` (and heartbeat) before registering Task Scheduler against the rendered absolute path. Phase 6 only delivers the resource relocation + loader helper; Phase 8 wires the render+register flow.
- **D-08:** Copilot prompt template (`src/work_journal/summarize/prompts/daily_v1.txt`) migrates from `Path(__file__).parent / "prompts"` to `importlib.resources.files("work_journal.summarize.prompts")`. Behavior unchanged; lookup mechanism standardized so a `pipx`-installed wheel works without source checkout (verified per Phase 6 SC #5).
- **D-09:** `--version` reads via `importlib.metadata.version("work-journal")`. Keep manual `version = "0.1.0"` bumps in `pyproject.toml` for v2.0 — do NOT adopt `hatch-vcs` git-tag-driven versioning in Phase 6 (release flow change is out of scope; can revisit in a later milestone).
- **D-10:** Wheel build uses the existing `hatchling` backend (already configured in `pyproject.toml`). The `[tool.hatch.build.targets.wheel] packages = ["src/work_journal"]` line already covers package data inside `src/work_journal/` — moving templates into the package means hatch picks them up by default. Verify with `python -m build` + `unzip -l dist/*.whl` that `.ps1.template` and `daily_v1.txt` are present.

### CWD independence
- **D-11:** `config.py` is the only remaining `Path.cwd()` site in v1 (`.env` loader). Phase 6 removes the `.env` fallback entirely (D-01 cutover). Audit pass: grep for `os.getcwd`, `Path.cwd`, `Path("./...")`, and any relative path-walks in CLI subcommands; replace with absolute paths from config or `platformdirs`.
- **D-12:** `OneDriveCommercial` env var resolution happens **inside config loader** (D-04 expansion), not at random call sites. `MissingEnvVar` is raised once at config-load time with the variable name, not later when a path-derived operation fails.

### Doctor's effective-config surface
- **D-13:** `work-journal doctor` prints the resolved effective config as a structured block (TOML-shaped output preferred for readability and round-tripability into a hand-edited file). Validates each path independently: config file exists & parses, journal.output_dir exists & writable, source paths exist if `enabled = true`, timezone parses via `zoneinfo`, ADO probe call (lightweight `connectionData`) succeeds. No redaction needed (no secrets in config — auth is `az` shell-out; `ado.user_email` is the user's own work email, surfaced not hidden).

### Claude's Discretion
- Exact pydantic model layout (single `Config` BaseModel vs nested submodels per section) — pick whichever yields the cleanest validation errors. Recommend nested (`ConfigAdo`, `ConfigClaude`, `ConfigCopilot`, `ConfigJournal`, `ConfigSchedule`, `ConfigCatchup`) since pydantic v2's nested validation produces better error paths.
- Default values: `catchup.window_days = 7`, `schedule.daily_time = "17:30"`, `journal.timezone` defaults to `tzlocal.get_localzone()` IANA name if absent. Make `ado.org`, `ado.project`, `ado.user_email`, `journal.output_dir` strictly required (no defaults).
- Whether to expose a `work-journal config show` / `work-journal config path` subcommand — defer; `doctor` already prints effective config in D-13.
- Exact wheel-install integration test mechanism (subprocess + tmpdir, or `tox` env, or manual `dist/` build step in CI) — pick whatever has the lowest moving-part count.

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Scope & requirements (mandatory)
- `.planning/ROADMAP.md` §Phase 6 — goal, depends-on, requirements list, 5 success criteria
- `.planning/REQUIREMENTS.md` — verbatim text for PKG-01..05, CFG-01..05, CWD-01..03 (req mapping table also shows Phase 8/9 satellites: CWD-04, PKG-06)
- `.planning/PROJECT.md` §"Current Milestone: v2.0 Packaged & Portable" — milestone framing and the explicit "config supersedes any in-repo `.env`" stance
- `CLAUDE.md` §"Technology Stack" — `msal`, `platformdirs`, `pydantic`, `tzlocal`, `hatchling` versions are locked. Do NOT propose alternatives.

### Existing code to evolve (mandatory)
- `pyproject.toml` — already declares console-script entrypoint `work-journal = "work_journal.cli:main"` and hatch wheel target; runtime deps pinned. Phase 6 evolves this file (no version-scheme change per D-09).
- `src/work_journal/config.py` — current env-var-only `Config` class. **Replace entirely** with pydantic v2 schema + TOML loader. Existing `load_dotenv_if_present` deleted per D-11.
- `src/work_journal/state/store.py` — canonical `platformdirs.user_data_dir(..., appauthor=False)` pattern to mirror for the new `user_config_dir(...)` resolution. Also defines the v1→v2 path migration pattern (see `_migrate_legacy_state` if present).
- `src/work_journal/obs/logging.py` — same `platformdirs.user_log_dir(..., appauthor=False)` pattern; nothing to change here, but read it before adding new resolvers to stay consistent.
- `src/work_journal/summarize/prompt.py:16` — current `_PROMPT_PATH = Path(__file__).parent / "prompts" / "daily_v1.txt"` migrates to `importlib.resources` per D-08.
- `src/work_journal/exceptions.py` — existing exception base class hierarchy; add `ConfigMissing`, `ConfigInvalid`, `MissingEnvVar` here.
- `src/work_journal/cli/bootstrap.py` and other CLI subcommands — audit pass per D-11 for any cwd-dependent path lookups.

### Resources to relocate (mandatory for PKG-03)
- `scripts/run-daily.ps1.template` → `src/work_journal/resources/scripts/run-daily.ps1.template` (per D-07)
- `scripts/run-heartbeat.ps1.template` → `src/work_journal/resources/scripts/run-heartbeat.ps1.template` (per D-07)
- `src/work_journal/summarize/prompts/daily_v1.txt` — loader migrates to `importlib.resources` per D-08 (no file move)

### Historical context (recommended)
- `.planning/milestones/v1.0/phases/05-deployment-polish/` — Phase 5 CONTEXT documents the D-03 stripped-PATH justification for the PowerShell wrappers (why the templates exist at all; they cannot be eliminated). Read before considering shortcuts that bypass the wrappers.
- `.planning/milestones/v1.0/phases/01-foundation/` — Phase 1 established the `platformdirs(..., appauthor=False)` convention and the failure-notify ladder that `ConfigMissing`/`ConfigInvalid` plug into.
- `scripts/install.ps1` (current v1) — read to understand the existing `.template → .ps1 → schtasks` rendering flow that Phase 8 will absorb. Phase 6 does NOT change this script; Phase 8 supersedes it.

### Downstream-phase intent (read for awareness, do NOT implement)
- ROADMAP Phase 7 (Init Wizard) — the wizard writes the config.toml Phase 6 reads. Phase 6's schema is the wizard's output contract.
- ROADMAP Phase 8 (install-schedule) — consumes Phase 6's `importlib.resources` loader for PS templates. Phase 6 ships the loader helper; Phase 8 wires render+register.
- ROADMAP Phase 9 (migration) — reads v1 env vars + state, writes a v2 config.toml. Phase 6's strict-required fields (D-01) define what Phase 9 must produce.

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- **`platformdirs(appauthor=False)` pattern** — `state/store.py:26` and `obs/logging.py:50` already follow it. Reuse for `user_config_dir` resolution; no new helper needed.
- **Pydantic v2** — already a runtime dep (`pydantic>=2.0,<3.0`). Existing `state/models.py` uses it for `WorkJournalState`; mirror the same `BaseModel` + `model_validate` + `ConfigDict(frozen=True)` style.
- **`stdlib tomllib`** — Python 3.12+ ships it. No new dep needed for TOML parsing (do NOT add `tomli` or `tomli_w`).
- **`exceptions.py`** — existing `WorkJournalError` base; `ConfigError` already exists in `config.py:20`. New `ConfigMissing` / `ConfigInvalid` / `MissingEnvVar` inherit cleanly from `WorkJournalError`.
- **Notify ladder** — `notify/` package already routes `WorkJournalError` subclasses; new exceptions hook in by inheriting.

### Established Patterns
- **Atomic writes via temp+replace** — `state/store.py` and `journal/writer.py` both use `Path.replace()` after writing to a sibling `.tmp`. Use the same pattern if config writing happens here (it doesn't in Phase 6 — wizard is Phase 7 — but the contract should accommodate).
- **Frozen dataclass-like immutables** — current `Config` is `@dataclass(frozen=True)`. Pydantic equivalent: `model_config = ConfigDict(frozen=True)`.
- **Test fixtures monkeypatch `platformdirs.user_*_dir`** — `state/store.py:24` comment documents this. Tests for the new config loader must do the same (resolve via module attribute, not `from platformdirs import user_config_dir`).
- **Lazy imports for monkeypatchability** — `config.py:40` lazy-imports `tzlocal` for the same test-fixture reason. Apply to any new heavy imports.

### Integration Points
- **CLI composition root** — every subcommand entry resolves `Config.load()` (new method name; not `from_env`) once and passes the frozen instance down. Replace `Config.from_env()` call sites in `cli/` subcommands.
- **`__main__.py`** — currently `python -m work_journal` entry; `work-journal.exe` (pipx) console-script and `python -m work_journal` (dev) must both work. Verify by running both after the change.
- **Doctor** (`cli/doctor.py`) — gains an "effective config" block per D-13. Existing health-report scaffolding stays.
- **Heartbeat exit code 3** — unchanged; lives in PowerShell wrapper (Phase 5/8 surface), not config.

</code_context>

<specifics>
## Specific Ideas

- Config file format example (for the planner / Phase 7 wizard contract):

```toml
schema_version = 1

[ado]
org = "msazure"
project = "One"
user_email = "mihirheda@microsoft.com"

[claude]
enabled = true
sessions_path = "C:/Users/mihirheda/.claude/projects"

[copilot]
enabled = true
sessions_path = "C:/Users/mihirheda/.copilot/session-state"

[journal]
output_dir = "${OneDriveCommercial}/work-journal"
timezone = "America/Los_Angeles"

[schedule]
daily_time = "17:30"

[catchup]
window_days = 7
```

- Both `output_dir` forms must be supported (`${OneDriveCommercial}/...` AND raw `C:/Users/.../OneDrive - Microsoft/work-journal`) per D-04.

</specifics>

<deferred>
## Deferred Ideas

- **`hatch-vcs` git-tag-driven versioning** — considered for D-09; deferred (release-flow change is out of scope for v2.0; manual `pyproject.toml` bumps remain).
- **`work-journal config show` / `config path` subcommands** — discretionary; `doctor` already prints effective config per D-13. Re-evaluate in a future polish phase if doctor's output feels cluttered.
- **Env-var fallback shim for v1 cutover** — explicitly rejected per D-01. If Mihir's daily run breaks between Phase 6 ship and Phase 9 migration, the recovery is: hand-write the config.toml using the example above (takes < 2 min). Documented expectation, not a bug.
- **Multi-platform support (macOS/Linux)** — PROJECT.md "Out of Scope". Not in Phase 6.
- **Internal Python package feed (Azure Artifacts)** — PROJECT.md "Out of Scope". Phase 9 ships a downloadable wheel; private feed adds setup overhead with no value for a small team.

</deferred>

---

*Phase: 6-Wheel & Portable Config Foundation*
*Context gathered: 2026-05-18*
