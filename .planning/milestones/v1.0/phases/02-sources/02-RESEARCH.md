# Phase 2: Sources - Research

**Researched:** 2026-05-08
**Domain:** M365 Graph + ADO REST + local AI session JSONL ingestion
**Confidence:** HIGH on endpoint shapes, schema evidence, HTTP wrapper design; **MEDIUM** on the mg auth spike (could not complete a full interactive Connect-MgGraph from this session — see Spike Outcomes); HIGH that `az`-borrowed Graph tokens are insufficient.

> **POST-SPIKE RESOLUTION (2026-05-08): M365 sources HARD FAIL — deferred to v2.** Mihir ran the spike interactively. Both mgc and m365 CLI Graph-data auth paths blocked by Microsoft corp tenant admin-consent gate. Phase 2 ships with **ADO + Sessions only** (3 sources, not 6). M365-01..06 deferred to v2; D-01..D-05 superseded; mg_token.py / outlook.py / calendar.py / teams.py NOT implemented in v1. See "Spike Outcomes → mg Auth Spike" below for the full decision trail and the planner-facing scope narrowing.

## Summary

Phase 2 builds six fetchers under the locked `Source` protocol. The single highest-risk decision (D-02 mg auth) was probed in this session: I confirmed empirically that `az`-borrowed Graph tokens **cannot** read `/me/messages`, `/me/chats`, or `/me/calendarView` (403 Forbidden — the token carries admin scopes, not user-data scopes), which validates the Phase 2 pivot premise. I installed `Microsoft.Graph.Authentication` 2.36.1 and could initiate `Connect-MgGraph -UseDeviceCode` against the corp tenant — it produced a code without a CA pre-block, but I cannot prove successful completion since I cannot enter the device code from this environment. The next pre-plan step requires Mihir to run the documented Connect-MgGraph + probe sequence interactively.

The Copilot CLI session-state schema turned out to be **richer than expected** — `~/.copilot/session-state/<uuid>/events.jsonl` is well-structured with explicit `type` strings (`user.message`, `tool.execution_start`, `file`, `shell_completed`), and a `workspace.yaml` sidecar carries `cwd`, `git_root`, and `branch`. Recommendation: **include Copilot CLI in Phase 2** (do not defer to v2).

**Primary recommendations (post-spike, narrowed scope):**
1. ~~Mihir runs the Connect-MgGraph spike before the planner writes plan files.~~ **DONE 2026-05-08 — HARD FAIL.** Phase 2 ships with ADO + Sessions only. The decision-tree's "Both mg AND m365 fail with admin-consent blocks → defer M365 sources to v2" branch is the chosen path.
2. ~~`mg_token.py` shells out to `pwsh -NoProfile -Command ...`.~~ **NOT IMPLEMENTED IN V1.** The az_token shell-out remains the sole auth surface. mg_token.py / m365_token.py belong to whichever future phase resurrects M365 sources after MyAccess admin consent lands or a different first-party app becomes viable.
3. Use **single shared `sources/_http.py`** with two paginators (Graph `@odata.nextLink`, ADO `x-ms-continuationtoken`), one tenacity retry decorator handling 429+Retry-After, and a 60s per-request timeout. Per D-21, sequential. **In v1 only the ADO paginator is wired up; the Graph paginator is documented in this RESEARCH.md as a stub for the v2 phase to plug back in without rework.**
4. Land `work-journal fetch <source> --date YYYY-MM-DD` in Phase 2 — it is the natural per-source verification surface and Success Criterion 1's most direct realization. **`<source>` accepts `ado | claude | copilot` only in v1.**

## Spike Outcomes

### mg Auth Spike (D-02 PRECONDITION) — RESOLVED 2026-05-08: HARD FAIL

**Final status: HARD FAIL — defer M365 sources to v2.** Resolution recorded after Mihir ran the spike interactively. Both mgc and m365 CLI Graph-data auth paths blocked by Microsoft corp tenant admin-consent gate. The decision tree's last row (line 60: "Both mg AND m365 fail with admin-consent blocks → HARD FAIL — defer M365 sources to v2") is the chosen branch.

**Spike sequence executed by Mihir (2026-05-08):**

| Step | Command | Result |
|------|---------|--------|
| 1 | `Connect-MgGraph -Scopes Mail.Read,Chat.Read,Calendars.Read,Chat.ReadWrite,User.Read` (browser/WAM mode, interactive pwsh) | **FAILED.** `InteractiveBrowserCredential authentication failed: Method not found: 'Microsoft.Identity.Client.PublicClientApplicationBuilder Microsoft.Identity.Client.Broker.BrokerExtension.WithBroker(...)'.` MSAL/Broker assembly version mismatch in Microsoft.Graph.Authentication 2.36.1 — broker path is the only one that carries device-compliance claims. |
| 2 | Same command with `-UseDeviceCode`, code entered interactively | **FAILED with CA block.** "Your sign-in was successful but your admin requires the device requesting access to be managed by Microsoft to access this resource." Same family as Phase 1's AADSTS53003 — device-code flow does not attest device compliance even on Intune-managed laptops. |
| 3 | Pivot to m365 CLI: `npm i -g @pnp/cli-microsoft365`, `m365 setup` (Use existing app registration → ClientId `31359c7f-bd7e-475c-86db-fdb8c937548e` (legacy PnP multi-tenant), tenant `common`, public client / no secret, scripting preset, PowerShell, browser auth) | Setup completed cleanly. |
| 4 | `m365 login` (browser pop) | **FAILED with AADSTS700016.** "Application with identifier '31359c7f-bd7e-475c-86db-fdb8c937548e' was not found in the directory 'Microsoft'." The Microsoft corp tenant has not provisioned (or has explicitly removed) the PnP multi-tenant app's service principal. Path A dead. |
| 5 | Discussion of Path B (register own app via m365 setup) | **Rejected pre-attempt.** Same MyAccess admin-consent gate that Phase 1 already rejected. Path B dead by reference. |

