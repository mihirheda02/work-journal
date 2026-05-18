# Requirements: Work Journal

**Defined:** 2026-05-07
**Core Value:** Each daily entry must reflect real outcomes and substantive contributions — never activity-as-output theater. If a day was light, the entry is light (or empty); the journal's credibility depends on never inflating.

## v1 Requirements

### Authentication

- [x] **AUTH-01**: User can run a `bootstrap` command that acquires Entra tokens for both Microsoft Graph and Azure DevOps. *(REVISED 2026-05-08: corp CA blocked MSAL device-code; bootstrap now borrows tokens via `az account get-access-token`. See `phases/01-foundation/01-CONTEXT.md` Pivot section.)*
- [x] **AUTH-02**: Token cache persists across runs encrypted under the user's Windows account. *(REVISED 2026-05-08: cache lives at `%USERPROFILE%/.azure/` and is owned by the Azure CLI; we no longer maintain a project-side DPAPI cache.)*
- [x] **AUTH-03**: Daily run uses cached tokens silently; no prompts during unattended execution. *(Satisfied: `az account get-access-token` is non-interactive when az's refresh token is fresh.)*
- [x] **AUTH-04**: When the cached token is expired or revoked (e.g., Conditional Access), the run fails with a distinct `AuthExpired` exception that triggers the failure-notify path. *(Satisfied: `auth.az_token` raises `AuthExpired` on `az` non-zero exit / `az login` required / AADSTS errors. Remediation message updated to "run `az login`".)*
- [x] **AUTH-05**: ADO REST calls authenticate with Bearer token using scope `499b84ac-1321-427f-aa17-267ca6975798/.default` — no PATs. *(Satisfied: `az account get-access-token --resource 499b84ac-...` returns a bearer with the right scopes; bootstrap probe `GET /_apis/connectionData?api-version=7.1-preview.1` returns 200.)*

### Sources — Microsoft 365

- [ ] **M365-01**: Daily run pulls Teams chat and channel messages where the user was author or @mentioned in the time window
- [ ] **M365-02**: Daily run pulls Outlook emails the user sent in the time window
- [ ] **M365-03**: Daily run pulls Outlook emails the user replied to substantively (not pure-receive) in the time window
- [ ] **M365-04**: Daily run pulls Outlook Calendar events the user attended (not declined, not tentative) in the time window
- [ ] **M365-05**: All M365 fetchers honor Graph throttling (`Retry-After` headers, exponential backoff via `tenacity`)
- [ ] **M365-06**: All M365 fetchers paginate cleanly (`@odata.nextLink` loop with safety cap)

### Sources — Azure DevOps

- [ ] **ADO-01**: Daily run pulls PRs the user authored that were created, updated, or completed in the time window
- [ ] **ADO-02**: Daily run pulls PRs the user reviewed with substantive comments (length threshold; not pure "lgtm" / emoji) in the time window
- [ ] **ADO-03**: Daily run pulls ADO work items the user created, completed, or commented on in the time window
- [ ] **ADO-04**: ADO fetchers handle continuation tokens (`x-ms-continuationtoken`) for paginated responses

### Sources — Local AI Sessions

- [ ] **SESS-01**: Daily run reads Claude Code session transcripts from `~/.claude/projects/<encoded-cwd>/*.jsonl` modified in the time window
- [ ] **SESS-02**: Daily run reads Copilot CLI session state from `~/.copilot/session-state/` modified in the time window
- [ ] **SESS-03**: Session reader is BOM-tolerant, handles partial last lines (in-progress sessions), and tolerates files locked by an active session
- [ ] **SESS-04**: Deterministic pre-filter on session JSONLs extracts only: user-authored prompts, files modified, commands run, project path, and timestamp range — NOT raw assistant outputs or tool results
- [ ] **SESS-05**: Session reader tolerates schema drift (defensive parsing — unknown fields don't break the pipeline)

### Filter (Outcomes-First Inclusion Bar)

- [x] **FILT-01**: Layer-1 deterministic pre-filter drops: pure acknowledgments ("thanks", "ok", "+1"), automated/templated emails, declined/tentative meetings, drive-by PR approvals without comments, and abandoned sessions (no prompts authored)
- [x] **FILT-02**: Layer-2 LLM prompt forbids vague-collaboration verbs (e.g., "collaborated extensively", "drove alignment") via an explicit forbidden-phrase list
- [x] **FILT-03**: Layer-2 LLM prompt requires every output bullet to cite its source artifact (PR URL, email subject + date, work-item ID, meeting title, or session project path)
- [x] **FILT-04**: Post-validation pass scans LLM output and drops any bullet that lacks a citation
- [x] **FILT-05**: Empty-input days produce an empty (or near-empty) journal entry — the LLM is skipped entirely; no synthetic content is generated

### Summarization

- [x] **SUMM-01**: Summarization invokes the GitHub Copilot CLI as a subprocess: `copilot -p <prompt>` with `--no-ask-user`, explicit UTF-8 encoding, `NO_COLOR=1`, `DEVNULL` stdin, and a hard timeout
- [x] **SUMM-02**: ANSI codes and progress banners are stripped from captured output before parsing
- [x] **SUMM-03**: Each daily entry includes a per-source status header (e.g., "Teams: 12 messages → 3 substantive"; "ADO: 2 PRs authored, 4 reviewed → 2 substantive")
- [x] **SUMM-04**: A `dry-run --date YYYY-MM-DD` CLI command produces the summary to stdout without writing to the journal — for calibration

### Journal Storage (Atomic Append)

- [x] **JOUR-01**: Journal files live at `<work-OneDrive>/work-journal/YYYY/MM.md` — one markdown file per month, year folders auto-created
- [x] **JOUR-02**: Each daily entry is appended under a `## YYYY-MM-DD` header
- [x] **JOUR-03**: Append is atomic: read full file → splice new section → write to `.tmp` → `os.replace`. NEVER `open(..., 'a')`
- [x] **JOUR-04**: Per-month file lock prevents concurrent writes
- [x] **JOUR-05**: Re-running for a date that already has a `## YYYY-MM-DD` header is a no-op (idempotent); separate `--force` flag would be required to overwrite (out of v1 scope)
- [x] **JOUR-06**: OneDrive root path is discovered via the `%OneDriveCommercial%` environment variable, with explicit error if not set

### State (Catch-up & Resumability)

- [x] **STATE-01**: `state.json` records per-source watermarks AND a global `last_successful_run` timestamp
- [x] **STATE-02**: Global `last_successful_run` advances only when ALL sources reported ok in a given run
- [x] **STATE-03**: Per-source watermarks advance independently (a Graph 429 mid-run does not lose ADO progress)
- [ ] **STATE-04**: Each run computes the time window as `(last_successful_run, now)` and partitions it by calendar day
- [ ] **STATE-05**: Catch-up window is hard-capped at 7 days; older gaps are silently skipped
- [x] **STATE-06**: All time-window math (TZ, DST, midnight boundaries, 7-day cap) lives in a single pure module isolated for unit testing
- [x] **STATE-07**: Internal time math is in UTC; only journal-day partitioning uses local timezone
- [x] **STATE-08**: State writes are atomic (same temp + `os.replace` pattern as journal writes)

### Failure Notification

- [x] **NOTIF-01**: On run failure, the script attempts to post a "Notes to Self" Teams message via Graph (`POST /me/chats/{notesToSelfId}/messages`) describing what broke and what to do (e.g., re-bootstrap)
- [x] **NOTIF-02**: If the Teams notify itself fails (e.g., AuthExpired prevents both fetch and notify), the failure falls through to: write a `FAILURE-YYYY-MM-DD.md` to OneDrive root → write to Windows Event Log → write to a local logfile
- [x] **NOTIF-03**: A separate weekly heartbeat scheduled task checks `last_successful_run` and surfaces an alarm (Event Log + toast) if it is older than 7 days

### CLI Surface

- [x] **CLI-01**: `work-journal bootstrap` — borrows tokens from `az` for Graph + ADO, validates both with probe calls, caches Notes-to-Self chatId (best-effort; skips gracefully if `Chat.ReadWrite` not granted), writes initial state. *(REVISED 2026-05-08: original spec called for "interactive Entra device-code flow"; corp CA blocked it. See `phases/01-foundation/01-CONTEXT.md` Pivot section.)*
- [x] **CLI-02**: `work-journal doctor` — checks token cache, OneDrive path, Copilot CLI availability, and prints a health report
- [ ] **CLI-03**: `work-journal run` — the daily-run entrypoint; what Task Scheduler invokes
- [x] **CLI-04**: `work-journal dry-run --date YYYY-MM-DD` — runs the full pipeline for a specific day, prints the summary, does NOT write to the journal
- [ ] **CLI-05**: `work-journal show [YYYY-MM]` — prints a journal file (current month if argument omitted)

### Deployment

- [x] **DEPLOY-01**: Project installs via `pip install -e .` in a venv; `pyproject.toml` defines a console script entry point named `work-journal`
- [ ] **DEPLOY-02**: A PowerShell install script registers two Windows Scheduled Tasks: a daily 5:30pm `work-journal run` task and a weekly heartbeat task
- [ ] **DEPLOY-03**: The daily task is configured with `StartWhenAvailable=true` (catch missed triggers when laptop wakes), `WakeToRun=true` (wake from sleep), explicit `Start In` working directory, and runs as the user (not SYSTEM)
- [ ] **DEPLOY-04**: README documents bootstrap walkthrough and uninstall steps

### Observability

- [x] **OBS-01**: All runs log structured events (`structlog`) to a rotating local logfile in `%LOCALAPPDATA%/work-journal/logs/`
- [x] **OBS-02**: Log rotation keeps last 14 days; older logs auto-pruned

## v2.0 Requirements (Packaged & Portable)

**Defined:** 2026-05-18
**Milestone goal:** Turn work-journal from "Mihir's repo-bound script" into a per-user-configurable wheel any teammate can install and run from anywhere on their machine.

### Packaging & Distribution (PKG)

- [ ] **PKG-01**: Project builds a wheel via `python -m build` producing `work_journal-<version>-py3-none-any.whl` that teammates install with `pipx install ./work_journal-*.whl`
- [ ] **PKG-02**: `pyproject.toml` declares a console-script entry point that resolves to `work-journal` on PATH after `pipx install`, on any Windows account
- [ ] **PKG-03**: Wheel includes all runtime resources (Copilot CLI prompt template, PowerShell wrapper templates, config schema) packaged via `importlib.resources` — no relative-path lookups at runtime
- [ ] **PKG-04**: Runtime dependencies are minimal and pinned; test/dev dependencies live under `[project.optional-dependencies].dev` and are excluded from the installed wheel's runtime
- [ ] **PKG-05**: Installed CLI version is discoverable via `work-journal --version` reading wheel metadata (no hardcoded version string in code)
- [ ] **PKG-06**: README documents the teammate onboarding flow: download wheel → `pipx install ./wheel` → `work-journal init` → `work-journal install-schedule`; includes a "common errors" troubleshooting section

### Per-User Configuration (CFG)

- [ ] **CFG-01**: User can store a `config.toml` at `%APPDATA%/work-journal/config.toml` (resolved via `platformdirs.user_config_dir("work-journal")`) and the runtime reads it as the per-user source of truth
- [ ] **CFG-02**: Config schema validates via pydantic v2 and includes: `ado.org`, `ado.project`, `ado.user_email`, `claude.sessions_path` (optional), `claude.enabled` (bool), `copilot.sessions_path`, `copilot.enabled` (bool), `journal.output_dir`, `journal.timezone` (IANA), `schedule.daily_time` (HH:MM local), `catchup.window_days` (int, default 7), `schema_version` (int)
- [ ] **CFG-03**: Missing or invalid `config.toml` raises a distinct `ConfigMissing` / `ConfigInvalid` exception that surfaces via the existing failure-notify ladder (with a remediation message pointing at `work-journal init`)
- [ ] **CFG-04**: `work-journal doctor` extends to print the resolved effective config (sensitive values redacted) and validates each path/field independently
- [ ] **CFG-05**: Config schema includes `schema_version: int` from day one so future v3 migrations can upgrade in place

### CLI Portability — Any Working Directory (CWD)

- [ ] **CWD-01**: Every CLI subcommand (`init`, `bootstrap`, `doctor`, `run`, `dry-run`, `show`, `install-schedule`, `uninstall-schedule`, `heartbeat`) succeeds when invoked from any working directory — not just the repo root
- [ ] **CWD-02**: All file/path resolution (state dir, log dir, prompt templates, journal output, OneDrive root) uses absolute paths derived from `config.toml`, environment variables, or `platformdirs` — no `os.getcwd()` or `Path("./...")` lookups for runtime resources
- [ ] **CWD-03**: Environment variables required by the runtime (e.g., `OneDriveCommercial`) are resolved at process start with explicit `MissingEnvVar` errors that name the variable and point at the doc that explains it
- [ ] **CWD-04**: Task Scheduler entries registered by `install-schedule` invoke the absolute path of the pipx-installed `work-journal` binary; the task succeeds regardless of the working directory the scheduler launches into

### Bootstrap & Init Wizard (INIT)

- [ ] **INIT-01**: `work-journal init` interactive wizard prompts in order: ADO org → project → user email; Claude sessions path (with explicit "I don't use Claude — disable" option); Copilot sessions path (with auto-detect default); journal output folder (default `%OneDriveCommercial%/work-journal/`); IANA timezone (auto-detect default); schedule time (default 17:30); catch-up window cap (default 7)
- [ ] **INIT-02**: Wizard sets per-source `enabled` flags explicitly based on user answers — disabled sources are skipped silently at runtime (consistent with Core Value: a light day is fine)
- [ ] **INIT-03**: Wizard validates each input before proceeding: paths exist or can be created; ADO probe (`GET /_apis/connectionData?api-version=7.1-preview.1`) succeeds with current `az` token; timezone parses via `zoneinfo`
- [ ] **INIT-04**: Wizard writes `config.toml` atomically (temp + `os.replace`) to `%APPDATA%/work-journal/`; never leaves a partial file
- [ ] **INIT-05**: Wizard supports `work-journal init --write-default` for non-interactive use: writes a commented template the user edits, then re-runs validation via `doctor`
- [ ] **INIT-06**: Re-running `init` when a config already exists is non-destructive by default (prints "config exists, use `init --reconfigure` to overwrite"); `--reconfigure` walks through with current values pre-filled as defaults

### Scheduler Registration (SCHED)

- [ ] **SCHED-01**: `work-journal install-schedule` registers a daily Windows Scheduled Task that runs `work-journal run` at the configured time, using `schtasks.exe` — teammates never edit Task Scheduler XML or click through the UI
- [ ] **SCHED-02**: The registered task is configured with `StartWhenAvailable=true`, `WakeToRun=true`, user-session context (not SYSTEM), and the absolute path to the pipx-installed `work-journal` executable (discovered via `shutil.which("work-journal")`)
- [ ] **SCHED-03**: `install-schedule` also registers the weekly heartbeat task (re-using the v1 NOTIF-03 pattern) at a fixed offset from the daily time
- [ ] **SCHED-04**: `work-journal uninstall-schedule` removes both the daily and heartbeat tasks cleanly; safe to run when tasks don't exist
- [ ] **SCHED-05**: Re-running `install-schedule` updates an existing task in place (idempotent) — never produces duplicates or leaves orphans

### v1 → v2 Migration (MIG)

- [ ] **MIG-01**: On first v2 run with no `%APPDATA%/work-journal/config.toml` present, the CLI detects an existing v1 install (state file in `%LOCALAPPDATA%/work-journal/state.json` or `.env` in a known v1 location) and offers in-place migration
- [ ] **MIG-02**: Migration reads existing environment variables, any `.env` file Mihir has, and v1 state, and writes a populated `config.toml` to `%APPDATA%/work-journal/` without re-asking the values the user already provided
- [ ] **MIG-03**: Migration preserves the existing `state.json` (watermarks, last_successful_run, processed_session_ids) so the next v2 run resumes seamlessly without reprocessing days
- [ ] **MIG-04**: Migration is a no-op when no v1 install is detected — a clean teammate install proceeds directly to the `init` wizard
- [ ] **MIG-05**: Migration emits an explicit log line summarizing what it migrated (paths, source enable flags, schedule time inferred from the existing scheduled task) so the user can verify the result

## Deferred Requirements (v3+)

### Polish & Audit (originally tagged v2; reclassified v3+ on 2026-05-18 when v2 was redefined as Packaged & Portable)

- **DEFER-AUDIT-01** (was V2-AUDIT-01): Monthly drift audit detects "activity-trap" patterns (high-vague-verb density, low outcome-citation density) and surfaces a flag
- **DEFER-AUDIT-02** (was V2-AUDIT-02): Monthly auto-rollup that synthesizes a month's daily entries into a "highlights" summary for the same file
- **DEFER-REDACT-01** (was V2-REDACT-01): User-defined codename / sensitive-keyword exclude list applied before LLM
- **DEFER-MOBILE-01** (was V2-MOBILE-01): Phone-rendered markdown UX (Obsidian-on-OneDrive setup documentation)
- **DEFER-CONNECT-01** (was V2-CONNECT-01): Connect-style impact framing helper that suggests level-context for entries
- **DEFER-LOCALGIT-01** (was V2-LOCALGIT-01): Local-git source emits `coding_session`-equivalent ActivityItems from `git log --author=<me> --since=<window>` against a configured list of local repo roots — captures pre-PR / un-pushed work that the ADO source misses. (Source idea surfaced 2026-05-09 during Phase 2 smoke testing; defer until v2.0 ships and real-teammate dry-runs reveal whether it's a real gap.)
- **DEFER-TEAMS-01** (originally v2 M365-01): Pull last-24h activity from Teams (sent messages + @mentions) — *blocked by corp Graph admin-consent on `Chat.Read` (2026-05-08 spike). Revisit when an admin-consent path opens.*

## Out of Scope

| Feature | Reason |
|---------|--------|
| Cloud GitHub Actions runner | Blocked by corporate Conditional Access on M365; can't see local session files; explicitly rejected during questioning |
| Self-hosted GitHub Actions runner | Adds always-running agent process and registration overhead with no upside vs Task Scheduler for a single-user job |
| Personal Access Tokens (ADO PATs) | Entra tokens (via `az` borrowing today; originally MSAL) avoid rotation and align with modern auth guidance |
| Sensitivity-label–based redaction or exclude lists in v1 | Trusting the corporate-OneDrive boundary; corp data stays in corp storage; user-defined lists deferred to v2 |
| Sending raw transcript content to the LLM | Too expensive, too noisy; deterministic pre-filter on session JSONLs is mandatory |
| MCP tools as a runtime dependency | MCP is session-only and unavailable to Task Scheduler; the script uses Graph/ADO REST directly |
| Multi-user / shared / team journal | Each teammate runs their own; no shared writes |
| Outlook source (sent + replies) in v2 | Removed 2026-05-18 — teammate journal value comes from ADO + sessions; Outlook adds noise without changing the outcome signal; also eliminates the second corp Graph-data auth blocker |
| Outlook Calendar source in v2 | Removed 2026-05-18 with Outlook (same rationale) |
| Internal Python package feed (Azure Artifacts) in v2 | Ships as a downloadable wheel; private feed adds setup overhead with no value for a small team |
| Cross-platform support (macOS/Linux) in v2 | Stays Windows-only (Task Scheduler + DPAPI/AppData); teammates are on Windows laptops by assumption |
| Anthropic Claude API direct integration | Using Copilot CLI for summarization keeps cost inside existing GitHub subscription |
| Real-time / streaming journal updates | Daily batch is the explicit model |
| Activity-count metrics ("12 PRs reviewed") | Counts are activity, not outcomes; explicit anti-feature |
| Sentiment tracking | Not aligned with "outcomes only" Core Value |
| Goal auto-linkage / auto-tagging | LLM mis-classification is high-cost; user does this manually at Connect time |
| Web UI / dashboard | Markdown is the UI; phone access via OneDrive app |
| Auto-overwriting past entries on re-run | Append-only is a hard invariant; `--force` overwrite deferred and gated |

## Traceability

| Requirement | Phase | Status |
|-------------|-------|--------|
| AUTH-01 | Phase 1 | Complete |
| AUTH-02 | Phase 1 | Complete |
| AUTH-03 | Phase 1 | Complete |
| AUTH-04 | Phase 1 | Complete |
| AUTH-05 | Phase 1 | Complete |
| M365-01 | Phase 2 | Pending |
| M365-02 | Phase 2 | Pending |
| M365-03 | Phase 2 | Pending |
| M365-04 | Phase 2 | Pending |
| M365-05 | Phase 2 | Pending |
| M365-06 | Phase 2 | Pending |
| ADO-01 | Phase 2 | Pending |
| ADO-02 | Phase 2 | Pending |
| ADO-03 | Phase 2 | Pending |
| ADO-04 | Phase 2 | Pending |
| SESS-01 | Phase 2 | Pending |
| SESS-02 | Phase 2 | Pending |
| SESS-03 | Phase 2 | Pending |
| SESS-04 | Phase 2 | Pending |
| SESS-05 | Phase 2 | Pending |
| FILT-01 | Phase 3 | Complete |
| FILT-02 | Phase 3 | Complete |
| FILT-03 | Phase 3 | Complete |
| FILT-04 | Phase 3 | Complete |
| FILT-05 | Phase 3 | Complete |
| SUMM-01 | Phase 3 | Complete |
| SUMM-02 | Phase 3 | Complete |
| SUMM-03 | Phase 3 | Complete |
| SUMM-04 | Phase 3 | Complete |
| JOUR-01 | Phase 1 | Complete |
| JOUR-02 | Phase 1 | Complete |
| JOUR-03 | Phase 1 | Complete |
| JOUR-04 | Phase 1 | Complete |
| JOUR-05 | Phase 1 | Complete |
| JOUR-06 | Phase 1 | Complete |
| STATE-01 | Phase 1 | Complete |
| STATE-02 | Phase 1 | Complete |
| STATE-03 | Phase 1 | Complete |
| STATE-04 | Phase 4 | Pending |
| STATE-05 | Phase 4 | Pending |
| STATE-06 | Phase 1 | Complete |
| STATE-07 | Phase 1 | Complete |
| STATE-08 | Phase 1 | Complete |
| NOTIF-01 | Phase 1 | Complete |
| NOTIF-02 | Phase 1 | Complete |
| NOTIF-03 | Phase 1 | Complete |
| CLI-01 | Phase 1 | Complete |
| CLI-02 | Phase 1 | Complete |
| CLI-03 | Phase 4 | Pending |
| CLI-04 | Phase 3 | Complete |
| CLI-05 | Phase 5 | Pending |
| DEPLOY-01 | Phase 1 | Complete |
| DEPLOY-02 | Phase 5 | Pending |
| DEPLOY-03 | Phase 5 | Pending |
| DEPLOY-04 | Phase 5 | Pending |
| OBS-01 | Phase 1 | Complete |
| OBS-02 | Phase 1 | Complete |
| PKG-01 | Phase 6 | Pending |
| PKG-02 | Phase 6 | Pending |
| PKG-03 | Phase 6 | Pending |
| PKG-04 | Phase 6 | Pending |
| PKG-05 | Phase 6 | Pending |
| PKG-06 | Phase 9 | Pending |
| CFG-01 | Phase 6 | Pending |
| CFG-02 | Phase 6 | Pending |
| CFG-03 | Phase 6 | Pending |
| CFG-04 | Phase 6 | Pending |
| CFG-05 | Phase 6 | Pending |
| CWD-01 | Phase 6 | Pending |
| CWD-02 | Phase 6 | Pending |
| CWD-03 | Phase 6 | Pending |
| CWD-04 | Phase 8 | Pending |
| INIT-01 | Phase 7 | Pending |
| INIT-02 | Phase 7 | Pending |
| INIT-03 | Phase 7 | Pending |
| INIT-04 | Phase 7 | Pending |
| INIT-05 | Phase 7 | Pending |
| INIT-06 | Phase 7 | Pending |
| SCHED-01 | Phase 8 | Pending |
| SCHED-02 | Phase 8 | Pending |
| SCHED-03 | Phase 8 | Pending |
| SCHED-04 | Phase 8 | Pending |
| SCHED-05 | Phase 8 | Pending |
| MIG-01 | Phase 9 | Pending |
| MIG-02 | Phase 9 | Pending |
| MIG-03 | Phase 9 | Pending |
| MIG-04 | Phase 9 | Pending |
| MIG-05 | Phase 9 | Pending |

**Coverage:**
- v1.0 requirements: 57 total — all mapped (Phases 1-5)
- v2.0 requirements: 31 total (PKG ×6, CFG ×5, CWD ×4, INIT ×6, SCHED ×5, MIG ×5) — all mapped (Phases 6-9)
- Mapped to phases (v1): 57
- Mapped to phases (v2): 31
- Unmapped: 0

**v2.0 phase distribution:**
- Phase 6 (Wheel & Portable Config Foundation): 13 reqs — PKG-01..05, CFG-01..05, CWD-01..03
- Phase 7 (Init Wizard): 6 reqs — INIT-01..06
- Phase 8 (Scheduler Registration Subcommand): 6 reqs — CWD-04, SCHED-01..05
- Phase 9 (v1→v2 Migration + Onboarding Docs): 6 reqs — PKG-06, MIG-01..05

---
*Requirements defined: 2026-05-07 (v1.0)*
*Last updated: 2026-05-18 — v2.0 requirements mapped to Phases 6-9 by gsd-roadmapper*
