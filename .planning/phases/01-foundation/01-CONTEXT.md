# Phase 1: Foundation - Context

**Gathered:** 2026-05-07
**Status:** Ready for planning

<domain>
## Phase Boundary

Build the trust primitives the entire pipeline depends on, with no business logic, sources, or LLM yet:

- **Auth** — MSAL device-code bootstrap, DPAPI-encrypted token cache, silent refresh for both Graph and ADO scopes, distinct `AuthExpired` exception class for the non-interactive failure path.
- **Atomic journal write** — read-splice-temp-`os.replace` on `<OneDrive>/work-journal/YYYY/MM.md`, idempotent on `## YYYY-MM-DD` headers, per-month file lock; never `open(..., 'a')`.
- **Atomic state persistence** — `state.json` in `%LOCALAPPDATA%/work-journal/` with per-source watermarks, global `last_successful_run`, `schema_version`, atomic temp+replace writes.
- **Failure-notify ladder** — Teams "Notes to Self" via Graph → `FAILURE-YYYY-MM-DD.md` on OneDrive root → Windows Event Log → local logfile, with each rung independently invocable.
- **Time-window math** — single pure module (`util/timewindow.py`) owning UTC↔local-tz, calendar-day partitioning, 7-day cap. Heavily unit-tested.
- **CLI surface** — `work-journal bootstrap` (interactive Entra device-code flow + validation) and `work-journal doctor` (token cache, OneDrive path, Copilot CLI, state.json, last-run-age health checks). Plus `work-journal heartbeat` for NOTIF-03.
- **Observability** — `structlog` with dual sinks (JSON to rotating file, key=value to stdout), 14-day daily rotation in `%LOCALAPPDATA%/work-journal/logs/`.
- **Packaging** — `pip install -e .` with `pyproject.toml` console-script entry point named `work-journal`.

Out of this phase: any source fetcher, any LLM call, any orchestration loop, any Task Scheduler registration, any `run`/`dry-run`/`show` subcommand. Those are Phases 2–5.

</domain>

<decisions>
## Implementation Decisions

### CLI Framework
- **D-01:** Use **stdlib `argparse`** for the `work-journal` command and all subcommands. Zero new deps; matches the project's "minimal deps" stance from PROJECT.md and STACK.md. Subparser per subcommand. Help text plain — acceptable for a single-user tool.

### Data Model Style
- **D-02:** **Mixed-style models.** Use **pydantic v2** for the persisted/loaded types (`RunState`, `SourceWatermark`, `Config`) so a corrupted or schema-drifted `state.json` raises a structured `ValidationError` with field paths instead of failing later as `AttributeError`. Use **frozen `@dataclass`** for the in-memory pass-through types (`ActivityItem`, `DaySummary`, `DayWindow`) to keep them lightweight and stdlib-only.
- **D-03:** `RunState` MUST carry an explicit `schema_version: int` field from day one (start at `1`). All future migrations gate on it. No silent auto-upgrade — bad version = explicit error with remediation guidance.

### Logging Format & Rotation
- **D-04:** **Dual sinks** via `structlog`:
  - **File sink** — JSON-line renderer to `%LOCALAPPDATA%/work-journal/logs/work-journal.log`. Greppable with `jq` after the fact when something needs debugging.
  - **stdout sink** — key=value (ConsoleRenderer with timestamps) for interactive subcommands (`bootstrap`, `doctor`, future `dry-run`). Eye-scannable when running by hand.
- **D-05:** **Daily rotation, keep 14 days** via `logging.handlers.TimedRotatingFileHandler(when='midnight', backupCount=14)`. Active file is `work-journal.log`; rotated files are `work-journal.log.YYYY-MM-DD`. Anything older than 14 days is auto-deleted. Matches OBS-02 as written.
- **D-06:** **Operational logs ≠ journal content.** Operational logs are local-only (`%LOCALAPPDATA%`), short-retention, and contain script housekeeping (run started, retries, errors). The user-facing journal in OneDrive is append-only forever (JOUR-01..06) and is unaffected by log rotation. This distinction must be reinforced in `doctor` output and in the README so the user is never confused about what gets deleted.

