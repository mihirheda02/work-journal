# Roadmap: Work Journal

**Created:** 2026-05-07
**Granularity:** standard
**Total Phases:** 5 (v1.0) + 4 (v2.0) = 9
**Coverage:** 57/57 v1 requirements mapped; 31/31 v2 requirements mapped

## Core Value

Each daily entry must reflect real outcomes and substantive contributions — never activity-as-output theater. The journal's credibility depends on never inflating; if a day was light, the entry is light (or empty).

## Phases

- [x] **Phase 1: Foundation** — Trust primitives: auth, atomic journal write, state, failure-notify ladder, project skeleton, bootstrap/doctor CLI
 (completed 2026-05-08)
- [x] **Phase 2: Sources** — Three v1 fetchers (ADO, Claude Code, Copilot CLI) yielding canonical ActivityItems. M365 sources (Teams, Outlook, Calendar) deferred to v2 — corp Graph-data auth blocked by admin-consent (see `phases/02-sources/02-CONTEXT.md` Pivot 2026-05-08).
 (completed 2026-05-09)
- [x] **Phase 3: Filter + Summarize** — Outcomes-first inclusion bar (deterministic pre-filter + LLM prompt contract + post-validation) and dry-run preview
 (completed 2026-05-13)
- [ ] **Phase 4: Orchestration + Catch-up** — Compose the daily pipeline with per-day windows, 7-day cap, idempotent re-runs, partial-progress watermarks
- [x] **Phase 5: Deployment + Polish** — Windows Task Scheduler registration (daily + weekly heartbeat), install/uninstall docs, journal viewer (completed 2026-05-15)

## v2.0 Phases

- [ ] **Phase 6: Wheel & Portable Config Foundation** — Build a pipx-installable wheel; introduce `%APPDATA%/work-journal/config.toml` schema with pydantic validation; make every existing subcommand work from any cwd
- [ ] **Phase 7: Init Wizard** — Interactive `work-journal init` wizard that walks ADO + paths + schedule with explicit per-source enable flags and atomic config writes
- [ ] **Phase 8: Scheduler Registration Subcommand** — `work-journal install-schedule` / `uninstall-schedule` driven from config.toml, resolving the pipx-installed binary as an absolute path
- [x] **Phase 9: v1→v2 Migration + Teammate Onboarding Docs** — In-place upgrade for Mihir's existing install and the README onboarding flow for a fresh teammate (completed 2026-05-19)

## Phase Details

### Phase 1: Foundation
**Goal**: Establish the trust primitives the entire pipeline depends on — Entra auth with DPAPI-encrypted token cache, atomic journal write to OneDrive, atomic state persistence, the multi-tier failure-notify ladder, and the bootstrap/doctor CLI surface. Nothing user-facing in a journal sense yet, but the project's foundation for not silently corrupting data or failing invisibly is complete.
**Depends on**: Nothing (first phase)
**Requirements**: AUTH-01, AUTH-02, AUTH-03, AUTH-04, AUTH-05, JOUR-01, JOUR-02, JOUR-03, JOUR-04, JOUR-05, JOUR-06, STATE-01, STATE-02, STATE-03, STATE-06, STATE-07, STATE-08, NOTIF-01, NOTIF-02, NOTIF-03, CLI-01, CLI-02, OBS-01, OBS-02, DEPLOY-01
**Success Criteria** (what must be TRUE):
  1. User can run `work-journal bootstrap` and complete the Entra device-code flow once; subsequent silent-refresh acquisitions succeed for both Graph and ADO scopes from a non-interactive context
  2. User can run `work-journal doctor` and receive a health report covering token cache validity, OneDrive path resolution, and Copilot CLI availability
  3. A test write to `<OneDrive>/work-journal/YYYY/MM.md` produces an atomic, idempotent append under a `## YYYY-MM-DD` header (re-running the same date is a no-op; killing mid-write leaves either the old or new file, never partial)
  4. A simulated failure triggers the notification ladder in order — Teams "Notes to Self" first, falling back to OneDrive `FAILURE-*.md`, Windows Event Log, then local logfile — with each rung independently verifiable
  5. State writes (`state.json`) are atomic, encode per-source watermarks plus a global `last_successful_run`, and survive a kill-mid-write without corruption