**Pivot trigger met.** Per CONTEXT.md `<deferred>` line 60 and the decision tree above:
- **Phase 2 ships with ADO + Sessions only:** `ado.py`, `claude.py`, `copilot.py`. Three sources, not six.
- **M365-01..06 deferred to v2.** Outlook (sent mail, substantive replies), Calendar (attended meetings), Teams (chat messages) all become v2-deferred. Notes-to-Self Teams notify rung stays `[SKIP]` permanently or until admin consent lands.
- **`sources/_http.py` retains the 429 + Retry-After + nextLink/continuationtoken wrapper** — ADO needs all of it; the Graph half of the wrapper is dead code in v1 but the design is unchanged so a future v2 phase can plug Graph sources back in without rework.
- **D-01 (mg_token.py), D-02 (spike), D-03 (Chat.ReadWrite for Notes-to-Self), D-04 (dual-source auth), D-05 (mg cache) are SUPERSEDED** by the pivot section in CONTEXT.md (2026-05-08). The az_token shell-out remains the sole auth surface.
- **D-10 (Outlook drops), D-11 (Calendar drops), D-18 (email reply payload) are deferred** to the v2 phase that resurrects M365 sources.

**Why we did not pursue further auth options:**

1. **Outlook COM / Teams cache fallback** (CONTEXT.md `<deferred>`). Brittle, schema-volatile, banned by some corp policies; explicitly held as escape hatch only. With M365 dropped from v1 entirely, the escape hatch isn't needed.
2. **MyAccess admin-consent ticket.** Days-to-weeks turnaround blocks all forward progress. Phase 2 can ship today on the narrowed scope; the M365 sources can be revisited via MyAccess after the journal proves its value with PRs/work-items/sessions.
3. **WorkIQ / Copilot retrieval plane** (raised by user). Different runtime context (only available inside an interactive Claude/Copilot agent session, not from Task Scheduler), trades determinism + per-bullet citation for LLM summarization, conflicts with PROJECT.md's anti-inflation core value. Not a Phase 2 substitute. Possible Phase 3 enrichment in a later milestone.

**What this means for the planner (read carefully):**

- **Phase 2 requirement IDs in scope:** `ADO-01, ADO-02, ADO-03, ADO-04, SESS-01, SESS-02, SESS-03, SESS-04, SESS-05` (9 IDs).
- **Phase 2 requirement IDs deferred:** `M365-01, M365-02, M365-03, M365-04, M365-05, M365-06` (6 IDs). Do NOT plan for these.
- **Sources to implement:** `sources/ado.py`, `sources/claude.py`, `sources/copilot.py`, `sources/base.py` (Source protocol + ActivityItem dataclass), `sources/_http.py` (ADO-only wrapper for v1 — keep the Graph paginator skeleton as a documented stub, not code).
- **Sources NOT to implement:** `sources/outlook.py`, `sources/calendar.py`, `sources/teams.py`, `auth/mg_token.py`. Skipped entirely from v1.
- **`work-journal fetch <source>` debug subcommand:** Still recommended for Phase 2; `<source>` accepts `ado | claude | copilot` only.
- **`doctor` updates:** Drop the Graph-side check entirely from v1. Keep ADO `az` check.
- **`bootstrap` UX:** No mg/m365 spike step. Just `az login` confirmation.
- **`notify/teams.py` Notes-to-Self rung:** Stays `[SKIP]` (the `ChatScopeMissing` graceful-skip already in place). Notify rungs 2 (Windows toast) and 3 (OneDrive FAILURE-*.md) carry the load.
- **ActivityItem `kind` enum trims:** `pr_authored`, `pr_review`, `work_item`, `coding_session` (4 kinds). The `email_sent`, `email_reply`, `meeting`, `teams_message` kinds are out of v1 — leave them out of the enum entirely so dead members can't accumulate stale code paths.
- **`FetchStats` and `FetchResult` dataclasses:** Unchanged.
- **The endpoint specs and HTTP-wrapper code samples in this RESEARCH.md for Outlook/Calendar/Teams** are kept verbatim — they document the future v2 design and serve as a reference when the M365 phase resumes. The planner ignores those sections for v1 plans.

**What I executed and what happened:**

| Step | Command | Result |
|------|---------|--------|
| 1 | `pwsh --version` | PowerShell 7.5.5 at `C:\Program Files\PowerShell\7\pwsh.exe` (PATH: yes). Use `pwsh`, not `powershell.exe` (PS5.1 is on the box but blocked by execution policy on the corp profile script). |
| 2 | `Get-Module -ListAvailable Microsoft.Graph*` | Empty — module **not pre-installed**. |
| 3 | `Install-Module Microsoft.Graph.Authentication -Scope CurrentUser -Force` | Succeeded; installed v2.36.1 to `C:\Users\mihirheda\OneDrive - Microsoft\Documents\PowerShell\Modules\Microsoft.Graph.Authentication\2.36.1`. **Note:** PowerShell module path lives on OneDrive — fine, but flag in README install step. |
| 4 | `Connect-MgGraph -Scopes Mail.Read,Chat.Read,Calendars.Read,Chat.ReadWrite,User.Read -UseDeviceCode -NoWelcome` | Returned a device code (`To sign in, use a web browser…enter the code EQJ28AV3K`). **No AADSTS pre-block was emitted.** Process timed out after 120s because no human entered the code. |
| 5 | `Connect-MgGraph` (default browser/WAM mode) | Failed: `InteractiveBrowserCredential authentication failed: A window handle must be configured`. WAM mode is unusable from a non-GUI subprocess (same Phase 1 finding for AADSTS90094). |
| 6 | `az account get-access-token --resource https://graph.microsoft.com` → `Connect-MgGraph -AccessToken …` → `Invoke-MgGraphRequest GET /me/messages?$top=1` | **403 Forbidden** on /me/messages, /me/chats, /me/calendarView. Get-MgContext shows the az token's scopes: `Application.ReadWrite.All, AppRoleAssignment.ReadWrite.All, AuditLog.Read.All, DelegatedPermissionGrant.ReadWrite.All` — **admin scopes only, no Mail/Chat/Calendars**. This empirically validates the Phase 1/Phase 2 CONTEXT premise. |

