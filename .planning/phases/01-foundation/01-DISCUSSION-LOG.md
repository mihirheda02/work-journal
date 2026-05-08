# Phase 1: Foundation - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in CONTEXT.md — this log preserves the alternatives considered.

**Date:** 2026-05-07
**Phase:** 1-Foundation
**Areas discussed:** CLI framework, Data model style, Logging format & rotation, Heartbeat task implementation

---

## CLI Framework

| Option | Description | Selected |
|--------|-------------|----------|
| argparse | Stdlib, zero new deps. Matches PROJECT.md "minimal deps" stance. ~30 lines of subparser per subcommand. | ✓ |
| typer | Type-hint native, autogen colorized help. Adds typer + click + rich (~3 deps). Better DX. | |
| click | What typer is built on. More verbose. No reason to pick over typer for new code. | |

**User's choice:** argparse (recommended)
**Notes:** Aligned with the project's stated preference for a minimal dependency tree. Boilerplate cost at this scale (5–7 subcommands, no nested commands, no shell-completion need) is genuinely small.

---

## Data Model Style

| Option | Description | Selected |
|--------|-------------|----------|
| Mixed (pydantic for persisted, dataclass for transient) | pydantic v2 for RunState/SourceWatermark/Config; frozen @dataclass for ActivityItem/DaySummary/DayWindow. Validation where it matters; stdlib elsewhere. | ✓ |
| Pydantic v2 everywhere | Uniform style. +1 dep applied uniformly. Slightly heavier per-class. | |
| frozen @dataclass everywhere | Stdlib only. No validation. User writes migration code by hand. | |

**User's choice:** Mixed — pydantic for persisted, dataclass for transient (recommended)
**Notes:** The `state.json` validation concern (corrupted file → loud `ValidationError` with field paths, not deferred `AttributeError`) was the deciding factor. Implicit follow-on: `RunState.schema_version: int` from day one — captured as D-03 in CONTEXT.md without re-asking.

---

## Logging Format & Rotation

### (a) Output format

| Option | Description | Selected |
|--------|-------------|----------|
| Dual: JSON to file, key=value to stdout | Best of both. JSON greppable with jq; key=value scannable for interactive subcommands. Slightly more config code. | ✓ |
| key=value everywhere | Most human-friendly. Lose easy `jq`-ability. | |
| JSON everywhere | Most disciplined; ugliest live. | |

**User's choice:** Dual sinks (recommended)
**Notes:** No follow-up needed.

### (b) Rotation cadence

| Option | Description | Selected |
|--------|-------------|----------|
| Daily rotation, keep 14 (matches OBS-02) | TimedRotatingFileHandler when='midnight', backupCount=14. One file per day, dated suffix. Auto-prune older. | ✓ (after clarification) |
| Weekly rotation, keep 2 (~14 days) | Fewer files. Slightly less natural mapping to "show me May 3". | |
| Size-based 1MB × 14 | Generic. Doesn't align with daily-run rhythm. | |

**User's first reaction:** "I don't want to delete any files because after 6 months, I will be using these logs to write my Connect. You can start a new journal log every week."

**Clarification provided:** Drew the distinction between **operational logs** (`%LOCALAPPDATA%/work-journal/logs/work-journal.log` — local, script housekeeping, not journal content) and the **journal itself** (`<OneDrive>/work-journal/YYYY/MM.md` — append-only forever, never deleted, the file the user actually reads for Connect). Showed example folder layouts under each rotation option to make it concrete.

**User's revised choice:** "oh sorry I didn't realize that this is for operational logs. Then you can do the 14 days and delete anything after that and each day is its own logs" → Daily rotation, keep 14 days.

**Notes:** This confusion was significant enough that CONTEXT.md D-06 captures it as a discoverability requirement: the `doctor` subcommand and the README must surface the distinction (operational logs vs journal content) so the user — and any future reader — never trips on it again.

---

## Heartbeat Task Implementation

| Option | Description | Selected |
|--------|-------------|----------|
| `work-journal heartbeat` Python subcommand | Single binary; reuses state.py loader and notify ladder; no schema-drift risk. ~500ms cold-start cost (irrelevant weekly). | ✓ |
| Standalone heartbeat.ps1 | No Python startup; native Show-Toast / Write-EventLog. Drift risk if state.json schema changes — alarm itself silently breaks (worst failure mode for an alarm). | |

**User's choice:** Python subcommand (recommended)
**Notes:** Schema-drift-as-silent-alarm-failure was the deciding argument. Phase 5's PowerShell install script will register the scheduled task; the runtime stays single-language Python.

---

## Claude's Discretion

The user implicitly deferred (by not requesting them in the gray-area selection) on the following lower-stakes implementation choices, captured in CONTEXT.md `<decisions>` under "Claude's Discretion":

- **Notes-to-Self chatId resolution technique** — researcher to recommend bootstrap-cache vs per-run-resolve vs newer `chatType eq 'selfChat'` filter against current Graph API semantics
- **File-lock implementation** — default to stdlib `msvcrt.locking` (Windows-only design); planner may change if concrete need arises
- **`doctor` exact output format and exit codes** — planner decides
- **Bootstrap-time validation probe set** — researcher to enumerate the smallest sufficient set of Graph + ADO calls
- **Tmp-file naming convention for atomic writes** — `.md.tmp.{pid}` from ARCHITECTURE.md is fine; planner confirms

---

## Deferred Ideas

Captured in CONTEXT.md `<deferred>`. Summary:

- **Notes-to-Self chatId discovery** — researcher's call (linked from Claude's Discretion above)
- **`work-journal show`** — Phase 5 (CLI-05)
- **`work-journal run` and `dry-run`** — Phases 4 and 3 respectively
- **Task Scheduler XML / install script** — Phase 5 (DEPLOY-02, DEPLOY-03). Heartbeat *subcommand* exists in Phase 1; *registration* is Phase 5.
- **Sensitivity-label / codename redaction** — out of v1 entirely; potentially v2-REDACT-01
- **Cross-platform file locking** — Windows-only by design; revisit only if a concrete need surfaces

---

## Process Notes

- Phase had heavy upstream context (STACK.md / ARCHITECTURE.md / PITFALLS.md already locked most technical decisions). Discussion was deliberately scoped to the genuinely-undecided seams: CLI framework, model style, logging shape, heartbeat language. Areas like "Python vs PowerShell," "MSAL vs azure-identity," "raw httpx vs msgraph-sdk," "atomic write vs `open('a')`," and "src/ layout" were already locked and not re-asked.
- One mid-workflow tooling fix: the workflow's `gsd-sdk` CLI is not installed; a translating shim was created at `C:\Users\mihirheda\AppData\Roaming\npm\gsd-sdk` (and `.cmd`) that forwards to `~/.claude/get-shit-done/bin/gsd-tools.cjs`. Memory entry saved so future sessions don't re-discover this.
