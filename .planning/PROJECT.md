# Work Journal

## What This Is

An automated daily AI workflow that runs on Mihir's Windows laptop at ~5:30pm, gathers everything he produced or contributed to that day across Microsoft 365 (Teams, Outlook, Calendar), Azure DevOps (PRs, reviews, work items), and local AI coding sessions (Claude Code, Copilot CLI), and appends a concise journal entry to a markdown file in his work OneDrive. The journal is for him — a real, low-fluff record of "what did I actually do" that survives memory loss and accumulates month over month.

## Core Value

Each daily entry must reflect *real outcomes and substantive contributions* — never activity-as-output theater. If a day was light, the entry is light (or empty); the journal's credibility depends on never inflating.

## Current Milestone: v2.0 Packaged & Portable

**Goal:** Turn work-journal from "Mihir's repo-bound script" into a per-user-configurable wheel any teammate can install and run from anywhere on their machine.

**Target features:**

- CLI runs from any working directory (fix env-var/path resolution rooted at repo cwd)
- Distributable wheel: `python -m build` produces `work_journal-*.whl`; teammates `pipx install ./wheel`
- Per-user `config.toml` at `%LOCALAPPDATA%/work-journal/config.toml` — ADO org/project/user, Claude sessions path (optional), Copilot sessions path, journal output folder, schedule time, timezone, catch-up window cap
- Interactive bootstrap wizard (`work-journal init`) walks ADO + paths + schedule and explicitly enables which sources the teammate has (Claude may be absent → bootstrap toggles it off, runtime skips silently)
- `work-journal install-schedule` subcommand registers the Windows Task Scheduler entry from config (no XML/UI fiddling)
- In-place v1 → v2 migration: Mihir's existing install keeps working through cutover (read v1 state, write v2 config, same state file)

## Requirements

### Validated

Validated end-to-end via live smoke against real corp tenant + Copilot CLI 1.0.39 (milestone v1.0, shipped 2026-05-15):

- [x] Mine local Claude Code session JSONLs (`~/.claude/projects/`) — extract user prompts, files modified, commands run; deterministic pre-filter before AI *(v1 Phase 2)*
- [x] Mine local Copilot CLI session state (`~/.copilot/session-state/`) — same deterministic pre-filter approach *(v1 Phase 2)*
- [x] Pull last-24h activity from ADO (PRs authored, PRs reviewed with substantive comments, work items updated) *(v1 Phase 2 — corp tenant 404s on `/comments` endpoint surface as `fetch_status=failed`, isolated)*
- [x] Authenticate to Azure DevOps via Entra (`az` CLI shell-out — borrowed tokens; no PATs) *(v1 Phase 1)*
- [x] Summarize the consolidated daily digest using `copilot -p` (GitHub Copilot CLI) invoked as a subprocess *(v1 Phase 3 — invocation contract: `-p @<temp_file> --allow-all-tools`; `-p -` does NOT read stdin in 1.0.39)*
- [x] "Outcomes + key threads" filter: include things Mihir produced/decided/changed; drop one-line acknowledgments / drive-by approvals / abandoned sessions *(v1 Phase 3 — Layer-1 deterministic + LLM judgment + post-validator citation check)*
- [x] Daily run at ~5:30pm via Windows Task Scheduler on Mihir's laptop *(v1 Phase 5)*
- [x] Catch-up logic: each run covers the window `(last_successful_run, now)`, partitioned by calendar day, capped at 7 days *(v1 Phase 4; bug fixes 2026-05-18 for chronological splice + today-gate)*
- [x] Append to monthly journal files: `<OneDrive>/work-journal/YYYY/MM.md` (auto-create year/month files) *(v1 Phase 1)*
- [x] On failure, fall through Teams "Notes to Self" → Windows toast → OneDrive `FAILURE-*.md` → Event Log → local logfile *(v1 Phase 1; toast rung added quick task 2026-05-08)*
- [x] All journal output stored in Mihir's Microsoft work OneDrive — accessible from phone via OneDrive app *(v1 Phase 1)*

### Active (v2.0)

