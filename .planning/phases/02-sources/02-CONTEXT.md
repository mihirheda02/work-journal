# Phase 2: Sources - Context

**Gathered:** 2026-05-08
**Status:** Ready for planning (post-pivot, narrowed scope — see Pivot section below)

<pivot>
## Pivot — 2026-05-08 — M365 sources deferred to v2

**Trigger:** Mihir ran the D-02 `Connect-MgGraph` spike interactively. Both Graph-data auth paths blocked by Microsoft corp tenant admin-consent gate. Mirrors Phase 1's `az` pivot (same root cause: corp CA + admin-consent policies on Graph user-data scopes).

| Path attempted | Outcome |
|----------------|---------|
| `Connect-MgGraph` (broker/WAM) | MSAL/Broker assembly version mismatch (`Method not found: WithBroker(...)`). Broker is the only path that carries device-compliance claims. |
| `Connect-MgGraph -UseDeviceCode` | CA block: "device must be managed by Microsoft." Device-code flow doesn't attest device compliance. |
| m365 CLI with PnP multi-tenant app `31359c7f-...` | AADSTS700016: app's service principal not present in Microsoft corp tenant. |
| Register own Entra app | Same MyAccess admin-consent gate that Phase 1 already rejected. Not attempted. |

Per the original `<deferred>` line "Both mg AND m365 fail with admin-consent blocks → HARD FAIL — defer M365 sources to v2," the chosen branch is hard-fail. Phase 2 ships with **ADO + Sessions only**. M365 may be revisited in a future phase via MyAccess admin-consent ticket once journal value is proven.

### What this Pivot supersedes

- **D-01 (mg_token.py module + Graph-data auth source)** — SUPERSEDED. `mg_token.py` not implemented in v1. `az_token.py` remains the sole auth surface.
- **D-02 (mg auth spike as plan precondition)** — SUPERSEDED. Spike is done; outcome is hard-fail (recorded in 02-RESEARCH.md → Spike Outcomes).
- **D-03 (Graph scope set including Chat.ReadWrite)** — SUPERSEDED. No Graph token. Notes-to-Self Teams notify rung 1 stays `[SKIP]` permanently for v1 (existing `ChatScopeMissing` graceful-skip already in place).
- **D-04 (Dual-source auth)** — SUPERSEDED. Single-source auth in v1: `az` for ADO only.
- **D-05 (mg cache + refresh)** — SUPERSEDED. No mg cache.
- **D-10 (Outlook source drops)** — DEFERRED to v2 phase (no Outlook source in v1).
- **D-11 (Calendar source drops)** — DEFERRED to v2 phase.
- **D-18 (Email reply payload)** — DEFERRED to v2 phase.

### What this Pivot preserves

- **D-06, D-07, D-08** (Source protocol, ActivityItem dataclass, window contract) — unchanged. Still the contract for the three v1 sources.
- **D-09, D-12, D-13** (source-local drops; ADO drops; Sessions drops) — unchanged.
- **D-14, D-15** (Session granularity; Claude Code + Copilot CLI as one source family) — unchanged. Spike outcome confirmed Copilot CLI schema is rich enough to include in v1; do NOT defer Copilot CLI.
- **D-16, D-17, D-19** (Phase 3 owns substantive threshold; PR review payload; recommended thresholds) — unchanged. PR review payload (D-17) carries through verbatim.
- **D-20, D-21** (Shared HTTP wrapper; sequential per-source) — unchanged in design; only the ADO half of `_http.py` is wired up in v1, the Graph paginator is documented as a stub for the future v2 phase.

### Narrowed Phase 2 scope

