# Project Research Summary

**Project:** Work Journal — automated daily personal activity digest
**Domain:** Solo Windows automation pipeline (M365 Graph + ADO REST + local AI session JSONL → Copilot CLI summarization → OneDrive markdown)
**Researched:** 2026-05-07
**Confidence:** HIGH

## Executive Summary

This is a single-user, on-device automation pipeline that runs daily via Windows Task Scheduler, harvests structured activity from six sources (Teams, Outlook, Calendar, Azure DevOps, local Claude Code transcripts, local Copilot CLI session state), filters out noise deterministically, summarizes the residual signal via the GitHub Copilot CLI as a subprocess, and atomically appends a per-day section to a monthly markdown file in Microsoft work OneDrive. The architecture is conventional (multi-source ETL with fan-out fetch and sequential per-day downstream processing), but the project's defining property is *not* technical — it's the inclusion bar. The journal must reflect outcomes, never activity, or it dies of irrelevance.

The recommended approach is a tight Python 3.12 stack: `msal` + `msal-extensions` for Entra device-code auth with DPAPI-encrypted token cache, raw `httpx` for both Graph and ADO REST (rejecting the bloated `msgraph-sdk` and the stale beta `azure-devops` Python SDK), `tenacity` for retry, `structlog` for logs, and stdlib `subprocess` to invoke `copilot -p`. The atomic write strategy (read-splice-temp-replace, never `open("a")`) is foundational and must be in v1; OneDrive Files-On-Demand will silently corrupt naïve appends. The 5-phase roadmap puts trust primitives (auth, atomic write, failure notify) first, sources second, the inclusion filter + summarizer third, orchestration/catch-up fourth, and Task Scheduler deployment last.

The biggest risks are not infrastructure: they are LLM-induced inflation/hallucination in summaries, the activity-trap silent drift (weeks of "I worked on X" entries with no real outcomes), and a failure feedback loop where the Teams notifier shares its auth path with the thing most likely to break. Each has a concrete mitigation pattern documented in PITFALLS.md.

## Key Findings

### Recommended Stack

Python 3.12 + small, sharp dependencies. We deliberately avoid heavy SDKs because the call surface is small (~8 endpoints) and the SDK overhead exceeds the benefit. See STACK.md for the full version-pinned list and "what NOT to use" rationale.

