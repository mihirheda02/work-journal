---
gsd_state_version: 1.0
milestone: v2.0
milestone_name: Phases
status: executing
stopped_at: Phase 9 context gathered
last_updated: "2026-05-19T22:25:28.880Z"
last_activity: 2026-05-19 -- Phase 9 execution started
progress:
  total_phases: 9
  completed_phases: 3
  total_plans: 20
  completed_plans: 14
  percent: 33
---

# Project State: Work Journal

**Last updated:** 2026-05-18 — v2.0 roadmap created (4 phases, 31/31 reqs mapped); Phase 6 ready for planning

## Project Reference

- **Project:** Work Journal — automated daily personal activity digest
- **Core Value:** Each daily entry must reflect real outcomes and substantive contributions — never activity-as-output theater. If a day was light, the entry is light (or empty).
- **Current focus:** Phase 9 — v1-v2-migration-teammate-onboarding-docs

## Current Position

Phase: 9 (v1-v2-migration-teammate-onboarding-docs) — EXECUTING
Plan: 1 of 6
Status: Executing Phase 9
Last activity: 2026-05-19 -- Phase 9 execution started

## Quick Tasks Completed

| Date       | Slug                                       | Outcome                                                                |
|------------|--------------------------------------------|------------------------------------------------------------------------|
| 2026-05-08 | [auth-az-pivot](quick/260508-hcg-auth-az-pivot/SUMMARY.md) | MSAL/DPAPI/broker tier replaced with `az account get-access-token` shell-out — bootstrap + doctor pass against real corp tenant |
| 2026-05-08 | [toast-notify-rung](quick/260508-kuj-toast-notify-rung/SUMMARY.md) | Added Windows toast as notify-ladder rung 2 (between dead Teams and OneDrive `FAILURE-*.md`); zero-dep PowerShell + `Windows.UI.Notifications` COM; smoke-confirmed on user's machine |
| 2026-05-09 | [copilot-schema-drift-fix](quick/260509-ene-copilot-schema-drift-fix/SUMMARY.md) | Copilot CLI 1.0.39 + agency wrapper uses `data.content` (not `data.text`) for user prompts and nests shell/file tool args under `tool.execution_start.data.arguments.*`. Live smoke now keeps 3 sessions on 5/7 (was 0); zero abandoned drops. 16/16 copilot tests, 165/165 full suite. |
| 2026-05-10 | [fetch-tz-flag](quick/260510-hay-fetch-tz-flag/SUMMARY.md) | Added `--tz <IANA>` to `fetch <source>` so `--date` builds the local-tz day-window instead of UTC. Bridge until Phase 4's `cfg.local_tz`. Precedence: `--tz` > `cfg.local_tz` > UTC. Invalid IANA exits non-zero. 168/168 tests. |
| 2026-05-10 | ado-strict-tenant-fixes (3 commits, no quick-task dir) | Live smoke against `dev.azure.com/msazure` surfaced three strict-tenant API quirks: `connectionData` requires `api-version=7.1-preview.1` (`6ddfe81`); `searchCriteria.queryTimeRangeType=closed` requires explicit `status` per mode — `created/updated→all`, `closed→completed` (`f4d7714`); `[System.ChangedDate]` is date-only precision so WIQL must use date strings + post-filter on comments (`45004de`). All three sources (ADO, Claude, Copilot) now verified live; 168/168 tests still pass. |
| 2026-05-18 | [fix-journal-chronological-insert-today-g](quick/260518-dwi-fix-journal-chronological-insert-today-g/SUMMARY.md) | Two post-Phase-5 catch-up bugs surfaced by Mihir's first weekend with the Daily task live. (1) Out-of-order 5/8 in `2026/05.md` — `_splice` now parses existing `## YYYY-MM-DD` headers and inserts chronologically (`586e9dc`). (2) Wake-from-sleep at 9:30am pre-wrote today's empty entry, blocking the 5:30pm scheduled fire via idempotent_skip — new `DAILY_WRITE_CUTOFF = time(17, 30)` truncates today out of the partition when run fires before the scheduled time; injection seam `cutoff_time` threaded through `_compute_window`/`run_catchup` (`180351a`). Tests: 275/275 (was 265, +10). |
| 2026-05-19 | [wizard-ux-polish-3-items-ado-defaults-ms](quick/260519-g8e-wizard-ux-polish-3-items-ado-defaults-ms/260519-g8e-SUMMARY.md) | Post-Phase-7 UAT polish surfaced by Mihir's real-laptop smoke: (1) ADO prompt defaults now `msazure`/`One` (template + wizard, `8ece74a`); (2) journal output dir prompt label appends `[resolves to: <expanded path>]` when default contains `${VAR}`, with `<unset>` fallback when env var is missing (`3354323`); (3) ADO probe prints `Probing Azure DevOps (org/project)...` + `✓ reachable` / `✗ <error>` to stderr around `_probe_ado` so the network round-trip isn't a silent hang (`1356ff0`). +6 tests; 364/364 pass (was 358); D-13 parity gate intact. |

## Performance Metrics

