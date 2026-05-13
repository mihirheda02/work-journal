# Work Journal

## What This Is

An automated daily AI workflow that runs on Mihir's Windows laptop at ~5:30pm, gathers everything he produced or contributed to that day across Microsoft 365 (Teams, Outlook, Calendar), Azure DevOps (PRs, reviews, work items), and local AI coding sessions (Claude Code, Copilot CLI), and appends a concise journal entry to a markdown file in his work OneDrive. The journal is for him — a real, low-fluff record of "what did I actually do" that survives memory loss and accumulates month over month.

## Core Value

Each daily entry must reflect *real outcomes and substantive contributions* — never activity-as-output theater. If a day was light, the entry is light (or empty); the journal's credibility depends on never inflating.

## Requirements

### Validated

Validated end-to-end via live smoke against real corp tenant + Copilot CLI 1.0.39 (2026-05-13):

- [x] Mine local Claude Code session JSONLs (`~/.claude/projects/`) — extract user prompts, files modified, commands run; deterministic pre-filter before AI *(Phase 2)*
- [x] Mine local Copilot CLI session state (`~/.copilot/session-state/`) — same deterministic pre-filter approach *(Phase 2)*
- [x] Pull last-24h activity from ADO (PRs authored, PRs reviewed with substantive comments, work items updated) *(Phase 2 — corp tenant 404s on `/comments` endpoint surface as `fetch_status=failed`, isolated)*
- [x] Authenticate to Microsoft Graph and Azure DevOps via Entra (`az` CLI shell-out — borrowed tokens; no PATs) *(Phase 1; Graph auth deferred to v2 — see deferred list)*
- [x] Summarize the consolidated daily digest using `copilot -p` (GitHub Copilot CLI) invoked as a subprocess *(Phase 3 — invocation contract: `-p @<temp_file> --allow-all-tools`; `-p -` does NOT read stdin in 1.0.39)*
- [x] "Outcomes + key threads" filter: include things Mihir produced/decided/changed; drop one-line acknowledgments / drive-by approvals / abandoned sessions *(Phase 3 — Layer-1 deterministic + LLM judgment + post-validator citation check; calibrated against real days, no threshold tuning needed)*

### Active

- [ ] Daily run at ~5:30pm via Windows Task Scheduler on Mihir's laptop
- [ ] Catch-up logic: each run covers the window `(last_successful_run, now)`, partitioned by calendar day, capped at 7 days
- [ ] Append to monthly journal files: `<OneDrive>/work-journal/YYYY/MM.md` (auto-create year/month files)
- [ ] On failure, send a "Notes to Self" Teams message via Graph (`POST /me/chats/{notesToSelf}/messages`) describing what broke
- [ ] All journal output stored in Mihir's Microsoft work OneDrive — accessible from phone via OneDrive app

### Deferred to v2

- Pull last-24h activity from Teams (sent messages + @mentions) — *blocked by corp Graph admin-consent (2026-05-08 spike)*
- Pull last-24h activity from Outlook (substantive emails sent + replied) — *same blocker*
- Pull last-24h activity from Outlook Calendar (meetings attended) — *same blocker*

### Out of Scope

- Cloud GitHub Actions runner — blocked by corporate conditional access on M365 and can't see local session files
- Self-hosted GitHub Actions runner — adds always-running agent process and registration overhead with no upside over a Task Scheduler entry for a single-user job
- Personal Access Tokens (ADO PATs) — Entra tokens (via `az` borrowing today; originally MSAL) avoid rotation and align with modern auth guidance
- Sensitivity-label–based redaction or exclude lists — trusting the work-OneDrive boundary; corp data stays in corp storage
- Sending raw transcript content to the LLM — too expensive, too noisy; deterministic pre-filter is mandatory
- MCP tools as a runtime dependency — they are session-only and unavailable to Task Scheduler; the script uses Graph/ADO REST directly
- Mobile app or rendered-on-phone UX in v1 — phone access is "open in OneDrive app and read"; Obsidian-on-OneDrive is a known later option but not built
- Multi-user / shared / team journal — strictly personal
- Anthropic Claude API direct integration — using Copilot CLI for summarization keeps cost inside existing subscription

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
*Last updated: 2026-05-13 after Phase 3 (filter + summarize + dry-run) completion*
