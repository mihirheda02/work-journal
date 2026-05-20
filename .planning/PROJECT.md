# Work Journal

## What This Is

An automated daily AI workflow that runs on any teammate's Windows laptop at a configured time (~5:30pm default), gathers everything they produced or contributed to that day across Azure DevOps (PRs, reviews, work items) and local AI coding sessions (Claude Code, Copilot CLI), and appends a concise journal entry to a markdown file in their work OneDrive. Distributed as a pipx-installable wheel with an interactive init wizard and one-command Task Scheduler registration. The journal is a real, low-fluff record of "what did I actually do" that survives memory loss and accumulates month over month.

## Core Value

Each daily entry must reflect *real outcomes and substantive contributions* — never activity-as-output theater. If a day was light, the entry is light (or empty); the journal's credibility depends on never inflating.

## Requirements

### Validated

- [x] Mine local Claude Code session JSONLs — extract user prompts, files modified, commands run; deterministic pre-filter before AI *(v1 Phase 2)*
- [x] Mine local Copilot CLI session state — same deterministic pre-filter approach *(v1 Phase 2)*
- [x] Pull last-24h activity from ADO (PRs authored, PRs reviewed with substantive comments, work items updated) *(v1 Phase 2)*
- [x] Authenticate to Azure DevOps via Entra (`az` CLI shell-out — borrowed tokens; no PATs) *(v1 Phase 1)*
- [x] Summarize the consolidated daily digest using `copilot -p` (GitHub Copilot CLI) invoked as a subprocess *(v1 Phase 3)*
- [x] "Outcomes + key threads" filter: include things produced/decided/changed; drop one-line acknowledgments / drive-by approvals / abandoned sessions *(v1 Phase 3)*
- [x] Daily run at configurable time via Windows Task Scheduler *(v1 Phase 5, v2 Phase 8)*
- [x] Catch-up logic: each run covers the window `(last_successful_run, now)`, partitioned by calendar day, capped at 7 days *(v1 Phase 4)*
- [x] Append to monthly journal files: `<OneDrive>/work-journal/YYYY/MM.md` *(v1 Phase 1)*
- [x] On failure, fall through Teams "Notes to Self" -> Windows toast -> OneDrive FAILURE-*.md -> Event Log -> local logfile *(v1 Phase 1)*
- [x] All journal output stored in work OneDrive — accessible from phone via OneDrive app *(v1 Phase 1)*
- [x] CLI runs from any working directory — config, state, and resources resolve via platformdirs + config.toml *(v2 Phase 6)*
- [x] Distributable wheel: `python -m build` produces .whl; teammates `pipx install ./wheel` *(v2 Phase 6)*
- [x] Per-user config.toml at `%LOCALAPPDATA%/work-journal/config.toml` via platformdirs *(v2 Phase 6)*
- [x] `work-journal init` interactive wizard with per-source enable flags *(v2 Phase 7)*
- [x] `work-journal install-schedule` / `uninstall-schedule` subcommands *(v2 Phase 8)*
- [x] In-place v1->v2 migration preserving state.json *(v2 Phase 9)*
- [x] README teammate onboarding flow with common-errors troubleshooting *(v2 Phase 9)*

### Active

(None — next milestone requirements to be defined via `/gsd-new-milestone`)

### Deferred to v3

- Pull last-24h activity from Teams (sent messages + @mentions) — *blocked by corp Graph admin-consent on `Chat.Read` (2026-05-08 spike); revisit when an admin-consent path opens*
- Monthly drift audit detects activity-trap patterns and surfaces a flag
- Monthly auto-rollup synthesizing daily entries into highlights
- User-defined codename / sensitive-keyword exclude list
- Local-git source for pre-PR / un-pushed work

### Out of Scope

- Outlook source (sent emails, substantive replies) — removed 2026-05-18; ADO + sessions carry the outcome signal
- Outlook Calendar source — removed 2026-05-18 with Outlook
- Cloud/self-hosted GitHub Actions runner — blocked by corp CA; can't see local session files
- Personal Access Tokens (ADO PATs) — Entra tokens avoid rotation
- Sending raw transcript content to the LLM — deterministic pre-filter is mandatory
- MCP tools as runtime dependency — session-only, unavailable to Task Scheduler
- Multi-user / shared / team journal — each teammate runs their own
- Cross-platform support (macOS/Linux) — Windows-only (Task Scheduler + AppData)
- Internal Python package feed — wheel download is sufficient for a small team
- Activity-count metrics ("12 PRs reviewed") — counts are activity, not outcomes; anti-feature

## Context

- **Author:** Mihir, Microsoft engineer; uses Windows 11 Enterprise; primary work is in M365 + ADO ecosystem
- **Shipped:** v2.0 on 2026-05-20 — 9 phases, 48 plans, 395 tests, 7,594 LOC Python over 13 days
- **Tech stack:** Python 3.12, httpx, tenacity, structlog, platformdirs, pydantic v2, msal/msal-extensions, questionary
- **AI engine:** GitHub Copilot CLI (`copilot -p @<file> --allow-all-tools`)
- **Auth:** Entra tokens via `az account get-access-token` (MSAL blocked by corp CA)
- **Distribution:** pipx-installable wheel; no internal package feed
- **Storage:** Work OneDrive; monthly markdown files; append-only writes

## Constraints

- **Runtime**: Python 3.x
- **Scheduler**: Windows Task Scheduler
- **Time**: Daily trigger at configurable time (default 17:30); catch-up on wake
- **Auth**: `az account get-access-token` for ADO; Graph identity calls only; personal-data Graph scopes blocked by corp admin-consent
- **AI**: GitHub Copilot CLI via subprocess
- **Storage**: Microsoft work OneDrive; monthly markdown; append-only
- **Catch-up**: Hard cap 7 days
- **Network**: Assumes corporate network/VPN reachability
- **No corp-policy violations**: Corporate content stays in corporate OneDrive

## Key Decisions

| Decision | Rationale | Outcome |
|----------|-----------|---------|
| Local Windows Task Scheduler over GH Actions | Easiest auth, can read local session files, no extra infrastructure | Good |
| Entra tokens via `az` shell-out (was MSAL) | Corp CA blocked MSAL; az borrowing works | Good |
| Python over PowerShell or Node/TS | Best HTTP/JSONL/pydantic ergonomics | Good |
| GitHub Copilot CLI as summarization engine | Already licensed, no separate billing | Good |
| Deterministic pre-filter before LLM | 95% size reduction on session JSONLs | Good |
| OneDrive (work) for storage, monthly files | Corp content in corp storage; phone access via OneDrive app | Good |
| 7-day catch-up cap | Older gaps add no real value | Good |
| Failure -> Teams Notes to Self via Graph | MCP unavailable to Task Scheduler; Graph REST works | Good |
| Outcomes + key threads inclusion bar | Real contribution signal without activity log | Good |
| Wheel + manual pipx install | No internal feed overhead for small team | Good |
| Per-user config.toml at %LOCALAPPDATA% | OS-standard, discoverable from any cwd | Good |
| install-schedule subcommand | Eliminates manual Task Scheduler fiddling | Good |
| Per-source enabled flags | Cleaner than infer-from-path-presence | Good |
| In-place v1->v2 migration | Preserves state.json, no re-prompting | Good |
| Outlook/Calendar removed from scope | ADO + sessions carry outcome signal; eliminates Graph auth blocker | Good |
| Teams deferred to v3 | Graph admin-consent still blocked | Revisit |

## Evolution

This document evolves at phase transitions and milestone boundaries.

---
*Last updated: 2026-05-20 after v2.0 milestone*