- **Sources implemented:** `sources/ado.py`, `sources/claude.py`, `sources/copilot.py`, `sources/base.py` (Source protocol + ActivityItem dataclass), `sources/_http.py` (ADO-only wrapper for v1).
- **Sources NOT implemented:** `sources/outlook.py`, `sources/calendar.py`, `sources/teams.py`, `auth/mg_token.py`, `auth/m365_token.py`. None of these files land in v1.
- **`ActivityItem.kind` enum trimmed:** `pr_authored`, `pr_review`, `work_item`, `coding_session` (4 kinds — was 8). Email/meeting/teams_message kinds left out so dead enum members can't accumulate stale code paths.
- **Phase 2 requirement IDs in scope:** `ADO-01, ADO-02, ADO-03, ADO-04, SESS-01, SESS-02, SESS-03, SESS-04, SESS-05` (9 IDs).
- **Phase 2 requirement IDs deferred to v2:** `M365-01, M365-02, M365-03, M365-04, M365-05, M365-06` (6 IDs).
- **`work-journal fetch <source>` debug subcommand:** `<source>` accepts `ado | claude | copilot` only.
- **`doctor`:** Drops Graph-side check entirely from v1. Keeps ADO `az` check.
- **`bootstrap`:** No mg/m365 spike step. Just `az login` confirmation.
- **`notify/teams.py` Notes-to-Self rung 1:** Stays `[SKIP]` (no Chat.ReadWrite available). Notify rungs 2 (Windows toast) and 3 (OneDrive FAILURE-*.md) carry the load, as already wired in Phase 1.

### Why we did not pursue the alternatives

1. **Outlook COM / Teams cache fallback** (`<deferred>` escape hatch). Brittle, schema-volatile, banned by some corp policies. Held as escape hatch only; with M365 dropped from v1 entirely, it's unnecessary.
2. **MyAccess admin-consent ticket.** Days-to-weeks turnaround blocks all forward progress. Phase 2 ships today on the narrowed scope; M365 sources can be revisited via MyAccess after the journal proves value.
3. **WorkIQ / Microsoft 365 Copilot retrieval plane** (raised by Mihir, comparing to the `connect-writer` skill). Different runtime context — only available inside an interactive Claude/Copilot agent session, not from headless Task Scheduler. Trades determinism + per-bullet citations for LLM summarization, conflicts with PROJECT.md's anti-inflation core value. Possible Phase 3 enrichment in a later milestone, not a Phase 2 substitute.

### What plans MUST NOT do (to preserve the v2 re-entry path)

- Do NOT delete the M365 endpoint specifications in `02-RESEARCH.md` — they document the future v2 design.
- Do NOT delete the Graph paginator skeleton in `_http.py` — keep it as a documented stub. The future v2 phase plugs Graph sources in without redesigning the wrapper.
- Do NOT remove `M365-01..06` from `REQUIREMENTS.md` — leave them in place tagged as v2-deferred so the future phase can resurface them by ID.
- Do NOT remove `GRAPH_RESOURCE` from `auth/scopes.py` — it's harmless dead code in v1 and the future v2 phase reuses the constant.

</pivot>

<domain>
## Phase Boundary

**[V1, post-pivot 2026-05-08]** Three fetchers — Azure DevOps, Claude Code sessions, Copilot CLI sessions — each implementing a uniform `Source` protocol and yielding canonical `ActivityItem` instances for any given `(start, end)` window. Sources own their wire-protocol concerns (ADO `x-ms-continuationtoken`, BOM/partial-line/lock-tolerant JSONL streaming) and apply *source-local* deterministic drops inline.

**[V1.5/V2 — DEFERRED]** Three additional fetchers — Teams, Outlook, Calendar — once Graph-data auth becomes viable on the corp tenant (MyAccess admin-consent or alternative path).

The unifying contract: `Source.fetch(window) -> FetchResult(items=[ActivityItem...], stats=FetchStats(raw_count, kept_count, dropped_breakdown, fetch_status, error?))`. One failing source MUST NOT abort the harvest; failures are recorded as `fetch_status="failed"` and the orchestrator carries on.

**Out of this phase:** the cross-cutting "outcomes + key threads" inclusion bar (Phase 3 / FILT-01..05), any LLM call (Phase 3), the per-day orchestration loop and catch-up (Phase 4), Task Scheduler registration (Phase 5). Plus, **out of v1 entirely**: M365 sources (Outlook/Calendar/Teams) and any Graph-data auth (mg_token.py, m365_token.py).

</domain>

<decisions>
## Implementation Decisions