**Plans**: 7 plans
- [x] 01-01-PLAN.md — project scaffold + Wave 0 (pyproject.toml, src layout, exceptions, conftest, ruff/pytest config; satisfies DEPLOY-01)
- [x] 01-02-PLAN.md — MSAL device-code + DPAPI cache + dual-scope silent refresh + AuthExpired propagation (AUTH-01..05)
- [x] 01-03-PLAN.md — atomic OneDrive markdown writer (read-splice-temp-replace, msvcrt per-month lock, FilesOnDemand errno-22 retry, idempotent line-anchored header) (JOUR-01..06)
- [x] 01-04-PLAN.md — atomic state.json (pydantic v2 schema, schema_version gate, per-source watermarks, processed_session_ids cap) + util/timewindow.py pure module with DST tests (STATE-01..03,06..08)
- [x] 01-05-PLAN.md — failure-notify ladder (Teams Notes-to-Self -> OneDrive FAILURE-*.md -> Event Log via eventcreate.exe -> local log) + heartbeat staleness check (NOTIF-01..03)
- [x] 01-06-PLAN.md — CLI surface (argparse: bootstrap, doctor, heartbeat, --version) + composition root + run_id + top-level exception routing (CLI-01,02; NOTIF-03/D-07)
- [x] 01-07-PLAN.md — structlog dual-sink (JSON file + key=value stdout) with TimedRotatingFileHandler 14-day rotation + token redaction processor (OBS-01,02; T-1-02 mitigation)

### Phase 2: Sources
**Goal**: Each of the **three v1 sources** (Azure DevOps, Claude Code, Copilot CLI) implements the uniform `Source` protocol and yields canonical `ActivityItem` instances for any given time window. ADO honors continuation tokens and the correct Entra resource scope; local session readers tolerate BOM, partial last lines, locked files, and schema drift, and apply the deterministic pre-filter inline.
**Depends on**: Phase 1
**Pivot — 2026-05-08 (open question RESOLVED with hard-fail outcome)**: The original open question selected a Graph-data auth source. Mihir ran the `Connect-MgGraph` spike interactively; both mgc and m365 CLI Graph paths were blocked by Microsoft corp tenant admin-consent policies. Per `phases/02-sources/02-CONTEXT.md` Pivot section, **M365 sources (Outlook, Calendar, Teams) and Graph-data auth (mg_token.py) are deferred to v2.** Phase 2 ships with ADO + Sessions only. M365-01..06 stay in REQUIREMENTS.md tagged as v2-deferred so a future phase can resurface them by ID. See `phases/02-sources/02-RESEARCH.md` Spike Outcomes for the full decision trail.
**Requirements (v1 in-scope)**: ADO-01, ADO-02, ADO-03, ADO-04, SESS-01, SESS-02, SESS-03, SESS-04, SESS-05
**Requirements (deferred to v2)**: M365-01, M365-02, M365-03, M365-04, M365-05, M365-06
**Success Criteria** (what must be TRUE — narrowed to v1 scope):
  1. User can invoke each v1 source independently (debug `fetch <source>` path with `<source>` accepting `ado | claude | copilot`) for a known-busy day and see real ActivityItems for ADO PRs authored/reviewed and work items, and local Claude Code + Copilot CLI sessions
  2. ADO REST calls authenticate using the `499b84ac-1321-427f-aa17-267ca6975798/.default` Entra scope (no PATs anywhere), and a multi-page work-item or PR query loops through `x-ms-continuationtoken` until exhausted; a 429 with `Retry-After` is honored with exponential backoff and the run continues
  3. The session reader successfully parses an active (mid-write) Claude Code JSONL with a partial last line and a UTF-8 BOM, and the resulting `ActivityItem` payload contains only user prompts, files modified, commands run, project path, and timestamp range — never raw assistant outputs or tool results
  4. The Copilot CLI session reader produces equivalent `ActivityItem(kind=coding_session)` payloads from `~/.copilot/session-state/<uuid>/events.jsonl` + `workspace.yaml`, applying the same per-session rollup as Claude Code
  5. A failing source (forced 5xx, file-locked, malformed JSONL) does not abort the harvest; other sources still produce items and the failure is recorded as `fetch_status="failed"` for that source
  6. The `sources/_http.py` module retains a documented Graph paginator stub for the future v2 phase to plug back in without redesigning the wrapper
