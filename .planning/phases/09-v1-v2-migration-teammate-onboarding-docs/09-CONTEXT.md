# Phase 9: v1→v2 Migration + Teammate Onboarding Docs - Context

**Gathered:** 2026-05-19
**Status:** Ready for planning

<domain>
## Phase Boundary

Two parallel deliverables that close out the v2.0 milestone:

1. **In-place v1→v2 migration code path.** On first v2 subcommand run, if `%LOCALAPPDATA%/work-journal/config.toml` is missing, the CLI inspects v1 signals (`state.json` at `%LOCALAPPDATA%/work-journal/`, `WORK_JOURNAL_ADO_ORG` env var, optional `.env` in any v1 location, `OneDriveCommercial` env var, registered `\WorkJournal\Daily` task) and writes a best-effort `config.toml` from those signals without re-prompting. The existing `state.json` is preserved untouched so catch-up resumes seamlessly. Exactly one log line per run summarizes what was migrated. When no v1 signals are present (fresh teammate install) the path is a no-op that routes the user to `work-journal init`. Re-running migration when a v2 `config.toml` already exists is a no-op.

2. **Public-facing teammate onboarding documentation + orchestrator.** A fully rewritten teammate-first `README.md` (minimum-viable: prerequisites, onboarding flow, daily-use overview, the 4 SC-named common errors, uninstall) plus a deeper second `.md` file (manual commands, broader troubleshooting, state/logs inspection, optional ergonomics) linked from the README. A `scripts/onboard.ps1` orchestrator (Phase 8 D-D1 sequence: `pipx install ./wheel` → `az login` → `winget install` Copilot CLI → `work-journal init` → `work-journal doctor` → `Install-Module BurntToast` → `work-journal install-schedule`) bails at the first failure with named remediation. Released as a GitHub Release asset alongside the wheel; manual release flow (`python -m build` + `gh release create` by Mihir, no CI).

**Mihir's existing v1 install is NOT a documented public flow.** Mihir performs his one-time v1→v2 cutover under direct Claude guidance after Phase 9 ships, then his machine is in the same state as any teammate's. The migration code still satisfies MIG-01..05, but the user-facing surface is teammate onboarding, not "migrating from v1."

**Requirements in scope (6):** PKG-06, MIG-01, MIG-02, MIG-03, MIG-04, MIG-05.

**Phase 9 does NOT include:**
- A `Migrating from v1` README section. Mihir's cutover is a one-shot operator action documented in conversation, not in repo docs.
- A `work-journal migrate` standalone subcommand. Migration is an implicit pre-check that runs inside an existing CLI entry point.
- New release-build CI (GitHub Actions on tag push). Release is manual.
- Internal Azure Artifacts / private package feed. Out of scope per PROJECT.md.
- Cross-platform onboarding. Windows-only per PROJECT.md.
- Editing `config.toml` after migration on subsequent runs. Migration is one-shot; later edits go through `work-journal init --reconfigure` (Phase 7).

</domain>

<decisions>
## Implementation Decisions

### onboard.ps1 + wheel distribution (Area 1, discussed)

- **D-01: Distribution via GitHub Release.** Mihir cuts releases against `mihirheda/work-journal` on GitHub. Each release attaches two assets: the built wheel (`work_journal-<version>-py3-none-any.whl`) and the orchestrator (`onboard.ps1`). Rejected: shared-OneDrive manual drop (no versioning, opaque distribution); internal package feed (out of scope per PROJECT.md).

- **D-02: Manual release flow — no CI.** Mihir runs `python -m build` then `gh release create vX.Y.Z dist/*.whl scripts/onboard.ps1 --title "..." --notes "..."` by hand when cutting a release. Document the exact command sequence in `docs/REFERENCE.md` (or whichever deeper-doc filename planner picks per D-07) under a "Cutting a release" section so future-Mihir doesn't relearn it. No GitHub Actions workflow added in this phase. Rejected: CI-on-tag-push (extra infra cost for a single-maintainer, low-frequency cadence); local `scripts/release.ps1` wrapper (one more file when a one-liner suffices).

