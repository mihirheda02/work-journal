# Phase 2: Sources - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in 02-CONTEXT.md — this log preserves the alternatives considered.

**Date:** 2026-05-08
**Phase:** 2-Sources
**Areas discussed:** Graph-data auth source, Pre-filter line (source vs filter/), Session ActivityItem granularity, "Substantive" threshold ownership

---

## Graph-data Auth Source

### Q1: Which Graph-data auth source should Phase 2 lock?

| Option | Description | Selected |
|--------|-------------|----------|
| Graph PowerShell SDK shell-out | Mirrors az pattern; `Connect-MgGraph` admin-consented; new `auth/mg_token.py` parallel to `az_token.py`. | ✓ |
| Standalone MS365 MCP server (decoupled) | Fork from connect-coach; long-lived process or subprocess. Auth shape unverified for non-interactive use. | |
| m365 CLI (pnp/cli-microsoft365) | Third-party; not first-party-blessed in corp; risks AADSTS90094 wall. | |
| Local M365 clients (Outlook COM, Teams cache) | pywin32 + IndexedDB reads; brittle, no calendar via Teams cache. | |

**User's choice:** Graph PowerShell SDK shell-out
**Notes:** Pattern carry-over from Phase 1 pivot — `az` shell-out is the project's auth idiom. mgc is the closest Microsoft first-party analog for Graph data scopes.

### Q2: How do we de-risk that Connect-MgGraph itself works on the corp tenant?

| Option | Description | Selected |
|--------|-------------|----------|
| Spike during planning | Researcher runs `Connect-MgGraph` interactively against corp tenant; pivot to m365 CLI before code if it fails. | ✓ |
| Commit and discover at execute time | Plan against mgc; pivot if it fails like Phase 1's MSAL pivot. | |
| Code mgc + m365 CLI fallback chain | Both paths in `mg_token.py`; no rework but extra surface. | |

**User's choice:** Spike during planning
**Notes:** Phase 2 plan has the spike as an explicit precondition. Plan structure may change based on outcome.

### Q3: What scope set does Connect-MgGraph request? Channel messages too?

| Option | Description | Selected |
|--------|-------------|----------|
| Personal-data only | Mail.Read, Chat.Read, Calendars.Read, User.Read; channel messages out of v1. | ✓ |
| Include channel messages too | Add ChannelMessage.Read.All; admin-tier; would force MyAccess approval (rejected by pivot). | |
| Defer channel messages to v2 | Personal-data start; revisit channels in v2. | |

**User's choice:** Personal-data only — chats, mail, calendar
**Notes:** M365-01's "Teams chat AND channel messages" becomes "chats only" in v1. Channel coverage is a deferred idea.

### Q4: How do we structure token retrieval inside `auth/mg_token.py`?

| Option | Description | Selected |
|--------|-------------|----------|
| Mirror `az_token.py` exactly | Shell out per cache miss + in-memory cache; identical shape. | ✓ |
| Long-lived `pwsh` subprocess | Pipe commands to a kept-alive PowerShell process. | |
| Read mgc's token cache file directly | Brittle coupling to SDK internals. | |

**User's choice:** Mirror `az_token.py` exactly
**Notes:** Pattern parity with `az_token.py` is the simplification. Long-lived subprocess deferred.

### Q5: How does the new mg auth coexist with the existing az auth?

| Option | Description | Selected |
|--------|-------------|----------|
| Two token sources — az for ADO, mg for Graph | Dual-source split; add Chat.ReadWrite to mg scopes so notify rung 1 works again. | ✓ |
| Move ADO to mg too — single auth source | Drop az; mgc doesn't natively cover ADO resource GUID — risky. | |
| Split + leave Teams notify dead | Split, but skip Chat.ReadWrite — toast rung carries notify load. | |

**User's choice:** Two token sources, with Chat.ReadWrite added to revive Teams notify rung
**Notes:** Dual auth is the cleanest split. `notify/teams.py` graceful-skip becomes a live rung.

---

## Pre-filter Line — Source vs filter/