**Plans**: 8 plans
- [x] 02-00-PLAN.md — Wave 0 test scaffolding: tests/sources/, fixtures, pyyaml dep (BLOCKING)
- [x] 02-01-PLAN.md — sources/base.py: Source protocol + ActivityItem (4-kind enum) + FetchResult/FetchStats
- [x] 02-02-PLAN.md — sources/_http.py: tenacity retry, Retry-After, paginate_ado, paginate_graph stub
- [x] 02-03-PLAN.md — sources/ado.py: PR-authored, PR-review (per-thread), work-items + drive-by drops
- [x] 02-04-PLAN.md — sources/_jsonl.py + sources/claude.py: defensive JSONL streaming + Claude Code coding_session
- [x] 02-05-PLAN.md — sources/copilot.py: Copilot CLI events.jsonl + workspace.yaml -> coding_session
- [x] 02-06-PLAN.md — cli/fetch.py + sources/registry.py + doctor.py narrowing (drop Graph check)
- [x] 02-07-PLAN.md — sources/harvest.py: sequential failure-isolation boundary for orchestrator

### Phase 3: Filter + Summarize
**Goal**: Calibrate the outcomes-first inclusion bar against real data. The Layer-1 deterministic pre-filter drops acknowledgments, auto-templates, declined meetings, drive-by approvals, and abandoned sessions before any LLM call. The Layer-2 Copilot CLI subprocess is hardened (UTF-8, `NO_COLOR`, `DEVNULL` stdin, timeout, ANSI strip), the prompt forbids vague-collaboration verbs and requires per-bullet citations, and a post-validation pass drops bullets without citations. A `dry-run --date` command produces a previewable summary without writing.
**Depends on**: Phase 2
**Requirements**: FILT-01, FILT-02, FILT-03, FILT-04, FILT-05, SUMM-01, SUMM-02, SUMM-03, SUMM-04, CLI-04
**Success Criteria** (what must be TRUE):
  1. User can run `work-journal dry-run --date YYYY-MM-DD` against a real past day and see a markdown summary printed to stdout with no journal file modified
  2. Every bullet in the printed summary cites a source artifact (PR URL, email subject + date, work-item ID, meeting title, or session project path); bullets without citations are stripped by the post-validation pass before output
  3. None of the forbidden vague-collaboration phrases ("collaborated extensively", "drove alignment", "facilitated", "leveraged", etc.) appear in any bullet across a sample of dry-runs
  4. An empty-input day (zero qualifying ActivityItems after Layer-1 filter) produces an empty/near-empty entry without invoking the Copilot CLI; the journal honestly reflects "nothing substantive"
  5. Each daily summary contains a per-source status header showing pre-filter and post-filter counts (e.g., "Teams: 12 messages → 3 substantive"), giving the user visibility into how aggressively each source was filtered
**Plans**: 3 plans
- [x] 03-01-layer1-filter-PLAN.md — filter/{inclusion,report}.py + Wave 0 tests/phase3/ scaffolding (FILT-01..05)
- [x] 03-02-summarize-PLAN.md — summarize/{copilot,prompt,post_validate,render}.py + daily_v1.txt prompt + PromptOutputInvalid (SUMM-01..04)
- [x] 03-03-dry-run-cli-PLAN.md — cli/dry_run.py + cli/__init__.py dispatch + integration tests + live Copilot smoke gate (CLI-04)