### Graph-data Auth (the blocker from ROADMAP.md)
- **D-01:** Lock **Microsoft Graph PowerShell SDK shell-out** as the Graph-data auth source. New module `src/work_journal/auth/mg_token.py` mirrors `auth/az_token.py` exactly — `get_token(resource: str) -> str`, in-memory cache by resource, refresh ~5 min before `expiresOn`, raises `AuthExpired` on missing `pwsh`/`mgc`, `Connect-MgGraph` required, parse failure, or subprocess timeout. Same shape, same exception class, same notify-ladder path as `az_token.py`.
- **D-02:** **Planning-phase spike, before any code lands**: run `Connect-MgGraph -Scopes Mail.Read,Chat.Read,Calendars.Read,Chat.ReadWrite,User.Read` interactively on the corp laptop and verify a probe call (`Invoke-MgGraphRequest GET /me/messages?$top=1`). If it fails the same way the original MSAL flows did (AADSTS53003 / restricted-flow / AADSTS90094), pivot the plan to **m365 CLI** before writing code. The spike's pass/fail outcome is a Phase 2 plan precondition; researcher must record it in RESEARCH.md.
- **D-03:** **Scope set is personal-data only:** `Mail.Read`, `Chat.Read`, `Calendars.Read`, `User.Read`, **plus `Chat.ReadWrite`** so Phase 1's Teams "Notes to Self" notify rung becomes viable again (Phase 1 bootstrap currently `[SKIP]`s chatId resolution because `az` lacks `Chat.ReadWrite`). Channel messages (`ChannelMessage.Read.All`) explicitly **out of v1** — admin-tier scope, would force the same MyAccess admin-consent path the pivot already rejected. M365-01's "Teams chat AND channel messages" becomes "chats only" in v1; channel coverage deferred.
- **D-04:** **Dual-source auth: `az` for ADO, `mg` for Graph.** `az` continues to serve `ADO_RESOURCE = "499b84ac-..."` for all ADO REST calls (Phase 1 already verified). `mg` serves `GRAPH_RESOURCE = "https://graph.microsoft.com"` for all Graph calls. `bootstrap` runs both probes; `doctor` checks both token caches independently. `notify/teams.py` swaps to `mg.get_token(GRAPH_RESOURCE)` so it can resolve and post to the Notes-to-Self chat with the right scopes.
- **D-05:** **Token caching mirrors `az_token.py`**: shell out per cache miss, in-memory dict by resource, `~5min` pre-expiry refresh. No long-lived `pwsh` subprocess. No reading mgc's cache file directly. Same `_CachedToken` dataclass, same `_now_utc` helper, same `clear_cache()` test hook.

### Source Protocol Shape
- **D-06:** **`Source.fetch(window) -> FetchResult`** where `FetchResult = (items: list[ActivityItem], stats: FetchStats)` and `FetchStats = (source_name, raw_count, kept_count, dropped_breakdown: dict[reason, count], fetch_status: Literal["ok","failed","partial"], error: str | None)`. Sources do NOT raise on per-item failures — they accumulate `dropped_breakdown` reasons and only set `fetch_status="failed"` on whole-source breakage (auth, network, schema unrecognizable). This contract feeds SUMM-03's per-source status header ("Teams: 12 → 3 substantive") and gives `verify_work` a stable surface.
- **D-07:** **`ActivityItem` is a frozen dataclass** with `kind: Literal[...]`, `source: str`, `occurred_at: datetime` (UTC, tz-aware), `payload: dict | typed-payload`. The `kind` enum locks in this phase: `email_sent`, `email_reply`, `meeting`, `teams_message`, `pr_authored`, `pr_review`, `work_item`, `coding_session`. Per-kind payload typing is planner's choice (TypedDict vs nested dataclass).
- **D-08:** **All sources receive a `(start_utc, end_utc)` window** computed by the orchestrator using `util/timewindow` — never compute it themselves. Sources are tz-blind beyond accepting and forwarding UTC datetimes.

