# Roadmap: Work Journal

**Created:** 2026-05-07
**Granularity:** standard
**Total Phases:** 5
**Coverage:** 57/57 v1 requirements mapped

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
- [x] **Phase 5: Deployment + Polish** — Windows Task Scheduler registration (daily + weekly heartbeat), install/uninstall docs, journal viewer (completed 2026-05-15)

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

## Progress

| Phase | Plans Complete | Status | Completed |
|-------|----------------|--------|-----------|
| 1. Foundation | 7/7 | Complete    | 2026-05-08 |
| 2. Sources | 0/8 | Not started | - |
| 3. Filter + Summarize | 3/3 | Complete    | 2026-05-13 |
| 4. Orchestration + Catch-up | 0/6 | Not started | - |
| 5. Deployment + Polish | 5/5 | Complete   | 2026-05-15 |

## Coverage

- Total v1 requirements: 57
- Mapped to phases: 57
- Unmapped: 0
- All v1 requirements have a home; no orphans.

---
*Roadmap created: 2026-05-07*