### Heartbeat Task
- **D-07:** Implement NOTIF-03's weekly staleness alarm as a **`work-journal heartbeat` Python subcommand**, not a separate PowerShell script. Reuses the same `state.py` loader, the same `notify.teams` ladder, and the same logging — eliminates schema-drift risk where a renamed `state.json` field would silently break the alarm itself (the worst possible failure mode for an alarm). The Task Scheduler registration script (Phase 5, DEPLOY-02) writes two task entries pointing at the same Python interpreter; only the trigger and subcommand differ. Cold-start cost (~500ms Python venv warm-up) is irrelevant for a weekly check.

### Claude's Discretion
The user explicitly deferred to research/planner judgment on the following — capture as decided once researched, not gray areas to re-discuss:
- **Notes-to-Self chat resolution** — discover at bootstrap and cache the chatId in `state.json` vs resolve every run vs newer `chatType eq 'selfChat'` filter. Researcher to confirm current Graph API semantics and recommend; pitfall #6 in the failure-feedback section already flags this.
- **File-lock implementation** — stdlib `msvcrt.locking` (Windows-only, no deps) vs `portalocker` (+1 dep, cross-platform) vs sentinel `.lock` file with PID+timestamp. Default to `msvcrt.locking` since the tool is Windows-only by design; planner may change if a concrete reason surfaces.
- **`doctor` exact output format and exit codes** — implementation detail; planner decides.
- **Bootstrap-time validation** — exactly which Graph and ADO probe calls confirm the tokens work; researcher to enumerate the smallest sufficient set (e.g., `GET /me`, `GET /_apis/connectionData`).
- **Tmp-file naming for atomic writes** — planner picks (`.md.tmp.{pid}` from ARCHITECTURE.md is fine).

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Project-level (always read first)
- `.planning/PROJECT.md` — core value (anti-inflation), constraints (Python 3.x, Task Scheduler, Entra-only auth, OneDrive storage, 7-day cap), key decisions table.
- `.planning/REQUIREMENTS.md` — 25 Phase 1 requirements (AUTH-01..05, JOUR-01..06, STATE-01,02,03,06,07,08, NOTIF-01..03, CLI-01,02, OBS-01,02, DEPLOY-01) with explicit acceptance language.
- `.planning/ROADMAP.md` §"Phase 1: Foundation" — goal statement and the 5 success criteria that define "done" for this phase.
- `.planning/STATE.md` — current position; outstanding TODOs; research flags relevant to Phase 1 (notably `%OneDriveCommercial%` env-var presence on a fresh laptop).

### Stack & architecture (research outputs)
- `.planning/research/STACK.md` — version-pinned dependencies. Phase 1 needs: `msal` 1.36.0, `msal-extensions` 1.3.1, `httpx` 0.28.1, `tenacity` 9.1.4, `structlog` 25.5.0, `platformdirs` 4.9.6, `pydantic` v2 (per D-02), stdlib `argparse` (per D-01), stdlib `tomllib`, `python-dotenv` optional.
- `.planning/research/ARCHITECTURE.md` — module layout (`src/work_journal/{cli,config,pipeline,models,auth,sources,filter,summarize,journal,state,notify,util}/`), build order (steps 1–8 are this phase), test seams, `Source`/`SummarizerPort`/`NotifierPort`/`JournalWriter`/`StateStore` interface signatures, atomic-write code sketch, auth lifecycle table.
- `.planning/research/PITFALLS.md` — Phase 1 must explicitly mitigate pitfalls #1 (MSAL refresh / CA revocation), #5 (Task Scheduler context — though full mitigation lands in Phase 5), #6 (OneDrive Files-On-Demand + atomic write), #11 (timezone discipline), #13 (failure feedback ladder), #15 (Windows path / encoding).
- `.planning/research/SUMMARY.md` — research synthesis.
- `.planning/research/FEATURES.md` — feature inventory.