### Phase 4: Orchestration + Catch-up
**Goal**: Compose the full pipeline through Phase 1-3 ports. The orchestrator plans per-day windows from `(last_successful_run, now]`, capped at 7 days, partitions by local-tz calendar day, runs source fetches sequentially with per-source failure isolation (sequential per Phase 2 D-21 and Pitfall #2), runs filter → summarize → atomic-append per day, and saves state after each day so a mid-window failure resumes cleanly. Re-runs on a date with an existing `## YYYY-MM-DD` header are no-ops.
**Depends on**: Phase 3
**Requirements**: STATE-04, STATE-05, CLI-03
**Success Criteria** (what must be TRUE):
  1. User can run `work-journal run` after multiple days of inactivity (up to 7) and receive one journal entry per intervening calendar day, in chronological order, with older-than-7-day gaps silently skipped
  2. A simulated mid-window failure on day 3 of a 5-day catch-up leaves days 1-2 fully written and `last_successful_run` advanced through day 2; the next run resumes from day 3 without duplicating days 1-2
  3. Re-running for a date that already has a `## YYYY-MM-DD` header is a no-op (idempotent); the file is unchanged and exit is clean
  4. The time-window math (UTC internal, local-tz day partitioning) correctly assigns a 6:30am email to its local-tz calendar day across a DST boundary
**Plans**: 6 plans
- [x] 04-01-PLAN.md — tzlocal dep + Config.local_tz + doctor surface (D-05, D-06)
- [x] 04-02-PLAN.md — wire cfg.local_tz into dry-run + fetch (--tz fallback removal, D-07)
- [x] 04-03-PLAN.md — orchestrator.py: run_one_day + run_catchup + RunAborted (D-01..D-11; STATE-04, STATE-05)
- [x] 04-04-PLAN.md — cli/run.py composition root + argparse  subcommand (CLI-03, D-08)
- [x] 04-05-PLAN.md — orchestrator test suite covering 4 ROADMAP SCs + abort taxonomy + first-run path
- [x] 04-06-PLAN.md — phase wrap-up doc fixes (ROADMAP asyncio→sequential, STACK adds tzlocal)

### Phase 5: Deployment + Polish
**Goal**: Make the daily run actually run. A PowerShell install script registers the Windows Scheduled Tasks (daily 5:30pm `work-journal run` plus a weekly heartbeat that alarms if `last_successful_run` is older than 7 days), with the right combination of `StartWhenAvailable`, `WakeToRun`, explicit `Start In` working directory, and user (not SYSTEM) context. The README documents bootstrap, install, and uninstall. A `show` CLI lets the user view a journal file from the terminal.
**Depends on**: Phase 4
**Requirements**: DEPLOY-02, DEPLOY-03, DEPLOY-04, CLI-05
**Success Criteria** (what must be TRUE):
  1. User can run the install PowerShell script and have two scheduled tasks registered: a daily 5:30pm `work-journal run` and a weekly heartbeat task that surfaces an Event Log + toast alarm when `last_successful_run` is stale
  2. The daily task fires correctly after the laptop wakes from sleep or after a missed trigger window (verified by manually disabling network during the scheduled time and re-enabling later); it runs in the user's session with the project folder as working directory, not SYSTEM and not System32
  3. User can follow the README from a clean checkout to: install, run `work-journal bootstrap`, see the first dry-run preview, register the scheduled tasks, and confirm the next day's automated run produced an entry
  4. User can run `work-journal show` to print the current month's journal (or `work-journal show YYYY-MM` for a specific month) to stdout
**Plans**: 5 plans
- [x] 05-01-PLAN.md — cli/show.py + tests (CLI-05)
- [x] 05-02-PLAN.md — PowerShell wrapper templates (run-daily, run-heartbeat) + Pester smoke (DEPLOY-02/03)
- [x] 05-03-PLAN.md — scripts/install.ps1 (doctor → bootstrap routing → dry-run → BurntToast → render wrappers → register 2 tasks) (DEPLOY-02/03)
- [x] 05-04-PLAN.md — scripts/uninstall.ps1 + Pester smoke (DEPLOY-02)
- [x] 05-05-PLAN.md — README rewrite: 7-section doc per RESEARCH §7 (DEPLOY-04)

### Phase 6: Wheel & Portable Config Foundation
**Goal**: Replace the "clone repo + `pip install -e .` from repo root" install model with a real pipx-installable wheel that resolves a per-user `config.toml` from `%APPDATA%/work-journal/`. Every existing CLI subcommand (`bootstrap`, `doctor`, `run`, `dry-run`, `show`, `heartbeat`) succeeds from any working directory — no more dependence on `os.getcwd()`, no more `Path("./...")` lookups for runtime resources. After this phase a teammate can `pipx install ./wheel`, hand-write a config.toml, and run `work-journal doctor` from their `C:\Users\them>` prompt and get a meaningful health report.
**Depends on**: Phase 5
**Requirements**: PKG-01, PKG-02, PKG-03, PKG-04, PKG-05, CFG-01, CFG-02, CFG-03, CFG-04, CFG-05, CWD-01, CWD-02, CWD-03
**Success Criteria** (what must be TRUE):
  1. A teammate can run `python -m build` against this repo and get a `work_journal-<version>-py3-none-any.whl` artifact, then `pipx install ./work_journal-*.whl` on a clean Windows account and have `work-journal` resolve on PATH globally
  2. A teammate can run `work-journal --version` from any directory and see the version reported from wheel metadata (not a hardcoded string), and can run any existing subcommand (`doctor`, `dry-run`, `show`, `heartbeat`) from `C:\` or their home directory without "file not found" / "no such path" errors
  3. A hand-written `%APPDATA%/work-journal/config.toml` containing ADO org/project/user, source paths and enable flags, journal output dir, timezone, schedule time, catchup window, and schema_version is loaded, validated by pydantic, and surfaced via `work-journal doctor` as an "effective config" block with sensitive values redacted
  4. A missing or malformed `config.toml` raises `ConfigMissing` or `ConfigInvalid` and surfaces through the existing failure-notify ladder with a remediation message that names `work-journal init` (not a Python stack trace), and a missing required env var (e.g., `OneDriveCommercial`) raises `MissingEnvVar` naming the variable
  5. Runtime resources (Copilot prompt template, PowerShell wrapper templates, config schema) load via `importlib.resources` from the installed wheel — verified by deleting the source checkout after install and confirming `work-journal dry-run --date YYYY-MM-DD` still succeeds against the installed wheel
**Plans**: 6 plans
- [x] 06-01-PLAN.md — Add ConfigMissing, ConfigInvalid, MissingEnvVar exception classes (CFG-04)
- [x] 06-02-PLAN.md — Rewrite config.py: pydantic v2 schema + TOML loader + env-var expansion (CFG-01, CFG-02, CFG-03, CFG-05, CWD-02)
- [x] 06-03-PLAN.md — Relocate runtime resources under src/work_journal/resources/ and migrate to importlib.resources (PKG-03, PKG-04)
- [x] 06-04-PLAN.md — CWD-independence audit + replace Config.from_env with Config.load() across all CLI subcommands (CWD-01, CWD-03, CFG-04)
- [x] 06-05-PLAN.md — Doctor: print effective-config TOML block + per-field validations (CFG-04)
- [x] 06-06-PLAN.md — Bump to 2.0.0, importlib.metadata version, wheel-build integration test (PKG-01, PKG-02, PKG-05)
**UI hint**: no

### Phase 7: Init Wizard
**Goal**: A teammate runs `work-journal init` once and walks an interactive wizard that asks the right questions in the right order — ADO org/project/user, "do you use Claude Code? (y/n)" with explicit disable, Copilot sessions path with auto-detect, journal output folder defaulting to `%OneDriveCommercial%/work-journal/`, IANA timezone with auto-detect, daily schedule time (default 17:30), and catch-up window cap (default 7). Each input is validated before the wizard moves on (paths checked, ADO probe call, `zoneinfo` parse). The resulting `config.toml` is written atomically to `%APPDATA%/work-journal/` and explicitly encodes per-source `enabled` flags so the runtime can skip disabled sources silently — consistent with the Core Value that a light day is fine.
**Depends on**: Phase 6
**Requirements**: INIT-01, INIT-02, INIT-03, INIT-04, INIT-05, INIT-06
**Success Criteria** (what must be TRUE):
  1. A teammate with no prior config can run `work-journal init`, answer the prompts in order, and end with a valid `%APPDATA%/work-journal/config.toml` that immediately makes `work-journal doctor` green
  2. The wizard refuses to advance past an invalid input — bad ADO org (probe call fails), nonexistent journal folder (offer to create), unparseable IANA timezone — with a clear remediation prompt at each step
  3. When the teammate answers "no" to "do you use Claude Code?", the resulting config sets `claude.enabled = false`, and a subsequent `work-journal run` skips the Claude source silently with a log line (not a fetch_status=failed)
  4. Re-running `work-journal init` with an existing config is a non-destructive no-op that prints "config exists, use `init --reconfigure` to overwrite"; `init --reconfigure` walks the same wizard with the existing values pre-filled as defaults
  5. `work-journal init --write-default` writes a commented template `config.toml` for users who'd rather edit by hand, and `work-journal doctor` then validates and surfaces any errors with field paths
**Plans**: 3 plans
- [x] 07-01-foundation-PLAN.md — questionary dep + resources/config/ template + cli/__init__.py dispatch + D-13 schema-template drift gate (INIT-05)
- [x] 07-02-wizard-core-PLAN.md — cli/init.py implementation: prompts, render, atomic write, ADO probe retry, --write-default emission, Ctrl-C abort (INIT-01..05 + D-15)
- [x] 07-03-reconfigure-and-e2e-PLAN.md — --reconfigure pre-fill + D-10 inert-path preservation + D-11 always-validate + init→doctor green E2E (INIT-06)
**UI hint**: no

### Phase 8: Scheduler Registration Subcommand
**Goal**: Replace the v1 `scripts\install.ps1` "register two Scheduled Tasks" responsibility with a first-class CLI subcommand: `work-journal install-schedule` reads `config.toml`, resolves the absolute path of the pipx-installed `work-journal` binary (via `shutil.which`), and registers the daily and weekly heartbeat tasks via `schtasks.exe` with `StartWhenAvailable`, `WakeToRun`, user-session (not SYSTEM) context. Teammates never edit Task Scheduler XML or click through `taskschd.msc`. `work-journal uninstall-schedule` removes both tasks cleanly and is safe to run when the tasks don't exist. Re-running install is idempotent — it updates an existing task in place, never produces duplicates or orphans.
**Depends on**: Phase 7
**Requirements**: CWD-04, SCHED-01, SCHED-02, SCHED-03, SCHED-04, SCHED-05
**Success Criteria** (what must be TRUE):
  1. After `pipx install ./wheel` and a valid config, a teammate runs `work-journal install-schedule` and immediately sees two tasks registered in `taskschd.msc` under `\WorkJournal\`: a daily task at the configured time and a weekly heartbeat; both invoke the absolute pipx binary path (verified in the task's Action tab — no `cd` to a repo root anywhere)
  2. The registered daily task fires correctly after the laptop wakes from sleep or after a missed trigger (StartWhenAvailable + WakeToRun verified), runs in the user's session (not SYSTEM), and succeeds regardless of the working directory Task Scheduler launches into
  3. Re-running `work-journal install-schedule` after editing the schedule time in `config.toml` updates the existing tasks in place — `Get-ScheduledTask -TaskPath '\WorkJournal\'` returns exactly two tasks, never duplicates
  4. `work-journal uninstall-schedule` removes both tasks cleanly; re-running it when the tasks don't exist exits 0 with a "nothing to remove" message (not a stack trace)
  5. The heartbeat task fires at a sensible fixed offset from the daily time (per config), so a missed daily run is surfaced via the existing NOTIF-03 toast/event-log ladder within a week
**Plans**: 4 plans
- [x] 08-01-PLAN.md — Wave 0 test scaffolding: tests/test_install_schedule.py + tests/test_uninstall_schedule.py + tests/test_resources_packaging.py + conftest fake_pipx_paths fixture
- [x] 08-02-PLAN.md — Packaged PowerShell resources: install-tasks.ps1 + uninstall-tasks.ps1 + assert-tasks.ps1 + rewrite run-daily.ps1.template + run-heartbeat.ps1.template (D-A2, D-B1/B3, D-D3)
- [x] 08-03-PLAN.md — Python CLI modules: cli/install_schedule.py (pre-flight → render → register × 2 → assert) + cli/uninstall_schedule.py (D-D2, D-A1, D-A4)
- [x] 08-04-PLAN.md — Wire subparsers + dispatch in cli/__init__.py; update tests/test_resources.py token assertions; create scripts/tests/install-tasks.Tests.ps1; delete v1 scripts/install.ps1 + uninstall.ps1 + rendered wrappers (D-D4)
**UI hint**: no

### Phase 9: v1→v2 Migration + Teammate Onboarding Docs
**Goal**: Two parallel demos: (a) Mihir's existing v1 install upgrades to v2 in place on first v2 run — the migration detects v1 state (`%LOCALAPPDATA%/work-journal/state.json`, any `.env` he has, env vars), populates a `config.toml` without re-asking values, preserves the existing state file so catch-up resumes seamlessly, and emits an explicit log line summarizing what it migrated; (b) a teammate with no prior install follows the README from scratch — downloads the wheel, runs `pipx install ./wheel`, runs `work-journal init`, runs `work-journal install-schedule`, and the next day sees an entry in their own OneDrive journal. The README explicitly documents this teammate onboarding flow plus a "common errors" troubleshooting section.
**Depends on**: Phase 8
**Requirements**: PKG-06, MIG-01, MIG-02, MIG-03, MIG-04, MIG-05
**Success Criteria** (what must be TRUE):
  1. Mihir's existing v1 install runs `pipx install ./wheel` over the top, runs `work-journal run` (or any subcommand) once, and the migration writes a populated `%APPDATA%/work-journal/config.toml` from v1 env vars + state — no re-prompting, no re-bootstrap — and the next daily run resumes from the existing `last_successful_run` without re-processing days
  2. A clean teammate install (no `%LOCALAPPDATA%/work-journal/state.json`, no v1 `.env`) running `work-journal run` for the first time triggers a no-op migration path and routes the user to `work-journal init` (not a confused half-migrated config)
  3. Migration emits exactly one log line per run summarizing what it migrated — source paths, source enable flags inferred from path presence, schedule time inferred from any existing scheduled task — so the user can verify the result before the first scheduled fire
  4. A new teammate can follow the README end-to-end in under 15 minutes: download wheel → `pipx install ./wheel` → `work-journal init` → `work-journal install-schedule` → next day, see an entry in their own OneDrive journal; the "common errors" section covers at minimum: `az login` required, OneDrive not signed in, Copilot CLI not on PATH, config validation failures
  5. Re-running migration when a v2 config.toml already exists is a no-op (does not overwrite the teammate-edited config) and logs "config already migrated, skipping"
**Plans**: 6 plans
- [x] 09-01-PLAN.md — Wave 0 test scaffolding (tests/migrate/ fixtures + 8 xfail stubs for MIG-01..05)
- [x] 09-02-PLAN.md — migrate/detect.py: MigrationSources dataclass + probe_v1_signals (7 v1-signal probes)
- [x] 09-03-PLAN.md — migrate/emit.py: infer_fields + atomic write via shared cli/init.py helpers
- [x] 09-04-PLAN.md — orchestrate.py + Config.load() splice + flip xfail stubs (MIG-02, MIG-04, MIG-05)
- [x] 09-05-PLAN.md — scripts/onboard.ps1: 7-step D-05 orchestrator (PKG-06)
- [x] 09-06-PLAN.md — README.md full rewrite + docs/REFERENCE.md (PKG-06)
**UI hint**: no

## Progress

| Phase | Plans Complete | Status | Completed |
|-------|----------------|--------|-----------|
| 1. Foundation | 7/7 | Complete    | 2026-05-08 |
| 2. Sources | 0/8 | Not started | - |
| 3. Filter + Summarize | 3/3 | Complete    | 2026-05-13 |
| 4. Orchestration + Catch-up | 0/6 | Not started | - |
| 5. Deployment + Polish | 5/5 | Complete   | 2026-05-15 |
| 6. Wheel & Portable Config Foundation | 0/6 | Not started | - |
| 7. Init Wizard | 0/TBD | Not started | - |
| 8. Scheduler Registration Subcommand | 0/TBD | Not started | - |
| 9. v1→v2 Migration + Teammate Onboarding Docs | 6/6 | Complete   | 2026-05-19 |

## Coverage

- Total v1 requirements: 57 — mapped: 57 — unmapped: 0
- Total v2 requirements: 31 — mapped: 31 — unmapped: 0
- All v1 and v2 requirements have a home; no orphans.

### v2.0 phase distribution

| Phase | Requirement count | Requirement IDs |
|-------|-------------------|-----------------|
| Phase 6 | 13 | PKG-01..05, CFG-01..05, CWD-01..03 |
| Phase 7 | 6 | INIT-01..06 |
| Phase 8 | 6 | CWD-04, SCHED-01..05 |
| Phase 9 | 6 | PKG-06, MIG-01..05 |

---
*Roadmap created: 2026-05-07*
*v2.0 phases appended: 2026-05-18*