**Interpretation:**
- The `Connect-MgGraph -UseDeviceCode` flow at step 4 reached the device-code page **without** a CA pre-block returning AADSTS53003 like the original Phase 1 MSAL device-code flow did. This is **circumstantial evidence** (not proof) that the Microsoft.Graph PowerShell SDK's first-party app (client ID `14d82eec-204b-4c2f-b7e8-296a70dab67e`) has a different CA evaluation than the Azure CLI client (`04b07795-…`). However, **CA evaluates per-flow at sign-in time**, so the actual block (if any) would surface only after the user pastes the code and enters credentials.
- Step 6 confirms beyond doubt that `az` is the wrong tool for Graph **user-data** calls. The Phase 2 plan must not assume otherwise.

**Pre-plan ACTION REQUIRED (Mihir, run interactively before planner writes plan files):**

```powershell
# Run from a normal PowerShell 7 shell (so the device-code URL clicks through to a real browser):
pwsh -NoProfile -Command @"
Install-Module Microsoft.Graph.Authentication -Scope CurrentUser -Force -AllowClobber
Connect-MgGraph -Scopes 'Mail.Read','Chat.Read','Calendars.Read','Chat.ReadWrite','User.Read' -UseDeviceCode -NoWelcome
Get-MgContext | Format-List ClientId, TenantId, Scopes, Account, AuthType
Invoke-MgGraphRequest -Method GET -Uri 'https://graph.microsoft.com/v1.0/me/messages?$top=1&$select=subject,receivedDateTime' | ConvertTo-Json -Depth 4
Invoke-MgGraphRequest -Method GET -Uri 'https://graph.microsoft.com/v1.0/me/chats?$top=1&$select=id,chatType' | ConvertTo-Json -Depth 4
"@
```

**Decision tree for Mihir's spike result:**

| Outcome | Action |
|---------|--------|
| Connect-MgGraph completes; both probes return 200 with real data | **PASS** — proceed with mg_token.py per D-01..05. Record token Scopes from Get-MgContext in this RESEARCH.md before planner runs. |
| Connect-MgGraph fails AADSTS53003 (device-code blocked) | **FAIL — pivot to m365 CLI.** `npm i -g @pnp/cli-microsoft365`. Same shell-out pattern; replace `pwsh` with `m365` and `Connect-MgGraph` with `m365 login`. |
| Connect-MgGraph fails AADSTS90094 (admin consent required for SDK app) | **FAIL — pivot to m365 CLI** (its first-party app may have a different consent state). |
| Both mg AND m365 fail with admin-consent blocks | **HARD FAIL — defer M365 sources to v2.** Ship ADO + Sessions only in Phase 2; M365-01..06 become v2-deferred. The plan must include a clear runtime check that Graph auth is unavailable and skips gracefully. |
| Connect-MgGraph succeeds but probe returns 403 | Scope mismatch — re-run with explicit scope set; if still 403, inspect the granted scopes via Get-MgContext. |

### Copilot CLI Session-State Spike

**Status: PASS — include in Phase 2.** [VERIFIED: live filesystem inspection]

**Directory layout:**
```
~/.copilot/session-state/
├── <session-uuid>/
│   ├── events.jsonl              # ← the data we read
│   ├── workspace.yaml            # ← cwd, git_root, branch (rich!)
│   ├── checkpoints/
│   ├── files/
│   ├── research/
│   ├── rewind-snapshots/
│   └── vscode.metadata.json
```

`session-uuid` is a v4 UUID (e.g., `0908ab08-479e-40da-857b-df9ca3e37e3f`). This is **not** a path-encoded cwd like Claude does; the cwd lives inside `workspace.yaml`.

**workspace.yaml structure** (verified):
```yaml
id: 0908ab08-479e-40da-857b-df9ca3e37e3f
cwd: C:\Users\mihirheda\source\repos\ifs
git_root: C:\Users\mihirheda\source\repos\ifs
repository: One/MCIO-SCEE-IntelligentFulfillmentService
host_type: ado
branch: users/mihirheda/ifsai-foundry-copilot
summary_count: 0
created_at: 2026-04-20T23:28:33.935Z
updated_at: 2026-04-20T23:37:17.628Z
summary: |-
  …
```

**events.jsonl structure** (verified — 19 distinct event types observed):
- `session.start` — `{data: {copilotVersion, producer, sessionId, startTime, version}}`
- `session.resume` — has nested `data.context.cwd`
- `user.message` — **prompt_count source** (count entries where `type=="user.message"`)
- `assistant.message`, `assistant.turn_start`, `assistant.turn_end`
- `tool.user_requested`, `tool.execution_start`, `tool.execution_complete` — **commands_run source**
- `file` — **files_modified source** (when context-changed-by-file event)
- `shell_completed` — **commands_run source**
- `selection`, `abort`, `function`, `hook.start/end`, `skill.invoked`, `system.notification`, `session.context_changed`, `session.model_change`

**Extraction recipes for `kind=coding_session` ActivityItem (D-14 payload):**
| Payload field | Source |
|---------------|--------|
| `tool` | constant `"copilot"` |
| `project_path` | `workspace.yaml > cwd` |
| `session_start_ts` | `events.jsonl > {type:"session.start"}.timestamp` |
| `session_end_ts` | `workspace.yaml > updated_at` (tracks active resumes) |
| `intent` | longest `user.message > data.text` (or first), trimmed 500 chars |
| `files_modified` | dedup of `file` events' file paths AND `tool.execution_start` events where the tool is the Edit/Write equivalent — confirm exact tool names by inspecting one full session in fixture-collection task |
| `commands_run` | dedup of `shell_completed > data.command` strings |
| `prompt_count` | count of `type=="user.message"` |

**Drop logic (D-13):** skip session folders whose `events.jsonl` `mtime` is outside the window; skip if zero `user.message` entries; skip if `events.jsonl > 200MB`.

**Confidence:** HIGH on directory layout and top-level event types (verified). MEDIUM on per-event payload shapes — Phase 2 implementation MUST ship a "schema-discovery" test fixture that captures one real session and the Wave 0 tests must use it; per-event payload schemas are not in any official docs and may shift between `copilotVersion` values (1.0.28 and 1.0.32 both observed in the wild here).

### Claude Code Session-State Confirmation

**Status: PASS — patterns confirmed.** [VERIFIED: live filesystem inspection]