- **D-03: Teammate gets the assets two ways, both documented in README.**
  - **Path A (preferred, when available):** `gh release download --repo mihirheda/work-journal --pattern '*.whl' --pattern 'onboard.ps1'` — fast, scriptable, no clicking. Requires `gh` CLI installed + authed.
  - **Path B (fallback):** Browser to the release page (`https://github.com/mihirheda/work-journal/releases/latest`), click both files, save to one folder.
  - Either way, the teammate ends with both files in one local directory, then runs `.\onboard.ps1` from that directory. README spells out both paths explicitly with the exact `gh` command for Path A.

- **D-04: `onboard.ps1` is dead-simple — same-directory glob.** Script does `Get-ChildItem -Path $PSScriptRoot -Filter 'work_journal-*.whl'` to locate the wheel (no GitHub API calls, no network retries, no `gh auth token` handling). Fails fast with a named remediation if zero or multiple wheels are present. Rationale: pushing the "get the files locally" problem onto `gh` or browser keeps the script tiny and predictable; runtime GitHub API hits are an avoidable failure surface (rate limits, private-repo auth). Rejected: self-fetching script (adds GitHub API + auth complexity for marginal teammate convenience).

- **D-05: `onboard.ps1` step order is locked by Phase 8 D-D1.** Execute in order, bail at first failure with a named remediation pointing at the exact next action:
  1. `pipx install --force .\work_journal-*.whl` (named failure: "install pipx via `python -m pip install --user pipx`")
  2. `az login` (verify with `az account show`; named failure: "Azure CLI not signed in — run `az login`")
  3. Copilot CLI presence: `Get-Command copilot` (named failure: "install GitHub Copilot CLI: `winget install GitHub.cli` then `gh extension install github/gh-copilot`")
  4. `work-journal init` (interactive wizard — surfaces its own validation errors)
  5. `work-journal doctor` (named failure: per-check remediation already lives in doctor output)
  6. `Install-Module BurntToast -Scope CurrentUser -Force -AcceptLicense` (named failure: "PSGallery blocked by corp policy — install BurntToast manually from a personal machine and copy `%USERPROFILE%\Documents\PowerShell\Modules\BurntToast\` to the corp machine, or skip — toast is optional, the rest of the notify ladder still works")
  7. `work-journal install-schedule` (Phase 8 subcommand; named failure already routed via `WorkJournalError`)
  Each step prints `==> Step N/7: <name>` on entry and `✓ Step N done` on success. Planner decides whether to add a final `==> Onboarding complete — next daily run at <time>` summary; light preference yes.

### README rewrite scope & tone (Area 2, discussed)

- **D-06: Teammate-only README — drop all "for present-Mihir and future-Mihir" framing.** Fully rewrite `README.md` from scratch. No "Migrating from v1" section. No single-user disclaimers. The audience is "a new teammate who just received a release link." Mihir's cutover is documented in conversation with Claude after Phase 9 ships, not in the repo. Rejected: split into README + ONBOARDING.md (extra navigation hop for new teammates); extended-with-Mihir-sections (cross-contamination dilutes both audiences).