**Core technologies:**
- **`msal` 1.36 + `msal-extensions` 1.3** — Entra device-code flow for first-run bootstrap, refresh-token caching via DPAPI on Windows. The pair is the documented pattern for headless Windows + interactive bootstrap.
- **`httpx` 0.28** — single async HTTP client for both Microsoft Graph and Azure DevOps REST. Bearer-token Entra auth on ADO uses scope `499b84ac-1321-427f-aa17-267ca6975798/.default`. Rejected `msgraph-sdk` (over-weighted Kiota tree for ~8 endpoints) and `azure-devops` Python SDK (last release Nov 2023, beta only, doesn't support Entra cleanly).
- **`tenacity` 9.1** — retry with exponential backoff for 429s and transient 5xx; honors `Retry-After`.
- **`structlog` 25.5** — structured logs that survive Task Scheduler context.
- **`platformdirs` 4.9** — correct discovery of `%LOCALAPPDATA%/work-journal/` for state and cache.
- **stdlib `subprocess`** — invoke `copilot -p` headlessly with `--no-ask-user`, explicit UTF-8 encoding, NO_COLOR env, DEVNULL stdin, timeout, ANSI strip on output.
- **`pip install -e .`** with a `pyproject.toml` console script — Task Scheduler invokes the venv-pinned `.venv\Scripts\work-journal.exe` directly, not `python script.py`.

### Expected Features

The defining feature is the **outcomes-first inclusion bar**, implemented as two independent layers: (1) a deterministic pre-filter that drops acknowledgments, auto-templates, declined meetings, drive-by approvals, and abandoned sessions before the LLM ever sees them; (2) prompt constraints on the LLM that ban vague-collaboration verbs ("collaborated extensively," "drove alignment") and require per-bullet citations to source artifacts (PR URL, email subject + date, work-item ID, meeting title). See FEATURES.md for the full landscape.

**Must have (table stakes):**
- Multi-source pull from Teams + Outlook + Calendar + ADO + local Claude Code + local Copilot CLI sessions — single-source journals are notoriously thin
- Outcomes-first filter (deterministic pre-filter + LLM prompt contract with citations and forbidden-phrase list)
- Append-only atomic write to monthly markdown files in OneDrive (read-splice-temp-replace; idempotent via `## YYYY-MM-DD` header check)
- Catch-up logic: per-day partition of `(last_run, now)` window, capped at 7 days
- Failure → Teams "Notes to Self" via Graph (with multi-tier fallback: OneDrive `FAILURE-*.md` → Windows Event Log → local logfile)
- Empty-day path: light or empty entries are *fine* and required; the journal must never inflate

**Should have (differentiators):**
- Per-bullet citation linkbacks (PR URL, email subject, meeting title) — Connect-review enabling, no auto-classification
- Local AI-coding session capture (the genuinely unique signal vs Range/Geekbot/Reflect)
- Dry-run mode (`work-journal dry-run --date YYYY-MM-DD`) — calibration before any writes

**Defer (v1.x / v2+):**
- Monthly auto-rollup (gated on having weeks of daily entries to validate against)
- Drift audit (silent activity-trap detection over time)
- Mobile-rendered UX (OneDrive app + Obsidian-on-OneDrive is the workaround)

### Architecture Approach

Multi-source ETL with a uniform `Source.fetch(start, end) -> AsyncIterator[ActivityItem]` protocol; `asyncio.gather(..., return_exceptions=True)` fan-out for parallel fetch with partial-failure tolerance; sequential per-day filter → summarize → append downstream. Per-source watermarks in `state.json` (not just a single `last_successful_run`) so a Graph flake doesn't force re-pulling 24h of ADO. See ARCHITECTURE.md for full layout and test seams.

**Major components:**
1. **Auth (`auth/`)** — MSAL device-code bootstrap, DPAPI-encrypted persistence, distinct `AuthExpired` exception with bootstrap-required UX
2. **Sources (`sources/{teams,outlook,calendar,ado,claude,copilot}/`)** — each implements the `Source` protocol; shared HTTP wrapper with pagination + 429 handling
3. **Filter (`filter/`)** — pure-function inclusion rules; the deterministic pre-filter layer
4. **Summarizer (`summarize/`)** — Copilot CLI subprocess wrapper, prompt renderer with citation requirement, post-validation that drops uncited bullets
5. **Journal writer (`journal/`)** — atomic read-splice-temp-replace; per-month file lock; idempotent date-header check
6. **State (`state/`)** — per-source watermarks, atomic JSON writes, resumable mid-window saves
7. **Notify (`notify/`)** — multi-tier failure ladder (Teams → OneDrive marker → Event Log → local log)
8. **Time window (`util/timewindow.py`)** — pure module that computes per-day windows from `(last_success, now)`; isolated for exhaustive unit testing
9. **CLI (`cli.py`)** — `bootstrap`, `doctor`, `run`, `dry-run --date`, `show YYYY-MM`, `fetch <source>` (debug)

### Critical Pitfalls

Top 5 from PITFALLS.md (full list there with severity + warning signs + prevention + phase mapping):

1. **LLM-induced inflation / hallucination** *(Critical)* — fabricated outcomes destroy the journal's only purpose. Mitigate with strict prompt contract (per-bullet citations required, forbidden-phrase list, 25-word cap per bullet), post-validation pass that drops uncited bullets, and skipping the LLM entirely on empty-input days.
2. **OneDrive Files-On-Demand + non-atomic write** *(Critical)* — `open("a")` on a placeholder races with sync, creates conflict copies, partially writes. Mitigate with read-full-file → splice → write `.tmp` → `os.replace`, pin folder as "Always Keep on This Device", per-month file lock, single-machine invariant.
3. **Failure feedback loop where the notifier itself fails** *(Critical)* — Graph auth breaks both data fetch *and* Teams notifier. Mitigate with multi-tier failure ladder (Teams → OneDrive `FAILURE-*.md` → Windows Event Log → local logfile), plus a separate weekly heartbeat scheduled task that alarms if `last_success.txt` is older than 7 days.
4. **MSAL refresh-token revocation on long PTO** *(High)* — refresh tokens have ~90-day default lifetime but Conditional Access policies may revoke earlier. Detect via specific AADSTS error codes, classify as `AuthExpired`, surface re-bootstrap instruction in failure notify.
5. **Activity-trap silent drift** *(High)* — weeks of "I worked on X" entries with no actual outcomes; the journal looks fine but is content-free. Mitigate with monthly drift audit (later milestone) that scans for vague-verb density and outcome-citation density.

## Implications for Roadmap

Based on research, the suggested phase structure is **5 phases** with strict dependency ordering. Trust primitives (auth, atomic write, failure notify) come first because everything else depends on them; sources are next because they're independent and parallelizable; filter + summarizer come third because they need real `ActivityItem`s flowing to calibrate; orchestration + catch-up fourth; deployment last.

### Phase 1: Foundation

**Rationale:** Auth, atomic-write journal, state store, time-window math, and the failure-notify ladder are the trust primitives the entire pipeline rests on. Get these right against fakes before any business logic. Establishing the multi-tier failure notifier *before* there's anything to notify about is counter-intuitive but correct: it's the only reason later silent failures will be caught.
**Delivers:** `bootstrap` and `doctor` CLI subcommands; `auth/` module with MSAL device-code + DPAPI cache; `journal/writer.py` atomic append; `state/` per-source watermarks; `util/timewindow.plan_windows`; `notify/` Teams + OneDrive + Event Log + local-log ladder; project skeleton with `pyproject.toml` and console-script entry point
**Addresses:** Atomic-write table stake, append-only invariant, failure-notify table stake
**Avoids:** Pitfalls #2 (OneDrive non-atomic write), #3 (notifier feedback loop), #4 (MSAL revocation surfacing), #11 (TZ discipline), #15 (Windows path/encoding)

### Phase 2: Sources

**Rationale:** All six sources are independent (no cross-source dependencies); they share a common `Source` protocol and HTTP wrapper. Build them in parallel structurally, but ship the M365 trio first (Teams, Outlook, Calendar) so the project is partially useful before ADO and local sessions land. Each source gets a hidden `fetch <source>` CLI subcommand for debugging.
**Delivers:** All 6 fetchers (`sources/teams`, `sources/outlook`, `sources/calendar`, `sources/ado`, `sources/claude`, `sources/copilot`) implementing the `Source` protocol; shared `http/` wrapper with pagination + 429 handling; canonical `ActivityItem` data model
**Uses:** `httpx`, `tenacity`, MSAL token from Phase 1, JSONL stdlib parser with BOM-tolerance and partial-line handling
**Implements:** Sources component from architecture
**Avoids:** Pitfalls #2 (Graph throttling), #3 (delta vs receivedDateTime — picks `receivedDateTime` window filter), #4 (ADO scope GUID + continuation tokens), #7 (JSONL traps: BOM, partial last line, file locks)

### Phase 3: Filter + Summarize

**Rationale:** The inclusion bar can only be calibrated against real `ActivityItem`s flowing from real sources, not in the abstract. Hence Phase 3 follows Phase 2. Layer 1 (deterministic pre-filter) and Layer 2 (LLM prompt contract + post-validation) are tuned independently — pre-filter must be solid before Copilot CLI is wired in, otherwise prompt iteration is fighting noise.
**Delivers:** `filter/` module with deterministic pre-filter rules; `summarize/` module with hardened Copilot CLI subprocess (UTF-8, NO_COLOR, DEVNULL stdin, timeout, ANSI strip), prompt renderer with citation requirement and forbidden-phrase list, post-validation pass; `dry-run --date YYYY-MM-DD` CLI command
**Uses:** `subprocess`, `copilot -p` (verified at start of phase against `copilot --help`), prompt-engineering patterns from PITFALLS.md
**Implements:** Filter + Summarizer components from architecture
**Avoids:** Pitfalls #1 (LLM inflation — the prompt contract + post-validation are the v1 mitigations), #8 (Copilot CLI subprocess capture), #14 (Connect-anti-pattern fluff), #12 (privacy redaction before LLM)

### Phase 4: Orchestration + Catch-up

**Rationale:** Compose the pipeline through ports built in Phases 1-3. Per-day catch-up loop with 7-day cap, idempotent re-runs (header existence check), per-source status header in each daily entry, resumable mid-window state saves so a Graph 429 mid-day doesn't lose ADO progress.
**Delivers:** `pipeline.py` orchestrator using `asyncio.gather(return_exceptions=True)` for fan-out fetch + sequential per-day downstream; multi-day window iteration with 7-day cap; idempotency checks; `run` CLI subcommand
**Implements:** Orchestrator component from architecture
**Avoids:** Pitfall #11 (TZ discipline — UTC internal, local for partition; one place owns the math), #5 (resumable mid-window saves)

### Phase 5: Deployment + Polish

**Rationale:** Once the daily run works manually via `work-journal run`, register it with Task Scheduler with the right combination of settings (`StartWhenAvailable` for missed-trigger backfill, `WakeToRun` for sleep recovery, explicit `Start In` for working directory, run as user not system for `%LOCALAPPDATA%` access). Add a separate weekly heartbeat task. Document install + uninstall.
**Delivers:** PowerShell install script that registers two scheduled tasks (daily 5:30pm + weekly heartbeat); README with bootstrap walkthrough; log rotation; doctor improvements; idempotency tests against real OneDrive
**Avoids:** Pitfall #5 (Task Scheduler context, sleep, missed triggers), #13 (heartbeat staleness check breaks the silent-failure loop)

### Phase Ordering Rationale

- **Trust before features:** Phase 1 builds nothing user-visible but everything user-trustworthy. Skipping it produces a tool that "works" until it silently doesn't.
- **Sources before filtering:** Filter rules are calibration against real data, not specifications written in a vacuum. Phase 2 produces the data Phase 3 calibrates against.
- **Manual run before scheduled run:** Phase 4 ships a working `work-journal run` you invoke yourself; Phase 5 automates it. Verifying correctness before automating multiplies confidence.
- **Pitfalls map cleanly to phase boundaries:** atomic-write/notify pitfalls are Phase 1; API pitfalls are Phase 2; LLM pitfalls are Phase 3; idempotency pitfalls are Phase 4; scheduler pitfalls are Phase 5. Don't ship a phase that hasn't addressed its pitfalls.

### Research Flags

Phases that may need deeper research during planning:
- **Phase 3 (Filter + Summarize):** Prompt engineering for anti-inflation is the project's core integrity gate. Consider a small spike on Copilot CLI output stability (`copilot -p`, status banners, headless prompt patterns) before committing to the full subprocess wrapper. Verify exact flag set against `copilot --help` on the laptop.
- **Phase 2 (Sources):** Verify Graph endpoint shapes for "Teams sent + @mentions" (v1.0 vs beta) and "Outlook substantive emails" against the live API on first day of Phase 2 — research can't fully resolve which Graph filter is cleanest until tried.

Phases with standard patterns (planning research can be brief):
- **Phase 1 (Foundation):** MSAL + DPAPI + atomic write are well-documented patterns; minimal research needed beyond what's in STACK.md and PITFALLS.md.
- **Phase 5 (Deployment):** Task Scheduler `Register-ScheduledTask` parameters are well-documented Microsoft conventions.

## Confidence Assessment

| Area | Confidence | Notes |
|------|------------|-------|
| Stack | HIGH | All versions verified against PyPI on 2026-05-07; MSAL+DPAPI pattern verified against `microsoft-authentication-extensions-for-python` repo; `azure-devops` SDK staleness confirmed |
| Features | MEDIUM-HIGH | Table stakes and anti-features grounded in PROJECT.md scope + brag-doc tradition + async-standup norms; competitor mechanics partly inferred |
| Architecture | HIGH | Multi-source ETL fan-out + per-source watermarks is canonical; atomic `os.replace` is documented Windows pattern |
| Pitfalls | HIGH (auth/API/Windows) / MEDIUM-HIGH (LLM/UX) | Auth, Graph, ADO, OneDrive, Task Scheduler pitfalls grounded in official MS docs; LLM inflation prevention strategies are best-practice patterns without single authoritative source |

**Overall confidence:** HIGH

### Gaps to Address

- **Copilot CLI exact headless flag set and output format stability** — verify `copilot --help` and run a few `copilot -p` calls on the laptop before locking the subprocess wrapper in Phase 3. If Copilot CLI quota is tight under daily unattended use, the digest size becomes a hard budget.
- **Claude Code and Copilot CLI session-state JSONL current schemas** — the exact field names and structures may have drifted. Spike a real-data parse early in Phase 2 with a defensive parser that tolerates schema drift.
- **OneDrive Business path resolution** — `%OneDriveCommercial%` env var presence on a fresh laptop, behavior when offline at first run, sync-conflict semantics. Validate empirically in Phase 1 by deliberately writing to a sync-paused folder.
- **MSAL refresh-token longevity under Microsoft corporate Conditional Access** — only knowable empirically; surface clear `AuthExpired` UX so re-bootstrap is friction-free when it happens.
- **Microsoft Graph permissions scope for "Notes to Self" chat posting** — may require admin consent on a corporate tenant. Verify on first bootstrap.

## Sources

### Primary (HIGH confidence)
- PyPI (msal, msal-extensions, httpx, tenacity, structlog, platformdirs versions verified 2026-05-07)
- Microsoft Graph official docs — throttling, paging, `/me/messages`, `/me/chats`
- Azure DevOps Entra auth docs — https://learn.microsoft.com/en-us/azure/devops/integrate/get-started/authentication/entra
- `microsoft-authentication-extensions-for-python` repo — DPAPI cache pattern
- GitHub Copilot CLI automation docs — https://docs.github.com/en/copilot/how-tos/copilot-cli/automate-copilot-cli/automate-with-actions

### Secondary (MEDIUM confidence)
- Range, Reflect, Geekbot product mechanics — competitor analysis for FEATURES.md
- Julia Evans, "Get your work recognized: write a brag document" — spirit of the journal
- Common Windows + OneDrive Files-On-Demand failure modes — community consensus

### Tertiary (LOW confidence)
- Specific Microsoft tenant Conditional Access policy effects on MSAL refresh tokens — org-specific, only knowable empirically
- Optimal redaction-list seed values — Mihir-specific, must be user-provided at bootstrap

---
*Research completed: 2026-05-07*
*Ready for roadmap: yes*