**Directory encoding:** `~/.claude/projects/<encoded-cwd>/<session-uuid>.jsonl`. The cwd encoding is **literal path with all `\`, `/`, and `:` collapsed to `-`**, e.g., `C:\Users\mihirheda\source\repos\work-journal` → `C--Users-mihirheda-source-repos-work-journal`. **Important caveat:** because `:` and `\` and `/` all map to `-`, decoding is lossy. **Do not rely on the directory name for the project path** — every JSONL entry carries an explicit `cwd` field (verified: every entry sampled had `cwd: "C:\\Users\\mihirheda\\source\\repos\\work-journal"`). Source the project_path from the JSONL `cwd` field, not from the directory name.

**JSONL entry shapes:**

User prompt entry:
```json
{
  "parentUuid": "...",
  "isSidechain": false,
  "promptId": "...",
  "type": "user",
  "message": {"role": "user", "content": "..."},
  "uuid": "...",
  "timestamp": "2026-05-07T23:52:56.873Z",
  "userType": "external",
  "entrypoint": "cli",
  "cwd": "C:\\Users\\...",
  "sessionId": "...",
  "version": "2.1.131",
  "gitBranch": "master"
}
```

Other top-level types observed: `last-prompt`, `permission-mode`, plus the standard `assistant`, `tool_use`, `tool_result` records. Tool-use blocks live inside `message.content` array of assistant entries with shape `{type: "tool_use", name: "Edit"|"Write"|"NotebookEdit"|"Bash"|..., input: {...}}`.

**Extraction recipes:**
| Payload field | Source |
|---------------|--------|
| `tool` | constant `"claude"` |
| `project_path` | first entry's `cwd` field (NOT the directory name; lossy) |
| `session_start_ts` | first entry's `timestamp` |
| `session_end_ts` | last entry's `timestamp` (or file `mtime` if file is being actively written) |
| `intent` | longest `message.content` where `type=="user"` and content is a string (filter out `<command-message>` slash-command preambles), trimmed 500 chars |
| `files_modified` | from `assistant` entries: walk `message.content[]` where `type=="tool_use"` and `name in {"Edit","Write","NotebookEdit"}`; extract `input.file_path` |
| `commands_run` | from `assistant` entries where `tool_use.name=="Bash"`: extract `input.command` |
| `prompt_count` | count entries where `type=="user"` AND `message.role=="user"` AND content does NOT start with `<command-message>` (those are slash-command invocations, not real prompts) |

**Phase 2 sidechain caveat:** subagent invocations show as separate entries with `isSidechain: true`. Decision: **include sidechains in `commands_run`/`files_modified` aggregation but do NOT count as prompts** (a subagent's prompts are derived, not user-authored).

## mg_token.py Implementation Shape

`mg_token.py` is structurally identical to `az_token.py` (per D-05) **with one critical departure**: there is no `Get-MgAccessToken` cmdlet and no `az account get-access-token` equivalent in Microsoft.Graph 2.36.1. The cmdlet surface only supports `Connect-MgGraph`, `Invoke-MgGraphRequest`, and reflection.

**Three implementation options for the planner** (recommend Option A):

### Option A (recommended): Tiny one-shot pwsh script that reflects into GraphSession

```python
# src/work_journal/auth/mg_token.py — planner-ready skeleton
PWSH_TOKEN_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
Import-Module Microsoft.Graph.Authentication -ErrorAction Stop
# Connect uses cached refresh token from prior interactive bootstrap; non-interactive on success.
$null = Connect-MgGraph -Scopes 'Mail.Read','Chat.Read','Calendars.Read','Chat.ReadWrite','User.Read' -NoWelcome -ErrorAction Stop
# Reflect on the in-memory session to extract the bearer + expiry.
$session = [Microsoft.Graph.PowerShell.Authentication.GraphSession]::Instance
$ctx = $session.AuthContext
# AuthRecord caches the access token after Invoke-MgGraphRequest primes it; force one trivial call so the token is materialized.
$null = Invoke-MgGraphRequest -Method GET -Uri 'https://graph.microsoft.com/v1.0/$metadata' -SkipHeaderValidation -ErrorAction Stop
# Bearer is exposed via internal IAuthenticationProvider; fall back to the simpler approach: use the AccessToken from the GraphRequestSession.
$token = $session.GraphHttpClient.DefaultRequestHeaders.Authorization.Parameter
# Expiry: GraphSession does not surface it directly; fall back to a conservative 50-min window.
@{ accessToken = $token; expiresOnSec = ([DateTimeOffset]::UtcNow.AddMinutes(50).ToUnixTimeSeconds()) } | ConvertTo-Json -Compress
"""
```

**The reflection path is fragile** — Microsoft.Graph 2.36.1 internals are not API-contract. Plan tasks must include:
- A Wave 0 task that runs this script standalone and confirms it returns a parseable JSON line on the corp laptop.
- A "schema canary" test that fails loudly (so we notice on module upgrades) rather than silently returning garbage.

### Option B (fallback if Option A is too fragile): Skip token extraction; tunnel every Graph call through Invoke-MgGraphRequest

The mg sidecar process becomes a **request proxy** rather than a token issuer. Each httpx call is replaced by a pwsh `Invoke-MgGraphRequest`. Far more subprocess churn (~200ms per call, untenable for paginated fetches). **Reject unless Option A fails.**

### Option C: Use m365 CLI from the start

`m365 util accesstoken get --resource https://graph.microsoft.com --output json` returns a JSON token payload identical in shape to `az`'s. **No reflection, no fragile internals.** Trade-off: requires Node.js runtime (heavier system dep). Pick this if Mihir's spike (above) reveals the SDK's CA-blocked OR if Option A's reflection-based extraction fails Wave 0.

**Cache & exception semantics (identical to az_token.py):** `_CachedToken` dataclass, `_now_utc()`, in-memory dict by resource, refresh ≥5 min before expiry, raise `AuthExpired` on missing pwsh, missing module, Connect-MgGraph error, JSON parse failure, or subprocess timeout. `clear_cache()` test hook.

**Subprocess invocation:** `[pwsh_path, "-NoProfile", "-NonInteractive", "-Command", PWSH_TOKEN_SCRIPT]` with `encoding="utf-8"`, `timeout=30s`. `-NoProfile` is critical (skips OneDrive-hosted profile.ps1 which on PS5.1 hits an execution-policy error — verified live).

## Graph Endpoint Specifications

All endpoints rooted at `https://graph.microsoft.com/v1.0`. All `$filter` datetimes must be ISO 8601 with `Z` suffix.

### Outlook — sent mail (M365-02)

```
GET /me/mailFolders/SentItems/messages
  ?$filter=sentDateTime ge {start_iso}Z and sentDateTime lt {end_iso}Z
  &$select=id,subject,sentDateTime,toRecipients,ccRecipients,bodyPreview,internetMessageHeaders,hasAttachments,bodyPreview
  &$top=50
```

- Use `/me/mailFolders/SentItems/messages` rather than `/me/messages` filtered by `parentFolderId` — the folder-scoped endpoint is more efficient and avoids cross-folder noise. [CITED: learn.microsoft.com/en-us/graph/api/user-list-messages]
- `$top=50` (not 999) — 50 keeps Retry-After incidence low; pagination handles the rest.
- `bodyPreview` (255 chars max) for `body_first_120_chars` payload field. Per D-18, NEVER fetch full `body`.
- Pitfall #3: NO delta tokens. Window-only filter. [VERIFIED: PITFALLS.md #3]

### Outlook — substantive replies (M365-03)

Replies are messages with `conversationId` matching an inbound thread. Two-call approach:
1. List sent messages in window (above query, filter `sentDateTime`).
2. For each, classify: if `subject` starts with `RE:` or `Re:` it's a reply. Body word count gates substantive-vs-thanks (D-18: `body_word_count >= 30`).

Lighter alternative: `GET /me/messages?$filter=sentDateTime ge X and sentDateTime lt Y and isDraft eq false and (startswith(subject,'RE:') or startswith(subject,'Re:'))` — single roundtrip; relies on subject prefix. Acceptable for v1; document as such.

### Calendar — attended events (M365-04)

```
GET /me/calendarView
  ?startDateTime={start_iso}Z
  &endDateTime={end_iso}Z
  &$filter=responseStatus/response eq 'accepted' or responseStatus/response eq 'organizer'
  &$select=id,subject,start,end,organizer,attendees,bodyPreview,isAllDay,webLink
  &$top=50
```

- **Use `/calendarView`, NOT `/events`.** `/calendarView` expands recurring meetings into actual instances; `/events` returns the master series record only. [CITED: learn.microsoft.com/en-us/graph/api/user-list-calendarview]
- Filter for `accepted` AND `organizer` (organizer doesn't have a response). Drop `tentativelyAccepted`, `declined`, `notResponded`, `none`.
- Carry `attendees` (array) and `organizer` so Phase 3 can detect 1:1s for Pitfall #12 redaction (per D-11).
- Drop client-side: `isAllDay==true` events with no organizer that match birthday/holiday patterns.

### Teams — chat messages (M365-01 chats half)

**Recommendation: use `/me/chats/getAllMessages`, NOT per-chat enumeration.**

```
GET /me/chats/getAllMessages
  ?$filter=lastModifiedDateTime ge {start}Z and lastModifiedDateTime lt {end}Z
  &$top=50
```

[CITED: learn.microsoft.com/en-us/graph/api/chat-getallmessages] This is a single-call replacement for "list all my chats then list each chat's messages", which would 429 instantly on a busy day. The endpoint is **license-protected** and may require Microsoft Teams license validation — first call may return 401/403 with a license error; document remediation as "Teams license required on the user's account" (which Mihir has).

**Per-chat fallback** (if `getAllMessages` is throttled hard or blocked): `GET /me/chats?$select=id,topic,chatType` then per-chat `GET /chats/{id}/messages?$filter=...`. Worse on throttling but always available. Plan a small adapter so we can swap.

**Author/mention filter:** server-side filter does not support author/mention easily. Pull the window of messages, then client-side keep entries where `from.user.id == me.id` OR the `mentions` array contains my user-id. Carry `chatId, messageId, webUrl, body.contentType, body.content (preview only)` to support FILT-03 citations.

### Notes-to-Self chat resolution (notify/teams.py rung 1)

The current Phase 1 implementation (`resolve_notes_to_self_chat_id`) does `POST /chats` with `chatType=oneOnOne` and `members=[me]` — this is an idempotent create that returns the existing self-chat. **No change needed in Phase 2** beyond switching the token source to `mg.get_token(GRAPH_RESOURCE)` so the call carries `Chat.ReadWrite` rather than az's admin scopes. Once that swap is live, the bootstrap chatId-resolution path (currently `[SKIP]` per Phase 1 D-04) becomes live and the value persists into `state.notes_to_self_chat_id`.

## Azure DevOps Endpoint Specifications

All endpoints rooted at `https://dev.azure.com/{org}/`. Pin `api-version=7.1` on every call (per Pitfall #4). `az`-borrowed token works against ADO as already verified in Phase 1 — Phase 2 reuses `az.get_token(ADO_RESOURCE)`.

### Pull Requests authored (ADO-01)

```
GET /{org}/_apis/git/pullrequests
  ?searchCriteria.creatorId={user-descriptor-guid}
  &searchCriteria.minTime={start_iso}
  &searchCriteria.maxTime={end_iso}
  &searchCriteria.queryTimeRangeType=created
  &$top=50
  &api-version=7.1
```

[CITED: learn.microsoft.com/en-us/rest/api/azure/devops/git/pull-requests/get-pull-requests-by-project] Note: the user descriptor (a GUID) must be resolved at bootstrap via `GET /{org}/_apis/connectionData` — the `authenticatedUser.id` field. Cache in `state.json` to avoid re-resolving.

`queryTimeRangeType` accepts `created`, `updated`, `closed`. Run THREE queries and dedup on `pullRequestId` to capture all of "created OR updated OR completed in window" (ADO-01 acceptance language).

### Pull Requests reviewed (ADO-02)

```
GET /{org}/_apis/git/pullrequests
  ?searchCriteria.reviewerId={user-descriptor-guid}
  &searchCriteria.minTime={start_iso}
  &searchCriteria.maxTime={end_iso}
  &searchCriteria.queryTimeRangeType=updated
  &$top=50
  &api-version=7.1
```

For D-17's per-thread granularity: for each PR, `GET /{org}/_apis/git/repositories/{repo}/pullRequests/{id}/threads?api-version=7.1`. Walk `threads[].comments[]` filtered to `comment.author.id == me`. Compute `total_words_by_user`, `comment_count_by_user`, `has_question_mark`, `has_url`, `is_resolved` (from `thread.status`).

**Drop drive-by approvals (D-12):** for each PR-as-reviewer, fetch the user's latest vote via `/{org}/_apis/git/repositories/{repo}/pullRequests/{id}/reviewers/{userId}?api-version=7.1`. If vote == 0 (`noVote`) → drop. If vote != 0 AND no comment threads authored by user → drop (drive-by approval).

### Work Items (ADO-03)

```
POST /{org}/_apis/wit/wiql?api-version=7.1
Content-Type: application/json
{
  "query": "SELECT [System.Id] FROM WorkItems WHERE
    ([System.CreatedBy] = @Me OR [System.ChangedBy] = @Me)
    AND [System.ChangedDate] >= '{start_iso}'
    AND [System.ChangedDate] <  '{end_iso}'"
}
```

WIQL doesn't support paginated continuation — but it returns a max of 200 work-item *references*. To go deeper or to pull comments, call `GET /{org}/_apis/wit/workItems?ids=...&$expand=relations,fields&api-version=7.1` in batches of 200 IDs.

For "comment-authored-by-me-in-window": WIQL has no comment-author predicate, so:
1. Run WIQL above to get candidate WIs touched in the window.
2. For each, `GET /{org}/_apis/wit/workItems/{id}/comments?api-version=7.1-preview.4` — filter comments where `createdBy.id == me` AND `createdDate` in window. Carry `comment_word_count` per D-19.

**Pagination:** PR endpoints use `x-ms-continuationtoken` HEADER (not body). WIQL is one-shot. Handle both in the wrapper.

### ADO scope confirmation

ADO_RESOURCE `499b84ac-1321-427f-aa17-267ca6975798` works with `az` — already verified in Phase 1's bootstrap (`GET /_apis/connectionData` returned 200). Phase 2 just keeps using `az.get_token(ADO_RESOURCE)`. No changes.

## Shared HTTP Wrapper (sources/_http.py)

Per D-20, all HTTP-bearing sources go through one wrapper. Skeleton:

```python
# src/work_journal/sources/_http.py
from __future__ import annotations
import random
from collections.abc import Iterator
from typing import Any
import httpx
from tenacity import (
    retry, stop_after_attempt, retry_if_exception_type,
    wait_exponential, before_sleep_log
)
from work_journal.exceptions import WorkJournalError

DEFAULT_TIMEOUT = httpx.Timeout(connect=10.0, read=60.0, write=10.0, pool=10.0)
MAX_RETRIES = 5

class TransientHTTPError(WorkJournalError):
    """5xx, 429, network — eligible for tenacity retry."""

class PermanentHTTPError(WorkJournalError):
    """4xx (non-429), schema breaks — NOT retried."""

def _classify(resp: httpx.Response) -> None:
    if resp.status_code == 429 or 500 <= resp.status_code < 600:
        retry_after = resp.headers.get("Retry-After")
        raise TransientHTTPError(
            f"{resp.status_code} from {resp.request.url}; Retry-After={retry_after!r}"
        )
    if resp.status_code >= 400:
        raise PermanentHTTPError(f"{resp.status_code} from {resp.request.url}: {resp.text[:200]}")

def _retry_after_wait(retry_state) -> float:
    """Honor server's Retry-After header; otherwise full-jitter exponential backoff (1s..30s)."""
    exc = retry_state.outcome.exception()
    if exc and isinstance(exc, TransientHTTPError):
        # Try to extract Retry-After from message; default to full-jitter exponential.
        # (In practice: parse the int seconds from the message; 0..30 jitter cap.)
        pass
    base = min(30.0, 2 ** retry_state.attempt_number)
    return random.uniform(0, base)