### Q1: Where does the line sit between source-level filtering and Phase 3's filter/ layer?

| Option | Description | Selected |
|--------|-------------|----------|
| Sources do source-local drops only | Each source drops what only IT knows; cross-cutting rules live in Phase 3. Clean boundary. | ✓ |
| Sources own all of FILT-01 | Acknowledgments + drive-by + abandoned + declined + automated all in source. Duplication risk. | |
| Sources do no filtering | Pure data conversion; defeats roadmap's 95%-reduction goal. | |

**User's choice:** Sources do source-local drops only
**Notes:** Clean line is "is it worth carrying" (source) vs "is it worth surfacing" (Phase 3 filter).

### Q2: What does the Outlook source drop vs carry?

| Option | Description | Selected |
|--------|-------------|----------|
| Server-side $filter + drop newsletters/auto-responders | Graph $filter for window/folder; client-side drop List-Unsubscribe + noreply senders. | ✓ |
| Server-side filter only | No client-side auto-template drops; bigger payload. | |
| Also drop short emails inline | Add substantive-length floor in source; couples "substantive" to source. | |

**User's choice:** Server-side $filter + drop newsletters/auto-responders
**Notes:** Substantive-length stays in Phase 3 per area 4 decision.

### Q3: Same source-local drop pattern for Calendar / ADO / Sessions — OK or redline?

| Option | Description | Selected |
|--------|-------------|----------|
| Lock these source-local drops as a set | Calendar accepted-only; ADO drive-by-approval drop; Sessions mtime + zero-prompt drop. | ✓ |
| Redline one source's drop list | Push back on a specific source. | |

**User's choice:** Lock the set
**Notes:** No redlines requested.

### Q4: Source protocol shape — do sources return raw/kept counts?

| Option | Description | Selected |
|--------|-------------|----------|
| `FetchResult(items, stats)` | Per-source raw_count, kept_count, dropped_breakdown, fetch_status. Feeds SUMM-03 header. | ✓ |
| Source yields only items, stats derived later | Loses visibility into source-local drops. | |
| Items returned, stats logged | Decouples but couples orchestrator to log scraping. | |

**User's choice:** Source returns FetchResult with items + stats
**Notes:** SUMM-03 per-source status header has clean source data; verifier has stable surface.

---

## Session ActivityItem Granularity

### Q1: What's the canonical shape of a session ActivityItem?