- **D-07: Minimum-viable README + linked deeper doc.** README contains only: short project pitch (1–2 lines), prerequisites, onboarding flow (gh + browser paths, then `.\onboard.ps1`), daily-use overview, the 4 SC-named common errors (`az login` required, OneDrive not signed in, Copilot CLI not on PATH, config validation failures), uninstall, and a single link near the bottom: "For manual commands, deeper troubleshooting, and inspecting state and logs, see [docs/REFERENCE.md](docs/REFERENCE.md)" (filename is Claude's discretion — `docs/REFERENCE.md` is the recommendation; `docs/TROUBLESHOOTING.md` or `docs/ADVANCED.md` are equally fine). The deeper doc contains: manual commands (`show`, `doctor`, `dry-run`, `heartbeat`, `run`), the broader v1 troubleshooting items re-cast for teammates (BurntToast install fail, task didn't fire, toast didn't show, dev-install partial setups), state/logs inspection (`%LOCALAPPDATA%\work-journal\`, log rotation, token cache), optional ergonomics (glow/bat for `show`), and "Cutting a release" notes per D-02.

- **D-08: Tone shift — neutral, second-person, no first-person.** Drop "for me" / "Mihir" / "single-user tool" framing. Use "you" / "the operator" / "the teammate" when needed. The journal-credibility-via-non-inflation message from PROJECT.md stays — that's universal and core-value-grounding, not Mihir-personal.

### Claude's Discretion

The following areas were not discussed and are left to planner / executor judgment with the sensible-default direction noted:

- **Migration trigger surface** — Recommendation: run the migration check inside `Config.load()` itself (or a thin wrapper called by every CLI subcommand's composition root) so EVERY subcommand triggers the implicit v1-detect-and-migrate before raising `ConfigMissing`. Avoids a new top-level subcommand; matches "any subcommand" wording in Roadmap SC #1. Alternative: dedicated `work-journal migrate` subcommand for explicit invocation. Planner picks.

- **Inference & missing-field fallback** — Recommendation: best-effort fill, then route-to-init for gaps. Specifically:
  - `ado.org` from `WORK_JOURNAL_ADO_ORG` env var (the only v1 env var). If missing, raise the existing `ConfigMissing` → user runs `init`.
  - `ado.user_email` from `az account show --query user.name -o tsv` (the `az` CLI is already a Phase 9 prerequisite).
  - `ado.project` from `.env` file in any plausible v1 location (repo root, `%LOCALAPPDATA%/work-journal/.env`) parsed via the v1 stdlib `.env` parser pattern from `git show ee737c1:src/work_journal/config.py`. If missing, raise `ConfigMissing("ado.project not inferable — run `work-journal init` to set it")`.
  - `claude.enabled` / `claude.sessions_path` from presence of `~/.claude/projects/` directory. Mirror for `copilot.sessions_path` from `~/.copilot/session-state/`.
  - `journal.output_dir` defaulted to `${OneDriveCommercial}/work-journal` if `OneDriveCommercial` env var is set.
  - `journal.timezone` left to default (loader picks via `tzlocal`).
  - `schedule.daily_time` inferred from any registered `\WorkJournal\Daily` task via `(Get-ScheduledTask -TaskPath '\WorkJournal\' -TaskName Daily).Triggers.StartBoundary` if such a task exists; otherwise default to `17:30`.
  - `catchup.window_days` left to schema default (`7`).
  Planner adjusts inference rules based on test ergonomics. Inference failures route to `init`, never to a stack trace.

- **Mihir's dev-install cutover** — Recommendation for the one-shot conversation when Phase 9 ships: (1) `pip uninstall work-journal` from the venv where `pip install -e .` lives; (2) deactivate the venv; (3) `python -m build`; (4) `gh release create v2.0.0 dist/*.whl scripts/onboard.ps1`; (5) `gh release download --pattern '*.whl' --pattern 'onboard.ps1'` to a clean temp dir; (6) `.\onboard.ps1`. Verifies the public path end-to-end. Documented in conversation, not in repo. Not Phase 9's planner concern.

- **Log-line format for MIG-05** — Recommendation: single structured-log event per run with all migrated fields named, e.g., `event="migrate.completed" config_path=... ado_org=msazure ado_project=<inferred|missing> claude_enabled=true copilot_enabled=true journal_output_dir=... schedule_time=17:30 source=<v1_envvar|v1_dotenv|task_scheduler|default>`. One line, one event, machine-greppable. Planner can refine the field set.

- **Onboard.ps1 location in repo before release** — Recommendation: `scripts/onboard.ps1` (top-level scripts/ matches existing `scripts/tests/` convention). Planner picks.

- **README link to docs/REFERENCE.md** — file name is Claude's discretion per D-07; `docs/REFERENCE.md` is the default recommendation.

- **Pre-release smoke for onboard.ps1** — Recommendation: not blocking for v2.0.0 ship, but Mihir's own v2.0 cutover (run via the conversation in the Discretion item above) IS the first real smoke. Document any drift discovered there as a v2.0.1 patch.

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Scope & requirements (mandatory)
- `.planning/ROADMAP.md` §"Phase 9: v1→v2 Migration + Teammate Onboarding Docs" — goal, depends-on, requirements list (PKG-06, MIG-01..05), 5 success criteria
- `.planning/REQUIREMENTS.md` §Migration (MIG-01..MIG-05) and §"PKG-06" — verbatim requirement text
- `.planning/PROJECT.md` §"Current Milestone: v2.0 Packaged & Portable" — milestone framing; D-D1/D-06 align with "any teammate can install and run" goal; explicit out-of-scope items (internal package feed, cross-platform, Outlook/Teams sources)
- `CLAUDE.md` §"Technology Stack" — `platformdirs`, `pydantic`, `tzlocal`, `hatchling` versions locked. No new Python deps in this phase.

### Locked input contract from prior phases (mandatory)
- `.planning/phases/06-wheel-portable-config-foundation/06-CONTEXT.md` — Phase 6 owns the config schema migration writes to. Specifically D-03 (config path `%LOCALAPPDATA%`), D-04 (`${VAR}` expansion), D-05 (per-source enabled bool), D-06 (`schema_version=1`), D-11 (no env-var fallback shim).
- `.planning/phases/07-init-wizard/07-CONTEXT.md` — Phase 7 wizard is the fallback path when migration cannot fully fill `config.toml`. `--reconfigure` pre-fill (Phase 7 D-10/D-11) is the path teammates use after a partial migration; planner should ensure the migration log line names `init --reconfigure` as the remediation when partial.
- `.planning/phases/08-scheduler-registration-subcommand/08-CONTEXT.md` — Phase 8 D-D1 locks the `onboard.ps1` step sequence used in D-05 of this phase; Phase 8 D-D4 deletes v1 `scripts/install.ps1` + `scripts/uninstall.ps1` (Mihir's cutover relies on Phase 8's `install-schedule -Force` replacing v1 tasks in place — same `\WorkJournal\Daily` + `\Heartbeat` names).
- `src/work_journal/config.py` — pydantic v2 schema; `Config.load()` is the entry point. Migration runs BEFORE `Config.load()` raises `ConfigMissing`. Read before touching schema field names.
- `src/work_journal/exceptions.py` — `ConfigMissing`, `ConfigInvalid`, `MissingEnvVar`, `WorkJournalError` base. Migration raises `WorkJournalError` subclasses on inference failures it can't auto-fill.

### Existing patterns to reuse (mandatory)
- `src/work_journal/state/store.py` — atomic temp+`Path.replace()` pattern for writing `config.toml`, and `platformdirs.user_data_dir("work-journal", appauthor=False)` convention. **`state.json` is left UNTOUCHED by migration** (MIG-03); state-store load logic already handles the de-doubled legacy-path migration.
- `src/work_journal/cli/init.py` — current `init` subcommand template-render pattern. Migration writes `config.toml` via the same atomic temp+replace pattern; the rendered output should look identical to a fresh `init` run.
- `src/work_journal/cli/__init__.py` — `build_parser()` argparse dispatch; the migration pre-check hooks in at the composition-root level before `Config.load()` raises. Top-level exit-code handling routes through the failure-notify ladder (Phase 1).
- `src/work_journal/cli/bootstrap.py` — `subprocess.run` pattern for `az` shell-out (mirror for inferring `ado.user_email` via `az account show`).
- `src/work_journal/obs/logging.py` — `get_logger(__name__)` + `event="…"` namespace convention. Migration adds `event="migrate.invoked"` / `"migrate.no_v1_signals"` / `"migrate.partial"` / `"migrate.completed"` / `"migrate.already_v2"` namespaces.
- v1 `.env` parser pattern at `git show ee737c1:src/work_journal/config.py` — stdlib-only line-by-line key=value reader. If migration needs to read a v1 `.env`, lift this verbatim (don't add `python-dotenv` as a dep).

### v1 reality signals migration must detect (mandatory)
- `%LOCALAPPDATA%/work-journal/state.json` — Phase 1 + post-Phase-5 layout. Presence = strong v1-install signal.
- `%LOCALAPPDATA%/work-journal/work-journal/state.json` — pre-Phase-5 doubled path; state-store auto-de-doubles on load. Migration detects either.
- `WORK_JOURNAL_ADO_ORG` env var — only v1 env var the original `Config.from_env()` required. Source of truth for `ado.org` inference.
- `OneDriveCommercial` Windows env var — derives default for `journal.output_dir`.
- `\WorkJournal\Daily` registered Scheduled Task — Phase 5 / Phase 8 task path. Migration probes via `Get-ScheduledTask -TaskPath '\WorkJournal\' -TaskName Daily -ErrorAction SilentlyContinue` to infer `schedule.daily_time` from `.Triggers[0].StartBoundary`.
- `~/.claude/projects/` directory — presence implies `claude.enabled = true` with that path.
- `~/.copilot/session-state/` directory — presence implies `copilot.enabled = true` with that path.
- Any `.env` file in: current `cwd`, `%LOCALAPPDATA%/work-journal/`, or the dev-install repo root (Mihir's case). Best-effort parse.

### README + onboarding (mandatory)
- `README.md` (current, ~75 lines, v1-flavored) — full rewrite per D-06/D-07. Use existing structure (Prerequisites, First-time setup, Daily use, Manual commands, Inspecting state, Troubleshooting, Uninstall) as the source of TRUTH for what content exists; redistribute per D-07.
- `scripts/onboard.ps1` (NEW per D-05) — top-level scripts/ dir, alongside the deleted v1 `install.ps1` / `uninstall.ps1` slot.
- `docs/REFERENCE.md` (NEW per D-07; filename is Claude's discretion) — deeper doc linked from README.

### Historical context (recommended)
- `git show ee737c1:src/work_journal/config.py` — pre-v2 `Config.from_env()` + `load_dotenv_if_present` for migration's `.env` parsing pattern and the single `WORK_JOURNAL_ADO_ORG` env var name.
- `.planning/milestones/v1.0/phases/05-deployment-polish/05-CONTEXT.md` — Phase 5 D-09 (Thursday 5:30pm heartbeat — informs default if no v1 heartbeat task found), Phase 5 D-10 (PSGallery/oneget.azureedge.net corp block — informs D-05 step 6 named remediation).

### Downstream — none
Phase 9 closes the v2.0 milestone. No downstream phases to be aware of.

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- **`platformdirs.user_config_dir("work-journal", appauthor=False)`** (config.py:46) — target for migration write.
- **`platformdirs.user_data_dir("work-journal", appauthor=False)`** (state/store.py:25, obs/logging.py:50) — already-established convention; migration detects v1 state at this path.
- **`shutil.which("work-journal")` / `("copilot")` / `("az")` / `("gh")`** — used elsewhere in CLI; migration uses for binary presence checks; `onboard.ps1` doesn't need these (PowerShell `Get-Command`).
- **Atomic temp+replace pattern** — `state/store.py` and `journal/writer.py` model the write pattern for `config.toml`.
- **Pydantic schema** — `Config` model and per-section sub-models in `config.py` constrain what migration is allowed to write.
- **`subprocess.run`** — pattern from `auth/az_token.py` (shell-out to `az`) and `cli/install_schedule.py` (shell-out to PowerShell). Migration uses for `az account show` + `powershell -Command "Get-ScheduledTask ..."`.
- **`importlib.resources`** — established pattern from Phase 6/7/8. Not directly needed for Phase 9 migration code (no new packaged resources), but planner may use if a `config.toml` template is helpful.

### Established Patterns
- **One Python module per CLI command** (Phase 4/5/8 convention) — if planner picks a dedicated `work-journal migrate` subcommand, create `cli/migrate.py`. If migration is implicit-pre-check (recommended in Claude's Discretion), it lives in a helper module like `migrate/detect.py` + `migrate/write.py` called from `cli/__init__.py` composition root.
- **Sync everywhere; no asyncio** (Phase 2 D-21 / Phase 4 D-01). Migration is straight stdlib + subprocess.
- **Run_id propagation + structured logging** (Phase 1). Migration adds `event="migrate.*"` namespace per MIG-05.
- **Failure routing via WorkJournalError** (Phase 1). Migration's inference failures raise `ConfigMissing` (existing class) with named remediation; never a raw stack trace.
- **No new Python deps** — stdlib + already-locked `pydantic`/`tzlocal`/`platformdirs`/`structlog` suffice.

### Integration Points
- **`Config.load()` entry point** — migration runs BEFORE this raises `ConfigMissing`. Recommended: a `migrate_v1_if_needed()` helper called inside `Config.load()` (or at every CLI composition root) that performs detection + write only when the target config path doesn't exist AND v1 signals are detected.
- **No state.json mutation** — MIG-03 is explicit: state file is preserved untouched. State loader's existing legacy-path migration is independent of v2 migration.
- **No OneDrive interaction** — migration touches `%LOCALAPPDATA%` only; the journal file is not opened.
- **No Task Scheduler mutation by migration** — migration READS `\WorkJournal\Daily` to infer schedule time; only `work-journal install-schedule` (Phase 8) writes the tasks.
- **`onboard.ps1` is NOT a Python module** — it's a standalone PowerShell orchestrator under `scripts/`; the migration code in `cli/` is invoked by the subcommands it sequences.

</code_context>

<specifics>
## Specific Ideas

- **Manual release command Mihir runs (D-02):**
  ```powershell
  python -m build
  gh release create v2.0.0 dist\*.whl scripts\onboard.ps1 `
    --title "v2.0.0 — packaged + portable" `
    --notes "Install: see README §Onboarding"
  ```
  Document this verbatim in `docs/REFERENCE.md` under "Cutting a release."

- **README onboarding section skeleton (D-07):**
  ```markdown
  ## Onboarding

  Two ways to get the release assets onto your machine.

  ### Path A — `gh` CLI (preferred)
  ```powershell
  gh release download --repo mihirheda/work-journal `
                     --pattern '*.whl' --pattern 'onboard.ps1'
  .\onboard.ps1
  ```

  ### Path B — browser
  1. Open https://github.com/mihirheda/work-journal/releases/latest
  2. Download both `work_journal-*.whl` and `onboard.ps1` into the same folder.
  3. From that folder in PowerShell: `.\onboard.ps1`
  ```

- **`onboard.ps1` step header convention (D-05):**
  ```
  ==> Step 1/7: pipx install
  ✓ Step 1 done

  ==> Step 2/7: az login
  ✓ Step 2 done
  ...
  ==> Onboarding complete — next daily run at 17:30
  ```
  Failures print `✗ Step N failed: <message>` and exit non-zero. Each named-remediation message is one line, copy-pasteable.

- **README "common errors" section MUST cover (Roadmap SC #4 minimum):**
  1. `az login` required (`AADSTS...`, expired token).
  2. OneDrive not signed in (`$env:OneDriveCommercial` empty).
  3. Copilot CLI not on PATH (`Get-Command copilot` fails).
  4. Config validation failures (`ConfigInvalid` / `ConfigMissing` / `MissingEnvVar` from `Config.load()`).

- **Migration log-line example (MIG-05; Claude's Discretion):**
  ```json
  {"event":"migrate.completed","config_path":"C:\\Users\\foo\\AppData\\Local\\work-journal\\config.toml","ado_org":"msazure","ado_project":"OS","ado_user_email":"foo@microsoft.com","claude_enabled":true,"claude_sessions_path":"C:\\Users\\foo\\.claude\\projects","copilot_enabled":true,"copilot_sessions_path":"C:\\Users\\foo\\.copilot\\session-state","journal_output_dir":"...","schedule_time":"17:30","inferred_from":["WORK_JOURNAL_ADO_ORG","az_account_show","task_scheduler:Daily","OneDriveCommercial","fs:~/.claude/projects","fs:~/.copilot/session-state"]}
  ```
  And the no-op variants:
  - `{"event":"migrate.no_v1_signals"}` — clean teammate install.
  - `{"event":"migrate.already_v2","config_path":"..."}` — re-run with v2 config present.
  - `{"event":"migrate.partial","missing_fields":["ado.project"],"remediation":"work-journal init --reconfigure"}` — best-effort but incomplete; routes user.

- **Pre-release Mihir cutover sequence (Claude's Discretion, conversation-only — NOT documented in repo):**
  1. `pip uninstall work-journal` from the `.venv` where dev install lives.
  2. Deactivate venv (`deactivate`).
  3. `python -m build`.
  4. `gh release create v2.0.0 dist\*.whl scripts\onboard.ps1 --title "..." --notes "..."`.
  5. From a clean temp dir: `gh release download --repo mihirheda/work-journal --pattern '*.whl' --pattern 'onboard.ps1'`.
  6. `.\onboard.ps1`.
  7. Verify `work-journal doctor` is green and the next daily task fires.
  Any drift discovered → v2.0.1 patch release.

</specifics>

<deferred>
## Deferred Ideas

- **Release-build GitHub Action on tag push** — Rejected in D-02 for v2.0.0 (single-maintainer, low-frequency cadence doesn't justify the CI). Reconsider when release cadence increases or another maintainer joins.

- **`work-journal migrate` as a standalone subcommand** — Claude's Discretion recommendation is implicit-pre-check inside `Config.load()`. A standalone subcommand has value for debugging on a teammate's machine but isn't required for SC #1. Add in v2.0.1 if a real need surfaces.

- **`--dry-run` flag on migration** — print what `config.toml` would contain without writing. Useful for debugging "did the inference get my ADO project right?" without committing. Defer; the partial-fill + route-to-init path covers most of the "I want to inspect first" use case.

- **Migration that ALSO writes `config.toml` to `%APPDATA%` (Roaming) for backward-compat** — Original ROADMAP D-03 said Roaming; revised 2026-05-19 to Local. Don't re-add the Roaming path; it would create silent dual-source-of-truth confusion. If a future v3 wants per-user roaming config, that's a deliberate decision, not a migration backstop.

- **A `migrate-from-v1` cheat-sheet doc for Mihir specifically** — explicitly rejected per D-06: Mihir's cutover is a conversation, not a doc. If Mihir's cutover surfaces drift, fold it into `docs/REFERENCE.md` "Cutting a release" notes for future-Mihir reference (still operator-facing, not migration-flavored).

- **Cross-tenant teammate onboarding** (teammates in different M365 tenants) — out of scope. The current model assumes the corp tenant + `az login` + Copilot CLI license + OneDrive for Business; cross-tenant would need its own design. Reconsider in v3 if the user base widens beyond the original team.

- **README localization / i18n** — out of scope. Single-team tool in English.

- **CHANGELOG.md for the GitHub Release notes** — useful but not required for v2.0.0 ship. Mihir's `--notes "..."` arg covers the v2.0.0 release; add a CHANGELOG.md in v2.0.1 if release notes grow beyond one line.

- **Pinning the release wheel SHA in `onboard.ps1` for tamper-detection** — paranoia for v3+; for v2.0.0 the GitHub Release URL + HTTPS is trust enough.

- **`onboard.ps1 --check`** — verify all 7 steps WOULD succeed without running them. Useful for IT-managed corp environments where teammates can't `pipx install` without approval. Defer; the failure-on-first-step + named-remediation pattern from D-05 surfaces the same info reactively.

</deferred>

---

*Phase: 9-v1-v2-migration-teammate-onboarding-docs*
*Context gathered: 2026-05-19*