### Source-Local Drop Line (vs Phase 3 filter/)
- **D-09:** **Sources do *source-local* drops only.** Each source drops what only IT knows; cross-cutting "acknowledgments / vague verbs / citation requirement" rules live in Phase 3's `filter/inclusion.py`. Clean line: source = "is this even worth carrying?", filter = "is it worth surfacing?".
- **D-10:** **Outlook source drops:** server-side via Graph `$filter` and `$select` (sentDateTime in window, kind=mail, restricted folders); client-side drop newsletters/auto-responders by `List-Unsubscribe` header presence and sender domain in a small `noreply@`/`do-not-reply@` set. Carries through: short emails — those go to Phase 3's substantive threshold (D-15).
- **D-11:** **Calendar source drops:** server-side filter to `responseStatus.response = 'accepted'` AND `start in window`; drops declined, tentative, no-response. Drops all-day birthday/holiday events. Yields `ActivityItem(kind=meeting)` with title, attendee count, organizer, optional body for Phase 3's 1:1 redaction logic (Pitfall #12 owned by Phase 3, but the source must carry attendee count + organizer so Phase 3 can detect 1:1s).
- **D-12:** **ADO source drops:** PR list filtered server-side to user-as-author OR user-as-reviewer; reviewer-side drops where the user's vote = `noVote` OR vote != `noVote` AND comment array empty (drive-by approval). Work items: created-by-me OR changed-by-me OR comment-authored-by-me-in-window only.
- **D-13:** **Sessions source drops:** skip JSONL files with `mtime` outside window; skip files with zero user-prompt entries (abandoned sessions); skip files larger than a sanity cap (e.g., 200MB) with logged warning rather than parse-attempt.

### Session ActivityItem Granularity (SESS-01..05)
- **D-14:** **One `ActivityItem(kind=coding_session)` per session file** with `mtime` in the window. Payload is a single rolled-up record:
  ```python
  {
    "tool": "claude" | "copilot",
    "project_path": str,           # decoded cwd, normalized to relative if under user home
    "session_start_ts": datetime,  # first user-prompt ts
    "session_end_ts": datetime,    # last entry ts (or file mtime for active sessions)
    "intent": str,                 # synthesized: longest user prompt OR first prompt, trimmed to 500 chars
    "files_modified": list[str],   # deduped, capped at 50, normalized to repo-relative if possible
    "commands_run": list[str],     # deduped, capped at 50
    "prompt_count": int,           # total user prompts (signal for Phase 3)
  }
  ```
  No raw assistant outputs, no tool results — SESS-04 is satisfied by construction.
- **D-15:** **Same `Source` shape for Claude Code and Copilot CLI** — implemented as two adapters of one source family. Claude Code path: `~/.claude/projects/<encoded-cwd>/*.jsonl`; extract `role=='user'` entries for prompts, tool_use blocks where name in `{Edit, Write, NotebookEdit}` for files, name in `{Bash}` for commands. Copilot CLI path: `~/.copilot/session-state/`; researcher to spike the schema in RESEARCH.md and apply equivalent extractions. If the Copilot CLI schema is undocumented and the spike concludes it's too volatile, **defer Copilot CLI to v2 and ship Claude Code only** — but Phase 2 should attempt the spike rather than skip it preemptively.

### "Substantive" Threshold Ownership (ADO-02, M365-03)
- **D-16:** **Source emits raw signal; Phase 3 owns the threshold.** ActivityItems carry the data that lets Phase 3's `inclusion.py` apply a single tunable bar across sources.
- **D-17:** **PR review payload (`kind=pr_review`):** `pr_id, pr_url, pr_title, vote (approved | waitForAuthor | rejected | approvedWithSuggestions), threads: [{thread_id, is_resolved, comment_count_by_user, total_words_by_user, has_question_mark, has_url}]`. Per-thread granularity so the LLM can cite "raised concern about X in comment thread" with traceable source (FILT-03 satisfaction path).
- **D-18:** **Email reply payload (`kind=email_reply`):** `message_id, thread_subject, in_reply_to_subject, sent_at, body_word_count, has_url, has_attachment, body_first_120_chars` for citation context. **Body is NOT carried in full** — Pitfall #12 (privacy / regret) and payload-size both push against shipping body content; word count is what Phase 3 thresholds on.
- **D-19:** **Recommended starting thresholds (Phase 3 calibrates during dry-run):** PR review substantive = `total_words_by_user across resolved+open threads >= 20`; email reply substantive = `body_word_count >= 30`; commented work item substantive = `comment_word_count >= 15`. These are starting points, not locks — Phase 3's `dry-run --date` is the calibration loop.

### Throttling, Pagination, Continuation (M365-05, M365-06, ADO-04)
- **D-20:** **Shared HTTP wrapper** in `sources/_http.py` (or similar) handles 429 + `Retry-After` (parse seconds, exponential backoff with full jitter via `tenacity`, cap retries at 5), `@odata.nextLink` loop until absent for Graph, `x-ms-continuationtoken` header loop until absent for ADO. Each source uses the wrapper — no per-endpoint retry/pagination logic. Pitfall #2, #4 mitigation lives here.
- **D-21:** **Sequential per-source fetching, sequential within source.** No `asyncio.gather` fan-out, no parallel page fetches. A single user's 7-day window is small enough that serial requests stay well under throttling thresholds (Pitfall #2 prevention).

