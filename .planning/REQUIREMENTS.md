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

## v2 Requirements

Deferred — acknowledged but not in current roadmap.

### Polish & Audit

- **V2-AUDIT-01**: Monthly drift audit detects "activity-trap" patterns (high-vague-verb density, low outcome-citation density) and surfaces a flag
- **V2-AUDIT-02**: Monthly auto-rollup that synthesizes a month's daily entries into a "highlights" summary for the same file
- **V2-REDACT-01**: User-defined codename / sensitive-keyword exclude list applied before LLM
- **V2-MOBILE-01**: Phone-rendered markdown UX (Obsidian-on-OneDrive setup documentation)
- **V2-CONNECT-01**: Connect-style impact framing helper that suggests level-context for entries
- **V2-LOCALGIT-01**: Local-git source emits `coding_session`-equivalent ActivityItems from `git log --author=<me> --since=<window>` against a configured list of local repo roots — captures pre-PR / un-pushed work that the ADO source misses. (Source idea surfaced 2026-05-09 during Phase 2 smoke testing; defer until Phase 3 dry-runs reveal whether it's a real gap or PR-only is enough.)

## Out of Scope

| Feature | Reason |
|---------|--------|
| Cloud GitHub Actions runner | Blocked by corporate Conditional Access on M365; can't see local session files; explicitly rejected during questioning |
| Self-hosted GitHub Actions runner | Adds always-running agent process and registration overhead with no upside vs Task Scheduler for a single-user job |
| Personal Access Tokens (ADO PATs) | Entra tokens (via `az` borrowing today; originally MSAL) avoid rotation and align with modern auth guidance |
| Sensitivity-label–based redaction or exclude lists in v1 | Trusting the corporate-OneDrive boundary; corp data stays in corp storage; user-defined lists deferred to v2 |
| Sending raw transcript content to the LLM | Too expensive, too noisy; deterministic pre-filter on session JSONLs is mandatory |
| MCP tools as a runtime dependency | MCP is session-only and unavailable to Task Scheduler; the script uses Graph/ADO REST directly |
| Multi-user / shared / team journal | Strictly personal |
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

**Coverage:**
- v1 requirements: 57 total (recount during roadmap creation; original header listed 53 — corrected here)
- Mapped to phases: 57
- Unmapped: 0

**Phase distribution:**
- Phase 1 (Foundation): 25 requirements
- Phase 2 (Sources): 15 requirements
- Phase 3 (Filter + Summarize): 10 requirements
- Phase 4 (Orchestration + Catch-up): 3 requirements
- Phase 5 (Deployment + Polish): 4 requirements

---
*Requirements defined: 2026-05-07*
*Last updated: 2026-05-07 — traceability populated by gsd-roadmapper*