@retry(
    retry=retry_if_exception_type(TransientHTTPError),
    stop=stop_after_attempt(MAX_RETRIES),
    wait=_retry_after_wait,
    reraise=True,
)
def get_with_retry(client: httpx.Client, url: str, **kw) -> httpx.Response:
    resp = client.get(url, **kw)
    _classify(resp)
    return resp

def paginate_graph(
    client: httpx.Client, url: str, headers: dict[str, str], *, page_cap: int = 100
) -> Iterator[dict[str, Any]]:
    """Yield each item from a Graph collection, following @odata.nextLink. Cap pages defensively."""
    next_url = url
    pages = 0
    while next_url and pages < page_cap:
        resp = get_with_retry(client, next_url, headers=headers, timeout=DEFAULT_TIMEOUT)
        body = resp.json()
        yield from body.get("value", [])
        next_url = body.get("@odata.nextLink")
        pages += 1

def paginate_ado(
    client: httpx.Client, url: str, headers: dict[str, str], *, page_cap: int = 100
) -> Iterator[dict[str, Any]]:
    """Yield each item from an ADO list endpoint, following x-ms-continuationtoken header."""
    cur_url = url
    pages = 0
    while cur_url and pages < page_cap:
        resp = get_with_retry(client, cur_url, headers=headers, timeout=DEFAULT_TIMEOUT)
        body = resp.json()
        yield from body.get("value", body.get("results", []))
        token = resp.headers.get("x-ms-continuationtoken")
        if not token:
            break
        # ADO appends/replaces continuationToken query arg; preserve other params.
        sep = "&" if "?" in url else "?"
        cur_url = f"{url}{sep}continuationToken={token}"
        pages += 1