- v1.0 shipped: 5 phases, 57/57 reqs, 275/275 tests (2026-05-15; catch-up bugfix 2026-05-18)
- v2.0 planned: 4 phases, 31/31 reqs mapped

## Accumulated Context

### Key Decisions Logged (v2.0)

- Wheel + manual `pipx install` for distribution (Decided 2026-05-18 — no internal Python feed)
- Per-user `config.toml` at `%APPDATA%/work-journal/config.toml` via `platformdirs.user_config_dir` (Decided 2026-05-18)
- `work-journal install-schedule` first-class subcommand replaces PowerShell-driven task registration (Decided 2026-05-18)
- Bootstrap explicitly toggles each source on/off per-teammate (Decided 2026-05-18)
- In-place v1→v2 migration on first v2 run preserves state.json (Decided 2026-05-18)
- Outlook (sent + replies + calendar) removed from v2 scope (Decided 2026-05-18)
- Teams source deferred to v3 (Decided 2026-05-18)
- 4-phase v2 roadmap: 6 Wheel+Config Foundation → 7 Init Wizard → 8 Scheduler Subcommand → 9 Migration+Onboarding Docs

### Key Decisions Logged (v1.0, retained)

- Python 3.12 + minimal deps (`msal`, `msal-extensions`, `httpx`, `tenacity`, `structlog`, `platformdirs`) over heavy SDKs
- Raw `httpx` for both Graph and ADO REST (rejecting `msgraph-sdk` and stale `azure-devops` SDK)
- DPAPI-encrypted MSAL token cache via `msal-extensions` (later: replaced by `az` token shell-out, 2026-05-08)
- Atomic read-splice-temp-replace journal write — never `open(..., 'a')` on OneDrive
- Per-source watermarks in state (not just global `last_successful_run`) for partial-progress resilience
- 5-phase v1 roadmap: Foundation → Sources → Filter+Summarize → Orchestration → Deployment

### Outstanding TODOs

- Run `/gsd-plan-phase 6` to produce 06-PLAN.md for Wheel & Portable Config Foundation
- Phase 6 research flags: confirm `importlib.resources` packaging story for the Copilot prompt template + PowerShell wrapper templates currently checked-in under `scripts/` (need to move into `src/work_journal/_resources/`); confirm `pipx`-installed entry point shim materializes `work-journal.exe` on PATH for all Windows users; audit existing code for `os.getcwd()` / `Path("./...")` / `Path(__file__).parent.parent` lookups that need to migrate to absolute config-derived paths
- Phase 8 research flag: verify `schtasks.exe` XML/cmd-line API supports idempotent in-place task updates without requiring delete+recreate (vs Phase 5's PowerShell `Register-ScheduledTask -Force` pattern); decide whether `install-schedule` Python subcommand shells to `schtasks.exe` or to a small embedded PowerShell snippet
- Phase 9 research flag: enumerate the exact set of v1 env vars / `.env` keys / state.json fields that map onto the new `config.toml` schema; pin "schedule time inferred from existing scheduled task" to a `schtasks /query /xml` parse

### Blockers

- None

### Research Flags (informing planning)

- Phase 6: `importlib.resources` packaging of `prompts/daily_v1.txt` and `scripts/run-daily.ps1.template` / `scripts/run-heartbeat.ps1.template` — these currently live outside `src/work_journal/`
- Phase 6: audit `Path("./...")`, `os.getcwd()`, `Path(__file__).parent.parent` for "rooted at repo cwd" assumptions that break under `pipx` install
- Phase 7: timezone auto-detect on Windows (`tzlocal` already in deps from Phase 4 — confirm it works under `pipx`-installed context); ADO probe call shape already in `cli/bootstrap.py`
- Phase 8: `shutil.which("work-journal")` reliability when invoked from within the `work-journal` process itself (recursive resolution); behavior under `pipx` venv
- Phase 9: v1 install signature detection — what's the canonical "you have v1" sentinel? (state.json schema_version? presence of `.env`? presence of `\WorkJournal\Daily` task?)

## Session Continuity

- **Stopped at:** Phase 9 context gathered
- **Next action:** Run `/gsd-plan-phase 6` to produce CONTEXT.md + PLAN.md for Phase 6 (Wheel & Portable Config Foundation)
- **Resume file:** .planning/phases/09-v1-v2-migration-teammate-onboarding-docs/09-CONTEXT.md
- **Files of interest:**
  - `.planning/PROJECT.md` — core value, constraints, key decisions (v1 shipped + v2 kickoff)
  - `.planning/REQUIREMENTS.md` — 57 v1 reqs + 31 v2 reqs with traceability
  - `.planning/ROADMAP.md` — 9-phase structure with success criteria (5 v1 + 4 v2)
  - `.planning/milestones/v1.0/phases/05-deployment-polish/05-RESEARCH.md` — context for how v1 install/scheduler is structured (informs Phase 8 design)
  - `.planning/milestones/v1.0/phases/01-foundation/01-CONTEXT.md` — context for how v1 path/config resolution works today (informs Phase 6 CWD fix)

---
*State initialized: 2026-05-07*
*v2.0 milestone started: 2026-05-18*