- [ ] CLI commands resolve config, OneDrive, and state paths correctly when invoked from any working directory (not only repo root)
- [ ] Project builds a wheel artifact (`python -m build`) that teammates install via `pipx install ./work_journal-*.whl`
- [x] Per-user configuration lives in `%LOCALAPPDATA%/work-journal/config.toml` and supersedes any in-repo `.env`/dev-only config *(v2 Phase 7 — 2026-05-19; path resolves via `platformdirs.user_config_dir("work-journal", appauthor=False)` to Local AppData, matching state/logs/token-cache. Original D-03 said Roaming `%APPDATA%`; revised 2026-05-19 to match shipped behavior.)*
- [x] `work-journal init` interactive wizard collects: ADO org/project/user, Claude sessions path (optional), Copilot sessions path, journal output folder, schedule time (HH:MM local), timezone (IANA), catch-up window cap *(v2 Phase 7 — 2026-05-19; INIT-01..06 satisfied, real-laptop smoke gate passed)*
- [x] Bootstrap explicitly toggles each source on/off per teammate; disabled or absent-path sources are skipped silently at runtime *(v2 Phase 7 — 2026-05-19)*
- [ ] `work-journal install-schedule` creates/updates the daily Task Scheduler entry from config values (no manual XML or schtasks UI)
- [ ] Existing v1 install (Mihir's machine) migrates in place on first v2 run — state file preserved, new config.toml written from v1 environment + defaults

### Deferred to v3

- Pull last-24h activity from Teams (sent messages + @mentions) — *blocked by corp Graph admin-consent on `Chat.Read` (2026-05-08 spike); revisit when an admin-consent path opens*

### Out of Scope

- Outlook source (sent emails, substantive replies) — *removed from project scope 2026-05-18; teammates' journal value comes primarily from ADO + sessions, and Outlook adds noise without changing the outcome signal*
- Outlook Calendar source (attended meetings) — *removed 2026-05-18 with Outlook; same rationale*
- Cloud GitHub Actions runner — blocked by corporate conditional access on M365 and can't see local session files
- Self-hosted GitHub Actions runner — adds always-running agent process and registration overhead with no upside over a Task Scheduler entry for a single-user job
- Personal Access Tokens (ADO PATs) — Entra tokens (via `az` borrowing) avoid rotation and align with modern auth guidance
- Sensitivity-label–based redaction or exclude lists — trusting the work-OneDrive boundary; corp data stays in corp storage
- Sending raw transcript content to the LLM — too expensive, too noisy; deterministic pre-filter is mandatory
- MCP tools as a runtime dependency — they are session-only and unavailable to Task Scheduler; the script uses Graph/ADO REST directly
- Mobile app or rendered-on-phone UX in v1/v2 — phone access is "open in OneDrive app and read"; Obsidian-on-OneDrive is a known later option but not built
- Multi-user / shared / team journal — each teammate runs their own; no shared writes
- Anthropic Claude API direct integration — using Copilot CLI for summarization keeps cost inside existing subscription
- Cross-platform support (macOS/Linux) — v2 stays Windows-only (Task Scheduler + DPAPI/AppData); teammates are on Windows laptops by assumption
- Internal Python package feed (Azure Artifacts) — v2 ships as a downloadable wheel; private feed adds setup overhead with no value for a small team

## Context

- **Author:** Mihir, Microsoft engineer; uses Windows 11 Enterprise; primary work is in M365 + ADO ecosystem
- **Why now:** Connect (Microsoft performance review) writing benefits hugely from a real, dated record of contributions; ad-hoc memory of "what did I ship in March?" doesn't cut it. Keeping a journal manually has the obvious failure mode (it doesn't get kept). Automation is the only path that survives.
- **AI engine choice:** Mihir already has GitHub Copilot CLI installed and licensed. Reference: https://docs.github.com/en/copilot/how-tos/copilot-cli/automate-copilot-cli/automate-with-actions — same `copilot -p` headless pattern works from a local PowerShell or Python script, no GH Actions needed.
- **Auth choice:** Entra tokens for ADO (https://learn.microsoft.com/en-us/azure/devops/integrate/get-started/authentication/entra) and Graph. One auth surface, no PAT rotation, aligns with MS internal recommendations.
- **Session file reality:** Claude Code transcripts at `~/.claude/projects/<encoded-cwd>/*.jsonl` and Copilot CLI state at `~/.copilot/session-state/` are large (megabytes per session) and dominated by tool-result noise. The 95% size reduction lever is to extract only: user-authored prompts, files modified during the session, commands executed, and timestamp range — *then* hand that slim digest to the LLM.
- **Storage location:** Mihir's *work* OneDrive (not personal) — keeping work content inside corporate storage is the policy-clean choice and gives free phone sync via the OneDrive app.

## Constraints

- **Runtime**: Python 3.x — chosen over PowerShell for stronger HTTP / JSONL / pydantic ergonomics; chosen over Node/TS per Mihir's stated preference for PowerShell or Python on automation work
- **Scheduler**: Windows Task Scheduler (no daemon, no extra runtime, native to OS)
- **Time**: Daily trigger at ~5:30pm local; if laptop is off, runs at next wake; catch-up logic backfills missed days
- **Auth**: borrows tokens from `az account get-access-token` — works for ADO; works for Graph identity calls only. Personal-data Graph scopes (`Chat.Read`, `Mail.Read`, `Calendars.Read`) need a separate auth source — open question for Phase 2. Originally planned MSAL device-code; corp Conditional Access (AADSTS53003 / AADSTS90094) blocked every direct-MSAL flow — see `.planning/phases/01-foundation/01-CONTEXT.md` "Pivot — 2026-05-08".
- **AI**: GitHub Copilot CLI invoked via subprocess; no separate API key, no separate billing
- **Storage**: Microsoft work OneDrive folder; monthly markdown files; append-only writes
- **Catch-up window**: hard cap 7 days — older gaps are silently skipped (memory of those days is gone anyway)
- **Network**: assumes corporate network or VPN reachability for Graph and ADO; failure = Teams self-message
- **No corp-policy violations**: corporate content stays in corporate OneDrive; nothing leaves Microsoft tenancy

## Key Decisions

| Decision | Rationale | Outcome |
|----------|-----------|---------|
| Local Windows Task Scheduler over GH Actions | Easiest auth (existing M365/ADO sessions), can read local session files, no extra infrastructure for a solo job | — Pending |
| Entra tokens (`az` shell-out today; originally MSAL) over PATs | No rotation, single auth surface for ADO, modern recommended path. Phase 1 pivoted from MSAL to az after corp CA blocked every direct-MSAL flow — see `phases/01-foundation/01-CONTEXT.md` Pivot section | Decided 2026-05-08 |
| Python over PowerShell or Node/TS | Best HTTP/JSONL/pydantic ergonomics + matches user preference for PowerShell/Python on automation | — Pending |
| GitHub Copilot CLI as the summarization engine | Already licensed, no separate API/billing, headless `copilot -p` works fine | — Pending |
| Deterministic pre-filter on session JSONLs before LLM | Files are huge and noise-dominated; ~95% reduction by extracting prompts/files/commands only | — Pending |
| OneDrive (work) for storage, monthly files | Corp content in corp storage = policy-clean; phone access via OneDrive app; monthly rotation keeps files browsable | — Pending |
| 7-day catch-up cap | Older gaps add no real value — memory and session-file freshness are both lost beyond a week | — Pending |
| Failure → Teams "Notes to Self" via Graph (not MCP) | MCP tools are session-only; Graph REST works from a Task Scheduler job using the same Entra token | — Pending |
| Outcomes + key threads as the inclusion bar | Captures real contribution signal without becoming an activity log; "produced/decided/changed" + meaningful multi-turn threads | — Pending |
| Wheel + manual `pipx install` for distribution | Avoids standing up an internal Python feed for a small team; teammates download wheel artifact and `pipx install ./wheel`; each repo update produces a new wheel | Decided 2026-05-18 (v2 kickoff) |
| Per-user `config.toml` at `%LOCALAPPDATA%/work-journal/config.toml` | OS-standard per-user location resolved by `platformdirs.user_config_dir("work-journal", appauthor=False)` (defaults to `roaming=False`, so Local); discoverable from any cwd; one source of truth for ADO/paths/schedule/timezone; matches state/logs/token-cache which all live under `%LOCALAPPDATA%` too | Decided 2026-05-18 (v2 kickoff); path revised 2026-05-19 (was `%APPDATA%` in original — shipped impl resolved to Local, kept Local) |
| `work-journal install-schedule` subcommand registers Task Scheduler entry | Eliminates manual XML/schtasks-UI fiddling for teammates; reuses already-validated v1 PowerShell scheduling pattern under the hood | Decided 2026-05-18 (v2 kickoff) |
| Bootstrap explicitly enables sources per-teammate | Cleaner observability than "infer from path presence"; bootstrap walks "do you have Claude installed?" and writes explicit toggle; runtime skips disabled sources silently | Decided 2026-05-18 (v2 kickoff) |
| In-place v1 → v2 migration on first v2 run | Mihir's existing install must keep working through the cutover; v2 reads v1 env/state, writes new `config.toml`, preserves the state file | Decided 2026-05-18 (v2 kickoff) |
| Outlook (sent + replies + calendar) removed from project scope | Teammate value comes primarily from ADO + sessions; Outlook adds noise without changing the outcome signal; eliminates the second Graph-data auth blocker | Decided 2026-05-18 (v2 kickoff) |
| Teams source deferred to v3 (still blocked by Graph admin-consent) | `Chat.Read` requires admin consent that corp tenant denied during 2026-05-08 spike; revisit when an admin-consent path opens | Decided 2026-05-18 (v2 kickoff) |

## Evolution

This document evolves at phase transitions and milestone boundaries.

**After each phase transition** (via `/gsd-transition`):
1. Requirements invalidated? → Move to Out of Scope with reason
2. Requirements validated? → Move to Validated with phase reference
3. New requirements emerged? → Add to Active
4. Decisions to log? → Add to Key Decisions
5. "What This Is" still accurate? → Update if drifted

**After each milestone** (via `/gsd-complete-milestone`):
1. Full review of all sections
2. Core Value check — still the right priority?
3. Audit Out of Scope — reasons still valid?
4. Update Context with current state

---
*Last updated: 2026-05-19 — Phase 7 (init wizard) complete + post-Phase-7 polish: wizard UX (quick-260519-g8e) and D-03 revised from `%APPDATA%` to `%LOCALAPPDATA%` to match shipped behavior*