```

**Defaults:**
- Per-request `read=60.0` timeout (suggested 60s; backed by: a single Graph paged request with `$top=50` returns in <2s typical; 60s is a 30x cushion that still surfaces network-level failures within Task Scheduler's run window).
- 5 retries cap (D-20).
- Page cap 100 — defensive ceiling against runaway loops; a 7-day window of one user's activity will not realistically exceed this.

**Pitfall #2/#4 mitigation lives here.** No source file ever writes a retry loop or paginates manually.

## Source-by-Source Implementation Notes

| File | Endpoint(s) | Source-local drops (D-09..D-13) | ActivityItem `kind` | Payload reference |
|------|-------------|---------------------------------|---------------------|-------------------|
| `outlook.py` (sent + replies) | `/me/mailFolders/SentItems/messages` filtered by `sentDateTime`. Replies = subject startswith `RE:`. | server-side filter; client drops sender domain in `noreply@/do-not-reply@` set; client drops messages with `internetMessageHeaders` containing `List-Unsubscribe`. | `email_sent`, `email_reply` | D-18 |
| `calendar.py` | `/me/calendarView` with `responseStatus eq 'accepted' or 'organizer'`, `$top=50`. | server-side filter; client drops `isAllDay==true` w/ organizer matching birthday/holiday patterns. Carry `attendees`, `organizer` for Phase 3 1:1 detection. | `meeting` | D-11 |
| `teams.py` (chats) | `/me/chats/getAllMessages` filtered by `lastModifiedDateTime`. | server-side time filter; client filter to author=me OR mention=me. | `teams_message` | per-chat citation: chat id + message id + webUrl |
| `ado.py` (PRs + WIs) | `/_apis/git/pullrequests` ×3 (created/updated/closed dedup); `/_apis/wit/wiql` then per-WI comments. | server-side `creatorId`/`reviewerId`; client drops vote==noVote AND drops vote!=noVote w/ no own-comments (drive-by). | `pr_authored`, `pr_review`, `work_item` | D-12, D-17 |
| `claude.py` | `~/.claude/projects/<encoded-cwd>/*.jsonl` via `glob`. | mtime outside window; zero `type=="user"` entries; file > 200MB. Open `utf-8-sig`; per-line try/except + skip; cap line length 1MB. Snapshot files where `mtime > now-60s` to a temp via `shutil.copy2` first (Pitfall #7). | `coding_session` | D-14 |
| `copilot.py` | `~/.copilot/session-state/*/events.jsonl` + `workspace.yaml`. | identical to claude.py drops. Read workspace.yaml first; if mtime outside window, skip. | `coding_session` | D-14 |

**Implementation note for claude.py and copilot.py:** the path-encoded folder name in `~/.claude/projects/` is ambiguous (lossy `:` → `-` and `\` → `-`). **Decode by reading the first valid JSONL entry's `cwd` field**, not by string-manipulating the directory name. Copilot CLI's `workspace.yaml` is unambiguous (UUID directory + explicit cwd field).

## fetch <source> Debug Subcommand

**Recommendation: ship in Phase 2** (CONTEXT defers but recommends Phase 2). Rationale: success criterion 1 ("user can invoke each source independently") is the most direct verification surface for Phase 2 outputs. Without it, the only way to test a source is through Phase 4's full `run` orchestrator. That's a long feedback loop and a credibility-damaging gap.

**CLI shape:**
```
work-journal fetch <source> [--date YYYY-MM-DD | --start ISO --end ISO] [--format json|pretty]
```
- `<source>` ∈ `{outlook, calendar, teams, ado, claude, copilot}` (positional, validated against the source registry).
- `--date YYYY-MM-DD` is shorthand for "that local-tz day" — partition via `util/timewindow`.
- Default `--format pretty`: human-readable per-item summary + per-source stats footer.
- `--format json`: machine-parseable: `{stats: FetchStats, items: [...]}`.
- Exits 0 on `fetch_status==ok` even if `kept_count==0` (legitimate light day); exits non-zero on `fetch_status==failed`.

**Implementation lives in `src/work_journal/cli/fetch.py`**, registered as a subparser alongside bootstrap/doctor/heartbeat. Reuses the same composition root.

## Pitfall Mitigation Map

| Pitfall | Locked decision | Phase 2 implementation pattern |
|---------|-----------------|---------------------------------|
| #2 Graph throttling/pagination | D-20 (shared wrapper), D-21 (sequential) | `_http.paginate_graph` honors `@odata.nextLink`; `get_with_retry` honors `Retry-After` w/ tenacity 5-retry cap; full-jitter exponential 1s..30s. No per-source retry/pagination logic. |
| #3 Delta tokens | D-09 implicit (window-only filters) | All Graph queries use `receivedDateTime ge X and lt Y` or `lastModifiedDateTime` filters. **Forbidden:** `/delta` endpoints. Lint check (or test) that no source file imports `/delta`. |
| #4 ADO scope/continuation | D-20 (shared wrapper), reuse `az_token` | `_http.paginate_ado` honors `x-ms-continuationtoken` header. ADO_RESOURCE constant already correct. `api-version=7.1` pinned in every URL builder helper. |
| #7 JSONL traps | D-13 + planner-owned defensive parsing | `claude.py`/`copilot.py` open `encoding='utf-8-sig'`; line-by-line streaming; per-line try/except → log + skip; cap line length; snapshot files with `mtime < 60s` to temp via `shutil.copy2`; skip files > 200MB with logged warning. |
| #11 TZ discipline | D-08 (sources receive UTC window from orchestrator) | Sources accept `(start_utc, end_utc)` with `tzinfo=UTC` and forward to filter strings as ISO 8601 with `Z` suffix. Sources NEVER call `datetime.now()`. Window is computed by `util/timewindow`. |

## Validation Architecture

Per the Nyquist gate, Phase 2 verification needs to be deterministically testable without live Graph/ADO/filesystem state.

### Test Framework
| Property | Value |
|----------|-------|
| Framework | `pytest` (already configured per Phase 1) |
| Config file | `pyproject.toml [tool.pytest.ini_options]` (existing) |
| HTTP mock | `respx` 0.21.x — pure-`httpx` mocking; no recorded fixtures (per CONTEXT deferred-ideas privacy concern) |
| YAML | stdlib doesn't include YAML; for copilot.py's `workspace.yaml`, add `pyyaml` (~MIT) — single-purpose dep |
| Quick run command | `pytest tests/sources -x -q` |
| Full suite command | `pytest -x` |

### Phase Requirements → Test Map

| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|--------------|
| M365-01 | Teams source returns ActivityItems for chats in window | unit + respx | `pytest tests/sources/test_teams.py -x` | Wave 0 |
| M365-02 | Outlook source returns sent emails | unit + respx | `pytest tests/sources/test_outlook.py::test_sent -x` | Wave 0 |
| M365-03 | Outlook source returns substantive replies | unit + respx | `pytest tests/sources/test_outlook.py::test_replies -x` | Wave 0 |
| M365-04 | Calendar source returns attended events; declined dropped | unit + respx | `pytest tests/sources/test_calendar.py -x` | Wave 0 |
| M365-05 | 429+Retry-After honored; 5xx retried; perm 4xx not retried | unit + respx | `pytest tests/sources/test_http.py::test_retry -x` | Wave 0 |
| M365-06 | `@odata.nextLink` followed until absent; page cap enforced | unit + respx | `pytest tests/sources/test_http.py::test_paginate_graph -x` | Wave 0 |
| ADO-01 | PR-authored fetch dedups across created/updated/closed | unit + respx | `pytest tests/sources/test_ado.py::test_pr_authored -x` | Wave 0 |
| ADO-02 | PR-review per-thread payload; drive-by drop | unit + respx | `pytest tests/sources/test_ado.py::test_pr_review_drops_driveby -x` | Wave 0 |
| ADO-03 | Work-item WIQL + comment-author filter | unit + respx | `pytest tests/sources/test_ado.py::test_work_items -x` | Wave 0 |
| ADO-04 | `x-ms-continuationtoken` header followed | unit + respx | `pytest tests/sources/test_http.py::test_paginate_ado -x` | Wave 0 |
| SESS-01 | Claude JSONL discovered via glob; mtime filter applied | unit + tmp_path | `pytest tests/sources/test_claude.py::test_glob_window -x` | Wave 0 |
| SESS-02 | Copilot session-state/UUID/events.jsonl discovered | unit + tmp_path | `pytest tests/sources/test_copilot.py::test_glob_window -x` | Wave 0 |
| SESS-03 | BOM, partial-last-line, locked-file tolerated | unit + tmp_path | `pytest tests/sources/test_jsonl.py -x` | Wave 0 |
| SESS-04 | Payload contains ONLY allowed fields (no assistant outputs) | unit + tmp_path + golden | `pytest tests/sources/test_claude.py::test_payload_minimality -x` | Wave 0 |
| SESS-05 | Unknown JSONL fields don't raise | unit + tmp_path | `pytest tests/sources/test_jsonl.py::test_schema_drift -x` | Wave 0 |

### Sampling Rate
- **Per task commit:** `pytest tests/sources/<changed_file> -x -q` (~5s)
- **Per wave merge:** `pytest tests/sources -x -q` (~30s expected once all sources land)
- **Phase gate:** `pytest -x` full suite green before `/gsd-verify-work`

### Wave 0 Gaps
- [ ] `tests/sources/conftest.py` — shared fixtures: `respx_mock`, `tmp_session_dir`, `fake_graph_message`, `fake_ado_pr`, `fake_claude_jsonl_line`
- [ ] `tests/sources/fixtures/claude_session_minimal.jsonl` — handcrafted; covers `user` entry + `assistant` w/ `tool_use` (Edit/Bash) + sidechain
- [ ] `tests/sources/fixtures/copilot_events_minimal.jsonl` + `workspace.yaml` — handcrafted; covers `session.start`, `user.message`, `tool.execution_*`, `shell_completed`
- [ ] `tests/sources/fixtures/graph_*.json` — handcrafted response shapes for `/me/messages`, `/me/calendarView`, `/me/chats/getAllMessages` (one-page and two-page each)
- [ ] `tests/sources/fixtures/ado_*.json` — handcrafted PR list, PR threads, WIQL response, work-item comments
- [ ] `respx` install: `pip install respx` (add to `[project.optional-dependencies] dev`)
- [ ] `pyyaml` install: add to `[project.dependencies]` (production dep, copilot.py needs it at runtime)

**Fixture strategy decision** (CONTEXT deferred): **hand-rolled response objects, NOT `respx` against recorded fixtures.** Recording real corp Graph/ADO responses raises a data-leak concern (response bodies contain real subjects/names). Hand-roll minimal fixtures that exercise the shape. Real schema drift is caught at runtime by SESS-05's defensive parsing pattern, not at test time.

## Open Questions for Planner

1. **mg auth spike pass/fail** — pre-plan blocker. Mihir runs the documented spike. RESEARCH.md must be updated with the result before planner writes plan files.
2. **Token extraction reflection path stability** — Option A in `mg_token.py` reflects on `[Microsoft.Graph.PowerShell.Authentication.GraphSession]::Instance.GraphHttpClient.DefaultRequestHeaders.Authorization.Parameter`. This is **internals**, not API contract. If Wave 0 reveals it's broken, fall back to Option C (m365 CLI). Plan must include a Wave 0 task that runs the script standalone and asserts it returns a usable token.
3. **Teams `getAllMessages` license/scope behavior on this tenant** — only known to fail at runtime; document remediation path (likely `Chat.Read.All` is admin scope and we can't have it; may need to fall back to per-chat enumeration).
4. **`webUrl` availability for Teams chat messages** — needed for FILT-03 citation. If Graph's `/me/chats/getAllMessages` doesn't include `webUrl`, the citation surface degrades to `chatId#messageId`. Verify in fixture-discovery task.

---

## RESEARCH COMPLETE

**Phase:** 2 - Sources
**Spike summary:** mg auth = **PARTIAL** (no AADSTS pre-block on Connect-MgGraph -UseDeviceCode, but full pass/fail requires Mihir to interactively complete device-code on the corp laptop before planner runs); az-borrowed Graph token confirmed insufficient (403 on /me/messages, /me/chats, /me/calendarView). Copilot CLI session-state schema = **PASS** — include in Phase 2 (rich event types, workspace.yaml provides cwd). Claude Code session-state = **PASS** — confirmed; source `cwd` from JSONL entries, not directory name (lossy encoding).