| Option | Description | Selected |
|--------|-------------|----------|
| One ActivityItem per session | One per session file with mtime in window; rolled-up payload. | ✓ |
| One ActivityItem per prompt | Higher fidelity; activity-trap risk (Pitfall #10). | |
| Hierarchical — session + child items | Most flexible, most complex; Phase 2 over-engineered. | |

**User's choice:** One ActivityItem per session
**Notes:** Multiple short sessions on same project still emit separate items; summarizer can group.

### Q2: What goes in the prompts: field of a session ActivityItem?

| Option | Description | Selected |
|--------|-------------|----------|
| All prompts, truncated per-prompt | Maximum signal; large payload. | |
| Capped sample — first + last + top-N by length | Bounded payload; captures intent + outcome. | |
| One synthesized intent string per session | Most aggressive size reduction. | ✓ |

**User's choice:** One synthesized intent string per session
**Notes:** Loses fidelity if user pivoted mid-session — accepted tradeoff for size + activity-trap safety.

### Q3: What about files_modified and commands_run lists?

| Option | Description | Selected |
|--------|-------------|----------|
| Deduped lists, capped at 50 each | Citation-friendly; bounded payload. | ✓ |
| Counts only, no paths | Fails FILT-03 citation requirement. | |
| Full ordered event log | Counter to 95%-reduction goal. | |

**User's choice:** Deduped lists, capped at 50 each
**Notes:** Paths normalized to repo-relative where possible.

### Q4: How do Claude Code and Copilot CLI sessions relate?

| Option | Description | Selected |
|--------|-------------|----------|
| Same shape for both | Two adapters of one source family. | ✓ |
| Per-tool kinds, different payloads | LLM handles two formats. | |
| Skip Copilot CLI in v1 | Ship Claude Code only. | |

**User's choice:** Same shape for both
**Notes:** Researcher to spike Copilot CLI schema; if undocumented and unstable, fall back to "Skip Copilot CLI in v1" — but attempt the spike.

---

## "Substantive" Threshold Ownership

### Q1: Where does the "substantive" threshold live?

| Option | Description | Selected |
|--------|-------------|----------|
| Source emits signal, Phase 3 thresholds | Sources stay dumb data carriers; one tunable bar in `inclusion.py`. | ✓ |
| Source classifies inline | Bar lives in 3 source files; tuning means code edits. | |
| Raw + Phase 3 thresholds + config knobs | Same as #1 plus TOML config; v2 candidate. | |

**User's choice:** Source emits signal, Phase 3 thresholds
**Notes:** TOML config knobs deferred — Phase 3 calibration via dry-run is the loop.

### Q2: Concretizing for ADO PR reviews — what signal does Source emit?

| Option | Description | Selected |
|--------|-------------|----------|
| Per-thread signal | Per-thread comment_count, total_words_by_user, has_question, has_url. Feeds FILT-03 citation. | ✓ |
| Per-PR rolled-up signal only | Loses thread-level detail. | |
| Per-comment full text | Largest payload; counter to 95%-reduction goal. | |

**User's choice:** Per-thread signal
**Notes:** LLM can cite "raised concern in thread" with traceable source.

### Q3: Same for Outlook M365-03 — what does the source emit for substantive replies?

| Option | Description | Selected |
|--------|-------------|----------|
| Word count + first-120-char preview, no body | Privacy-aligned (Pitfall #12); enough for citation context. | ✓ |
| Full body text | Codename leak risk; large payload. | |
| Word count only, no preview | LLM can't write a meaningful bullet. | |

**User's choice:** Word count + first-120-char preview, no body
**Notes:** Body explicitly NOT carried.

### Q4: Does Phase 2 propose threshold values, or leave them entirely for Phase 3?

| Option | Description | Selected |
|--------|-------------|----------|
| Document recommended thresholds, Phase 3 calibrates | PR review >= 20 words; email reply >= 30; work item comment >= 15. | ✓ |
| Phase 2 stays silent on values | Phase 3 picks from scratch. | |
| Phase 2 locks thresholds now | Pre-decides without dry-run data. | |

**User's choice:** Document recommended starting thresholds, Phase 3 calibrates
**Notes:** Values are starting points; `dry-run --date` is the calibration loop.

---

## Claude's Discretion

The user explicitly deferred to research/planner judgment on:

- Exact Graph endpoint shapes (filter strings, `/me/messages` vs `/me/mailFolders/SentItems/messages`, Teams `getAllMessages` vs per-chat enumeration).
- ADO REST endpoint shapes (PR filter strings, WIQL query body, `api-version` pin).
- Copilot CLI session-state schema (researcher to spike; recommend deferral if unworkable).
- Per-source retry budgets and timeouts (within the 5-retry / 60s suggested envelope).
- Test-fixture strategy (record/replay vs hand-rolled mock — hand-rolled recommended for privacy).
- `dropped_breakdown` reason taxonomy (string keys; planner picks per source).
- `pwsh` vs `powershell.exe` resolution order on Windows.

## Deferred Ideas

- Teams channel messages (M365-01 channel half) — deferred unless an admin-consent path opens.
- Copilot CLI source if schema unworkable — fall back to Claude Code only.
- `pywin32` Outlook COM / Teams cache fallback — escape hatch only.
- Long-lived `pwsh` subprocess for token cache — revisit only if startup latency dominates.
- Per-source dedicated failure notifications — current design uses SUMM-03 status header + existing failure ladder.
- Test-fixture archive (real recorded responses) — privacy concerns; hand-rolled fixtures preferred.
- `work-journal fetch <source>` debug subcommand — likely lands in Phase 2 but planner decides timing.