### Claude's Discretion
The user explicitly deferred to research/planner judgment on the following — capture as decided once researched, not gray areas to re-discuss:
- **Exact Graph endpoint shapes** — `/me/messages` filter syntax (`receivedDateTime ge X and lt Y` per Pitfall #3 — never delta tokens), `/me/calendarView` parameters, `/me/chats/getAllMessages` vs per-chat enumeration for Teams. Researcher to lock in RESEARCH.md.
- **ADO REST endpoint shapes** — `/_apis/git/pullrequests` filter strings for author + reviewer roles, `/_apis/wit/wiql` query body for "work items I touched", correct `api-version` pin (likely `7.1`).
- **Copilot CLI session-state schema** — undocumented; researcher to spike and document. If irrecoverable, recommend deferring Copilot CLI to v2.
- **Per-source retry budgets and timeouts** — planner picks within the constraints (5 retries cap; per-source fetch timeout suggested 60s).
- **Test-fixture strategy** — record/replay (e.g., `respx` for httpx, recorded JSONL fixtures) vs hand-rolled mock; planner decides per source.
- **`dropped_breakdown` reason taxonomy** — string keys; planner picks per source (e.g., `"declined_meeting"`, `"drive_by_approval"`, `"newsletter_domain"`, `"abandoned_session"`).

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Project-level (always read first)
- `.planning/PROJECT.md` — core value (anti-inflation), constraints (Python 3.x, Task Scheduler, Entra-only auth, OneDrive storage, 7-day cap), `az` shell-out auth note + Phase 2 Graph-auth open question.
- `.planning/REQUIREMENTS.md` — 15 Phase 2 requirements (M365-01..06, ADO-01..04, SESS-01..05) with explicit acceptance language.
- `.planning/ROADMAP.md` §"Phase 2: Sources" — goal statement, 5 success criteria, **flagged open question** that this CONTEXT.md resolves (D-01..05).
- `.planning/STATE.md` — current position; Phase 2 is the active phase.

### Phase 1 carry-forward (auth + architecture)
- `.planning/phases/01-foundation/01-CONTEXT.md` — Phase 1 implementation decisions; **read the "Pivot — 2026-05-08" section** to understand why Graph-data auth is its own concern in Phase 2.
- `.planning/quick/260508-hcg-auth-az-pivot/SUMMARY.md` — full record of the MSAL → `az` pivot, including the "Implications for Phase 2" section that this context follows up on.
- `src/work_journal/auth/az_token.py` — the pattern `mg_token.py` mirrors. New module is structurally identical.
- `src/work_journal/auth/scopes.py` — currently exports `GRAPH_RESOURCE` and `ADO_RESOURCE`; `mg_token.py` reuses `GRAPH_RESOURCE`. No new constants needed.
- `src/work_journal/exceptions.py` — `AuthExpired` is the shared exception class; mg_token raises it on every failure path.
- `src/work_journal/notify/teams.py` — currently swallows `ChatScopeMissing` because `az` lacks `Chat.ReadWrite`; once `mg` provides that scope, this rung becomes live again.

### Stack & architecture (research outputs)
- `.planning/research/STACK.md` — version-pinned dependencies (`httpx 0.28.1`, `tenacity 9.1.4`, `python-dateutil 2.9+`, stdlib `json`/`subprocess`). No new top-level deps for Phase 2 — `mgc` is invoked as a subprocess like `az` is, so the Microsoft.Graph PowerShell module is a *system* dependency the user installs once, not a Python dep.
- `.planning/research/ARCHITECTURE.md` — `sources/` module layout (per-source files: teams.py, outlook.py, calendar.py, ado.py, claude.py, copilot.py + base.py for the protocol), `Source` protocol signature, `ActivityItem` shape (Phase 2 finalizes the `kind` enum and per-kind payloads).
- `.planning/research/PITFALLS.md` — Phase 2 must explicitly mitigate **Pitfall #2** (Graph throttling/pagination — D-20), **Pitfall #3** (delta tokens — explicitly NOT used; window-filter approach instead), **Pitfall #4** (ADO scope/continuation — D-12, D-20), **Pitfall #7** (JSONL traps — D-13 + planner-owned defensive parsing), **Pitfall #11** (timezone discipline — D-08).

### External (Microsoft / vendor docs)
- Microsoft Graph throttling — https://learn.microsoft.com/en-us/graph/throttling
- Microsoft Graph paging (`@odata.nextLink`) — https://learn.microsoft.com/en-us/graph/paging
- Microsoft Graph PowerShell SDK / `Connect-MgGraph` — https://learn.microsoft.com/en-us/powershell/microsoftgraph/get-started (the new `mg_token.py` builds on this)
- Azure DevOps Entra authentication — https://learn.microsoft.com/en-us/azure/devops/integrate/get-started/authentication/entra (resource ID `499b84ac-1321-427f-aa17-267ca6975798`)
- Azure DevOps REST continuation tokens — https://learn.microsoft.com/en-us/rest/api/azure/devops/

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- **`src/work_journal/auth/az_token.py`** — exact template for `mg_token.py`. Copy structure: `_CachedToken` dataclass, `_now_utc()` helper, `_resolve_<cmd>()` shutil.which lookup with `AuthExpired` on miss, `_fetch_token()` subprocess + JSON parse + AADSTS error detection, `_parse_expires_on()` ISO + naive-local handling, `get_token()` with cache hit/miss + refresh window, `clear_cache()` test hook.
- **`src/work_journal/auth/scopes.py`** — `GRAPH_RESOURCE` and `ADO_RESOURCE` constants already exist; mg_token reuses `GRAPH_RESOURCE`.
- **`src/work_journal/exceptions.py`** — `AuthExpired` is the cross-cutting auth exception; both az and mg raise it.
- **`src/work_journal/util/timewindow.py`** — pure-function module owning UTC↔local-tz, calendar-day partitioning, 7-day cap. Sources receive `(start_utc, end_utc)` from this module via the orchestrator (D-08).
- **`src/work_journal/state/`** — per-source watermarks already wired (STATE-01..03 complete). Phase 2 sources WRITE watermark advances via the existing `state_store.update_source_watermark(source_name, ts)` API, not by reaching into state directly.
- **`src/work_journal/notify/teams.py`** — once `mg` provides `Chat.ReadWrite`, the `ChatScopeMissing` graceful-skip path becomes a live notify rung 1.

### Established Patterns
- **Subprocess-borrowed token + in-memory cache + `AuthExpired` on failure** — the `az_token.py` shape is the project's auth idiom. `mg_token.py` follows it identically.
- **Distinct exception classes per remediable failure mode** — Phase 1 set this norm (`AuthExpired`, `OneDriveOffline`, `RungUnavailable`, `ChatScopeMissing`). Phase 2 should add only what's needed (e.g., `SourceFailed` if no existing exception fits the per-source failure semantic — though `fetch_status="failed"` in `FetchStats` may make a new exception unnecessary).
- **Atomic temp+replace for any persisted state** — Phase 2 doesn't write user data to disk (state writes go through `state_store`), so this pattern is consumed not re-implemented.
- **Pure-function utilities** — `util/timewindow` is the model. New `sources/_http.py` (HTTP wrapper) should keep IO at the edges; pure helpers (paginate iterator, retry-after parser, dropped-breakdown accumulator) testable without network.
- **Port + adapter discipline at `pipeline ↔ {sources,...}`** — Phase 2 implements concrete `Source` adapters; the (Phase 4) orchestrator never imports a source directly. Sources are registered via a `SOURCES: list[Source]` list or composition root.

### Integration Points
- **Microsoft Graph** — `mg_token.get_token(GRAPH_RESOURCE)` for bearer; `httpx` for transport; `sources/_http.py` for retry+pagination; endpoints: `/me/messages` (Outlook), `/me/calendarView` (Calendar), `/me/chats/getAllMessages` or per-chat enumeration (Teams — researcher locks). Notes-to-Self chat resolution (currently `[SKIP]` in bootstrap) becomes live with `Chat.ReadWrite`.
- **Azure DevOps** — `az.get_token(ADO_RESOURCE)` for bearer; same `sources/_http.py` wrapper but with the ADO-specific `x-ms-continuationtoken` paging strategy; endpoints: `/_apis/git/pullrequests` and `/_apis/wit/wiql`.
- **Filesystem (Sessions)** — read-only stream of `~/.claude/projects/<encoded-cwd>/*.jsonl` and `~/.copilot/session-state/**`. Open with `encoding='utf-8-sig'` for BOM tolerance; line-by-line streaming; per-line try/except + skip-with-log; cap per-line size; snapshot files with `mtime < 60s` to a temp file before reading (Pitfall #7 mitigation).
- **Windows** — `pwsh` (PowerShell 7) on PATH for `mg_token.py`. Bootstrap should `shutil.which("pwsh")` and fall back to `powershell.exe` only if the user's machine doesn't have pwsh — researcher to recommend.
- **PowerShell module** — `Microsoft.Graph` PowerShell module installed once via `Install-Module Microsoft.Graph -Scope CurrentUser`. README needs an install step. `doctor` should detect it.

</code_context>

<specifics>
## Specific Ideas

- **The mg auth spike is the highest-risk task in Phase 2.** Researcher must run `Connect-MgGraph` against the corp tenant on Mihir's laptop *before* the planner writes plan files. If it fails like the original MSAL flows did (CA blocks), the plan structure itself changes (m365 CLI vs mgc; possibly different fetcher patterns if the auth shell-out shape differs).
- **Bootstrap UX for first-time mg login**: `work-journal bootstrap` should run `az login` check, then `Connect-MgGraph -Scopes ...` interactively (browser pop), then probe both. Subsequent runs use silent `Get-MgAccessToken` (or the equivalent) without prompts. After bootstrap, the Notes-to-Self chatId resolution that currently `[SKIP]`s should succeed and persist to state — Phase 1's chatId-cache-in-state plumbing is already there.
- **`doctor` should now check both auth surfaces independently** — e.g., `[OK] Graph (mg): mihirheda@microsoft.com` / `[OK] ADO (az): Mihir Heda` / `[OK] Notes-to-Self chatId: cached` (or `[SKIP]` with reason).
- **Citation discipline starts in the source.** Every ActivityItem MUST carry the data Phase 3 needs to satisfy FILT-03 (citation per bullet): PR URL, work-item ID, email subject + sent_at, meeting title, session project_path. Source-level decisions (D-17, D-18, D-14) all point at this.

</specifics>

<deferred>
## Deferred Ideas

- **Teams channel messages (M365-01 channel half)** — `ChannelMessage.Read.All` is admin-tier; deferred unless a viable consent path opens up. v2 candidate: revisit after Phase 5 ships and the journal proves its value enough to file a MyAccess admin-consent request.
- **Copilot CLI session source if schema turns out unusable** — researcher to spike `~/.copilot/session-state/` schema; if undocumented and unstable, ship Claude Code source only and defer Copilot CLI to v2.
- **`pywin32` Outlook COM / Teams cache fallback** — only resurfaces if both `mgc` and `m365 CLI` fail the corp tenant. Hold as escape hatch, do not pre-build.
- **Long-lived `pwsh` subprocess to amortize startup cost** — D-05 picked the simpler shell-out-per-cache-miss approach. If Phase 4's orchestration shows mg startup latency dominating, revisit.
- **Per-source dedicated notification on failure** — current decision is success criterion 5's per-source status header (SUMM-03, Phase 3) plus the orchestrator's existing failure-ladder for whole-run failures. Per-source Teams Notes-to-Self pings deferred — would be notification noise if any source flakes.
- **Test-fixture archive for repeatable record-replay** — recording real Graph/ADO responses against the corp tenant raises a data-leak concern (response bodies contain real subjects/names). Defer to Phase 2 planner; recommended approach is hand-rolled response objects rather than `respx` against recorded fixtures.
- **`work-journal fetch <source>` debug subcommand** — implied by ROADMAP success criterion 1 ("user can invoke each source independently"). Could be Phase 2 or Phase 4 — planner decides; recommended to land in Phase 2 since it's the natural per-source verification surface.

### Reviewed Todos (not folded)
None — no todos cross-matched Phase 2 scope per `gsd-sdk query todo.match-phase`.

</deferred>

---

*Phase: 2-Sources*
*Context gathered: 2026-05-08*
