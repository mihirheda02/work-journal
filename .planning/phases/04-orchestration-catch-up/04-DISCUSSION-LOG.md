# Phase 4: Orchestration + Catch-up - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in CONTEXT.md — this log preserves the alternatives considered.

**Date:** 2026-05-13
**Phase:** 4-orchestration-catch-up
**Areas discussed:** Harvest concurrency, Per-day failure semantics, Local TZ resolution, `work-journal run` shape

---

## Harvest concurrency

Conflict flagged upfront: ROADMAP Phase 4 text said `asyncio.gather(return_exceptions=True)` but Phase 2 D-21, the implemented `harvest.py`, and Pitfall #2 all chose sequential.

| Option | Description | Selected |
|--------|-------------|----------|
| Sequential (recommended) | Use existing `harvest_all()` as-is. Three v1 sources, slowest is ADO. Matches D-21 + Pitfall #2. Update ROADMAP Phase 4 text to drop the asyncio.gather mention. | ✓ |
| asyncio.gather fan-out | Rewrite harvest to async. Real wall-clock win only when M365 sources land in v2. Adds `httpx.AsyncClient`, asyncio entry, harder traces. Conflicts with D-21. | |
| ThreadPoolExecutor | Stay sync but parallelize via threads. No event loop, no async refactor. Lighter than asyncio; still a deviation from D-21. | |

**User's choice:** Sequential (recommended)
**Notes:** ROADMAP correction noted as a phase-wrap-up action item in CONTEXT.md D-01.

---

## Per-day failure semantics

User clarified mid-question: "for single source, day should still write and header should show" (matches Phase 2 isolation already built — confirmed). Real question: "for failure on day N, if we continue with future days, can we still go back and repopulate the failed day N?"

Reframed the trade-off after that clarification. Key insight surfaced: `journal/writer.append_day` is idempotent on the `## YYYY-MM-DD` header and JOUR-05 has no `--force` in v1. So:
- **Soft-fail (write empty marker)** = permanent — no v1 way to repopulate the day; data lost when the 7-day cap rolls past.
- **Abort (don't write)** = day N stays in the next run's window and gets retried within the 7-day cap.

| Option | Description | Selected |
|--------|-------------|----------|
| Abort on summarizer/writer/auth (recoverable) | Single-source failures isolated; SummarizerUnavailable / PromptOutputInvalid / writer OSError / AuthExpired abort the per-day loop, last_successful_run stays at last fully-written day, notify ladder fires once. Day N retried on next run within 7-day cap. | ✓ |
| Soft-fail summarizer (permanent blanks) | Same single-source isolation. SummarizerUnavailable writes the empty-day marker and advances state past day N. No v1 way to repopulate. | |
| Skip day silently, continue catch-up | Try Copilot once on day N; on fail don't write the day at all, continue to N+1. Failed day stays in next run's window for retry. Risk: if day N keeps failing past the 7-day cap, lost. | |

**User's choice:** Abort on summarizer/writer/auth (recoverable)
**Notes:** Recoverability via abort+retry is the explicit reason — chosen because writing a permanent `_(no substantive activity)_` on what was actually a busy day violates the journal's anti-inflation Core Value (anti-deflation matters too).

---

## Local TZ resolution

User clarified: "will auto-detect system tz be hard?" Walked through the Windows wrinkle (Windows uses its own tz names, not IANA; stdlib `datetime.now().astimezone()` returns a fixed-offset object with no DST transitions encoded — fails SC #4). Three real paths laid out: tzlocal package (~3 lines, one dep, mature), roll our own from the Windows registry (brittle CLDR mapping table that rots), and stdlib-only (fails DST acceptance test).

| Option | Description | Selected |
|--------|-------------|----------|
| Env var, required (recommended initially) | WORK_JOURNAL_LOCAL_TZ in .env, validated as IANA via ZoneInfo at Config.from_env. No new deps. Mirrors WORK_JOURNAL_ADO_ORG pattern. --tz flag stays as override. | |
| Auto-detect via tzlocal | Add tzlocal as runtime dep. `get_localzone()` at Config init returns ZoneInfo. No env var needed. One extra dep + transitive tzdata for one value, but zero setup friction. | ✓ |
| Env var + tzlocal fallback | Env var preferred; if unset, fall back to tzlocal; if THAT fails, hard-fail with remediation message. | |

**User's choice:** Auto-detect via tzlocal
**Notes:** Recommendation revised after the clarification — tzlocal is the canonical solution, the "hard" part is one well-maintained dep doing CLDR mapping for us. Doctor check verifies it parses (D-06).

---

## `work-journal run` shape

| Option | Description | Selected |
|--------|-------------|----------|
| Bare run, no flags (recommended) | Bare `work-journal run`. Window = (last_successful_run, now], capped at 7 days. First-ever run defaults to today-only. Smoke testing uses dry-run + manual state.json edits. | ✓ |
| Add --no-notify only | `run` + `--no-notify` (suppress ladder for testing) + first-run defaults to today. | |
| Add --no-notify, --max-days, --since | More power, more flags to test. | |
| Add --date for single-day | `run [--date YYYY-MM-DD]`. Mainly debugging shape that overlaps with `dry-run --date` until v2 `--force` lands. | |

**User's choice:** Bare run, no flags (recommended)
**Notes:** Smallest CLI surface that satisfies CLI-03. First-ever-run = today-only is the locked default (D-09).

---

## Claude's Discretion

Captured in CONTEXT.md `<decisions>` → "Claude's Discretion" subsection:

- Idempotent re-run path — skip-before-harvest vs. harvest-then-noop (planner picks; observable behavior identical)
- Module placement — `orchestrator.py` as new top-level module vs. nested under `cli/run.py`
- CLI exit code mapping — reuse the existing 0/1/2/3 set; only add new codes if dry-run calibration shows real need
- Notify-ladder payload shape — wrap abort exception in `RunAborted(WorkJournalError)` carrying `last_completed_day` + `next_day_to_retry`, or pass original
- Per-source watermark update timing — `max(item.occurred_at)` vs. `chunk_end_utc`
- `tzlocal` version pin — planner picks minimum compatible release
- `run_id` propagation through the day loop — planner shapes log fields
- Test seams — orchestrator must be testable without spawning the real Copilot CLI subprocess; planner picks injection shape

## Deferred Ideas

Captured in CONTEXT.md `<deferred>`:

- `--force` overwrite of an already-written day (JOUR-05 v2 escape hatch)
- `--no-notify` flag on `run` for testing (revisit if smoke tests page constantly)
- `--max-days N` flag to override the 7-day cap (revisit if real use shows a 14- or 3-day need)
- `--since ISO_TIMESTAMP` (manual state.json edit is the v1 escape hatch)
- `--date YYYY-MM-DD` for forcing a single-day `run` (overlaps with dry-run today; useful when v2 `--force` lands)
- Per-source watermark used to drive per-source fetch windows (D-10 chose global window)
- Async harvest (revisit when M365 v2 adds 3 Graph paginators)
- Soft-fail summarizer with empty-day marker (rejected D-03; right fix would be `--force` if needed)
- WorkIQ / M365 Copilot enrichment plane (different runtime context, conflicts with anti-inflation Core Value)
- Drift-audit job (V2-AUDIT-01) — not Phase 4

## Phase wrap-up action item

ROADMAP Phase 4 goal text mentions `asyncio.gather(return_exceptions=True)` — D-01 supersedes to sequential. Correct ROADMAP at phase wrap-up (during `/gsd-transition` or equivalent).