### External (Microsoft / vendor docs)
- Microsoft Graph throttling guidance — https://learn.microsoft.com/en-us/graph/throttling
- Microsoft Graph paging — https://learn.microsoft.com/en-us/graph/paging
- Azure DevOps Entra authentication — https://learn.microsoft.com/en-us/azure/devops/integrate/get-started/authentication/entra (resource ID `499b84ac-1321-427f-aa17-267ca6975798`)
- MSAL token cache + DPAPI — https://github.com/AzureAD/microsoft-authentication-extensions-for-python
- Windows long-path support — https://learn.microsoft.com/en-us/windows/win32/fileio/maximum-file-path-limitation

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- **None** — this is the first implementation phase. The repo currently contains only `.planning/` documents (PROJECT.md, REQUIREMENTS.md, ROADMAP.md, STATE.md, research/*) and `.gitignore`. No `src/`, no `tests/`, no `pyproject.toml` yet.

### Established Patterns
- **None in code.** Patterns are defined in `.planning/research/ARCHITECTURE.md`:
  - Pure-function utilities (`util/timewindow`, `filter/`) — no I/O, fully unit-testable
  - Port + adapter discipline at `pipeline ↔ {sources, summarizer, journal, state, notifier}` boundaries — concrete impls injected, never imported by orchestrator
  - Atomic temp+replace for any persisted file (state, journal, lock-file sentinel)
  - Distinct exception classes per remediable failure mode (`AuthExpired`, `SummarizerUnavailable`, `OneDriveOffline`)

### Integration Points
- **Filesystem** — `%LOCALAPPDATA%\work-journal\` for state, token cache, logs (resolved via `platformdirs.user_data_dir("work-journal")` and `user_log_dir`); `<OneDrive>\work-journal\YYYY\MM.md` for journal output (resolved via `%OneDriveCommercial%` env var, with explicit error if unset per JOUR-06).
- **Microsoft Graph** — `POST /me/chats/{notesToSelf}/messages` is the only Graph call this phase makes (used by `notify/teams.py`). Scopes acquired at bootstrap include the Notes-to-Self write scope (`Chat.ReadWrite`) plus the Phase-2 read scopes (`Chat.Read`, `Mail.Read`, `Calendars.Read`, `User.Read`) so the bootstrap consent screen is one-and-done.
- **Azure DevOps** — `GET /_apis/connectionData` for bootstrap-time validation; no other ADO calls this phase.
- **Windows** — DPAPI via `msal-extensions`, `os.replace` for atomic file ops, `RotatingFileHandler` for log rotation. No P/Invoke or pywin32 dependencies introduced in this phase (Event Log writes for the notify ladder may need `pywin32` — flag for researcher).

</code_context>

<specifics>
## Specific Ideas

- **Bootstrap consent strategy:** Acquire the full Phase 2 scope set during the Phase 1 bootstrap so the user sees one consent screen, not one per phase. Subsequent phases never need to re-prompt.
- **Doctor output:** Should clearly distinguish "operational logs (auto-pruned 14d)" from "journal content (kept forever in OneDrive)" so the user is never confused — see D-06 rationale; the user genuinely conflated these during discussion and the README + `doctor` output are the right places to make the distinction obvious.
- **Heartbeat exit code discipline:** When `last_successful_run` is stale, the heartbeat subcommand should write to Event Log AND exit non-zero so Task Scheduler "Last Run Result" surfaces it as a backup signal.

</specifics>

<deferred>
## Deferred Ideas

- **Notes-to-Self chatId discovery technique** — explicitly deferred to researcher (see Claude's Discretion above). Pitfall #6 in PITFALLS.md and Architecture's "Integration Points" both flag this; researcher to recommend canonical method.
- **`work-journal show [YYYY-MM]`** — Phase 5 (CLI-05). Out of Phase 1 scope; do not build.
- **`work-journal run` and `dry-run`** — Phases 4 and 3 respectively. Out of Phase 1 scope.
- **Task Scheduler XML / install script** — Phase 5 (DEPLOY-02, DEPLOY-03). The `work-journal heartbeat` subcommand exists in Phase 1 (so NOTIF-03 has a runnable target), but registering the actual scheduled task is Phase 5.
- **Sensitivity-label or codename redaction** — out of v1 entirely (in REQUIREMENTS.md "Out of Scope"); v2-REDACT-01 if revisited.
- **Cross-platform file locking** — current scope is Windows-only; `portalocker` deferred unless a concrete need arises.

</deferred>

---

*Phase: 1-Foundation*
*Context gathered: 2026-05-07*

---

## Pivot — 2026-05-08: MSAL → `az` CLI shell-out

**What changed.** Phase 1 originally implemented its own OAuth client tier (MSAL `PublicClientApplication`, DPAPI-encrypted token cache via `msal-extensions`, device-code → broker silent refresh). All 7 plans landed and tests passed, but `work-journal bootstrap` could not complete against the real Microsoft corp tenant. Three distinct Conditional Access policies blocked every direct-MSAL flow we attempted:

1. **AADSTS53003** — device-code flow blocked tenant-wide (W4 unmasked: corp policy treats device-code as a phishing-vector, not a legitimate auth flow).
2. **Restricted authentication flow** — switching to the Azure CLI well-known client ID (`04b07795-…`) and re-trying device-code returned "your sign-in does not meet the criteria to access this resource" — same CA category, different message string.
3. **AADSTS90094** — pivot to broker (WAM) auth requires a redirect URI on a custom app registration; corp policy disables user-consent for any custom app, requiring a MyAccess admin-approval request that takes days.

**Decision.** Stop being our own OAuth client. The user already has `az login` working — `az` is admin-consented tenant-wide for both Microsoft Graph and Azure DevOps as a Microsoft first-party blessed app, so we shell out to `az account get-access-token --resource <r>` whenever we need a token.

**Code impact.**
- **Removed:** `src/work_journal/auth/msal_client.py` (MSAL `PublicClientApplication` factory, DPAPI cache wiring, broker config, silent refresh, interactive bootstrap). Dependencies dropped: `msal[broker]`, `msal-extensions`, `pymsalruntime`. Config dropped: `tenant_id`, `client_id` (not needed when az owns the auth).
- **Added:** `src/work_journal/auth/az_token.py` — `get_token(resource: str) -> str` with subprocess.run, JSON parse, in-memory cache by resource until ~5 min before `expiresOn`. Raises `AuthExpired` on missing CLI, `az login` required, parse failure, or timeout.
- **Simplified:** `src/work_journal/cli/bootstrap.py` no longer runs an OAuth flow — it borrows tokens from az and runs the same Graph + ADO probes plus chatId resolution. `src/work_journal/cli/doctor.py` `_check_token_cache` likewise calls `auth.get_token` instead of MSAL silent refresh.
- **Survives unchanged:** atomic OneDrive writer, state.json, notify ladder (Teams rung still uses an httpx call against Graph with the borrowed token), structlog, util/timewindow, exceptions (semantic of `AuthExpired` updated; remediation now "run `az login`"). All ~70 non-auth tests pass without modification.

**Consequences and tradeoffs.**
- **No project-side OAuth state.** No DPAPI-encrypted token cache file. No app registration to maintain. AUTH-02's stated guarantee ("DPAPI-encrypted cache under `%LOCALAPPDATA%/work-journal/`") is moot — the cache lives under `%USERPROFILE%/.azure/` and is owned by the Azure CLI. AUTH-05's "no PATs anywhere" intent is preserved (still pure Entra/OAuth, just one layer down).
- **`az` CLI dependency.** Requires `az` on PATH on the daily-runner machine. The user already has it; for Task Scheduler we will persist the absolute path (same pattern the project already uses for `copilot.exe` per STACK.md).
- **Re-auth UX.** When az's refresh token expires (~90 days, or on a CA event) `az login` must be re-run interactively. Surfaced via the existing `AuthExpired` → notify-ladder path with the new remediation message.
- **Token request latency.** ~200-400 ms per `az` invocation; in-memory cache means we pay this once per resource per process, then serve cached. For a daily run hitting ~6 sources this is negligible.
- **AUTH-01 success criterion** ("user completes Entra device-code once") is **obsoleted by tenant policy** — the bootstrap step now validates that `az`-borrowed tokens reach Graph and ADO end-to-end, which is the same end-state at a different OSI layer. `01-VERIFICATION.md` should be re-read with this in mind; the originally-flagged `human_needed` integration tests now succeed against the real tenant.

**What this does NOT change.**
- Phase 2 fetcher design — sources still call Graph and ADO REST directly via `httpx` with bearer tokens. The only difference is where the token comes from.
- The notify ladder, journal writer, state, logging, doctor, heartbeat — all auth-agnostic, none touched.
- The deterministic-not-LLM principle. We considered using WorkIQ / connect-coach plugin MCP servers and rejected that as too volatile; this pivot keeps every M365 call deterministic.

**See also.** `.planning/quick/260508-hcg-auth-az-pivot/` for the change record. `01-VERIFICATION.md` for the original (now partially obsoleted) verification report.

