# Phase 4: Orchestration + Catch-up - Context

**Gathered:** 2026-05-13
**Status:** Ready for planning

<domain>
## Phase Boundary

Compose the daily pipeline through Phase 1-3 ports. The new `work-journal run` entrypoint:

1. Loads `RunState` from `state/store.py`.
2. Computes the catch-up window: `(state.last_successful_run_utc, now_utc]`, clamped to ≤ 7 days via `util/timewindow.clamp_to_max_days` (older gaps silently skipped per STATE-05). First-ever run (`last_successful_run_utc is None`) defaults to **today-only** in local-tz — never blasts 7 days of marginal data on first invocation.
3. Partitions the window by **local-tz** calendar day via `util/timewindow.partition_by_local_day(..., cfg.local_tz)` — DST-aware; a 6:30am email lands in its local-tz day (SC #4).
4. Iterates days in chronological order. Per day:
   - `harvest_all(day_window, sources)` — **sequential** (Phase 2 D-21, Pitfall #2; resolves the ROADMAP `asyncio.gather` aspirational text — see D-01 below).
   - `filter_harvest(...)` → if `is_empty_day`, skip Copilot CLI (FILT-05) and write the empty-day marker.
   - Otherwise: `build_prompt → run_copilot → validate_output → render_body`.
   - `journal/writer.append_day(month_md, day, body_md)` — atomic, idempotent (already-written day = no-op `False`).
   - **After each day's successful write**, atomically save `RunState` with `last_successful_run_utc = end_of_that_day_utc`. Mid-window crash is bounded to losing one day at most (SC #2).
5. `work-journal run` is the bare daily entrypoint Task Scheduler invokes — no flags (D-04).

**Out of this phase:** Task Scheduler PowerShell registration + `work-journal show` (Phase 5). M365 sources (deferred to v2). Per-bullet content rules and prompt versioning (Phase 3, locked). The `JOUR-05` `--force` overwrite escape hatch (deferred to v2 — see "Per-day failure semantics" rationale below).

**Requirements in scope (3):** STATE-04 (per-day window partitioning), STATE-05 (7-day cap), CLI-03 (`work-journal run`).

</domain>

<decisions>
## Implementation Decisions

### Harvest Concurrency
- **D-01:** **Sequential harvest, reusing existing `harvest_all`.** Phase 4 calls `sources.harvest.harvest_all(day_window, sources)` unchanged. The ROADMAP Phase 4 text *"fans out source fetches via `asyncio.gather(return_exceptions=True)`"* was aspirational — Phase 2 D-21, the implemented `harvest.py`, and Pitfall #2 all chose sequential. For 3 v1 sources (slowest = ADO REST in seconds; sessions are local file IO in milliseconds), wall-clock benefit of async is negligible while the cost is real (event loop, async-safe HTTP, harder traces, deviation from the project's sync-everywhere principle). **Action item for phase wrap-up:** correct ROADMAP Phase 4 goal text to match.
  - When v2 adds 3 Graph paginators (Teams/Outlook/Calendar), revisit. Today: not worth it.

### Per-Day Failure Semantics
- **D-02:** **Single-source failures stay isolated.** A `fetch_status="failed"` from any one source (Phase 2 already produces this for 5xx, file-locked, malformed payloads) does NOT abort the per-day pipeline. The day still writes; the per-source status header surfaces the failure (e.g., `_ADO: failed (HTTP 503) | Sessions: 5 → 2 substantive_`). Already supported by `summarize/render.render_body` and Phase 2's `FetchResult` shape.
- **D-03:** **Phase-4-level failures abort the per-day catch-up loop.** Failure classes that abort:
  - `SummarizerUnavailable` (Copilot CLI subprocess failed to launch / timed out / produced unparseable output)
  - `PromptOutputInvalid` (post-validator rejected the response — no fenced JSON, schema mismatch, or all bullets dropped on citation check)
  - Writer `OSError` (OneDrive disk full, lock contention, errno-22 retries exhausted)
  - `AuthExpired` (already raises and propagates — `cli/__init__.py` top-level handler routes it; Phase 4 mirrors that)
  - **Behavior on abort:** stop the day loop. `last_successful_run_utc` stays at the END of the last fully-written day (or unchanged if day 1 itself failed). Notify ladder fires **once per run** (not per day), with the run_id and the offending exception. Process exits non-zero.
  - **Recovery model:** the next `work-journal run` (manual or next-day Task Scheduler trigger) sees an unchanged `last_successful_run_utc`, recomputes the window `(unchanged_state, now]`, clamps to 7 days, and **retries the failed day** along with any newer days. As long as the next successful run happens within 7 days of the abort, the failed day gets fully populated. This is the explicit reason for choosing abort over soft-fail-summarizer: writing an `_(no substantive activity)_` marker on a day that was actually busy would be permanent (JOUR-05 idempotency + no v1 `--force`), and a Copilot CLI hiccup is overwhelmingly transient.
- **D-04:** **Notify ladder trigger granularity = once per run, on first abort.** Not once per day. The 5-rung ladder in `notify/ladder.notify_failure` already takes a single `error` + `run_id` + `state`; Phase 4 calls it exactly once when the abort occurs and exits.

### Local TZ Resolution
- **D-05:** **Auto-detect via `tzlocal`.** Add `tzlocal` as a runtime dependency. `Config.from_env` calls `tzlocal.get_localzone()` and stores the resulting `ZoneInfo` on `Config.local_tz`. No `WORK_JOURNAL_LOCAL_TZ` env var. Rationale: rolling our own Windows-registry → IANA mapping is brittle (hand-maintained CLDR table that rots when MS adds zones); `datetime.now().astimezone().tzinfo` returns a fixed-offset object with no DST transitions encoded and would fail SC #4. `tzlocal` is the canonical solution and adds one well-maintained dep for one config value — net win for setup ergonomics.
- **D-06:** **Doctor check verifies it parses.** `cli/doctor.py` adds a check that `Config.local_tz` resolved to a usable `ZoneInfo`; surfaces as a HEALTH line. If `get_localzone()` raises (no Windows tz info available — unlikely on a real laptop), surface a clear remediation message.
- **D-07:** **`--tz` flag on `dry-run` and `fetch` stays as override.** No behavior change; the Phase 3 bridge becomes the explicit override path. When `--tz` is omitted, both commands now use `cfg.local_tz` (instead of falling back to UTC as `dry_run.py` does today). Plan should update `dry_run.py` and `fetch.py` to read `cfg.local_tz` when `--tz` is absent.

### `work-journal run` CLI Shape
- **D-08:** **Bare `run`, no flags.** This is what Task Scheduler invokes. No `--no-notify`, no `--max-days`, no `--since`, no `--date`. Smoke testing during Phase 4 dev uses `work-journal dry-run --date YYYY-MM-DD` (already built) and direct manual edits to `state.json` if catch-up windows need to be exercised. Smaller surface = less to test, fewer flags to keep coherent with the daily-run invariants.
- **D-09:** **First-ever run defaults to today-only.** When `RunState.last_successful_run_utc is None`, the catch-up window is the **single local-tz calendar day containing `now`**, not 7 days back. Rationale: blasting 7 days of marginal data into the journal on first invocation is high-cost (Copilot subprocess × 7, OneDrive writes × 7) and produces a journal that's mostly empty days for the period before the user knew the tool existed. Today-only is the safe default; if the user wants a backfill, they can manually edit `state.json` or run `dry-run --date` for specific dates (no journal write — calibration only). **No `--initial-window` flag** to expose this; it's a one-time codepath.

### Watermark Semantics
- **D-10:** **Global window only — per-source watermarks not used by Phase 4 to drive per-source fetching.** `RunState.watermarks` (per-source `last_item_timestamp_utc`) exists in the model from Phase 1 (STATE-03 framing) but Phase 4 does NOT use it to compute per-source fetch windows. All sources receive the same `(start, end)` day window from the orchestrator. Per-source watermarks are updated as a debugging breadcrumb (most recent successful per-source `occurred_at`) but are NOT a fetch input. Rationale: re-fetching the last 7 days from each source on every run is cheap (sources already do server-side filtering — ADO `searchCriteria`, JSONL mtime), and a single global window keeps the day-partitioning math the only timewindow code path. Per-source watermark drives "did this source last succeed?" status display only.
- **D-11:** **`last_successful_run_utc` advances per fully-written day.** After `journal/writer.append_day` returns (either `True` for newly-written or `False` for idempotent no-op), the orchestrator atomically saves `RunState` with `last_successful_run_utc = end_of_that_day_utc` (the chunk_end_utc from `partition_by_local_day`). This makes the "mid-window failure on day 3 leaves days 1-2 written and state at end-of-day-2" guarantee (SC #2) trivially true.

### Claude's Discretion
The following are not gray areas for the user — planner / researcher decides during implementation:
- **Idempotent re-run path** — whether to (a) read the journal first and skip-before-harvest if the `## YYYY-MM-DD` header exists, or (b) always harvest+filter+summarize and let `writer.append_day` return `False`. (a) avoids a Copilot subprocess cost on spurious re-runs (~30s saved); (b) is correctness-pure. Probably (a) is the right default since manual user edits to today's entry should be preserved. Planner picks; observable behavior is identical.
- **Module placement** — `orchestrator.py` as a new top-level module (`src/work_journal/orchestrator.py`) vs. nested under `cli/run.py`. Lean toward orchestrator as a separate module so `cli/run.py` is just the argparse + composition root and `orchestrator.run_one_day` / `orchestrator.run_catchup` are pure-ish testable functions. Planner picks.
- **CLI exit code mapping** — existing taken: `0` ok, `1` config/runtime error, `2` `AuthExpired`, `3` heartbeat stale (`HEARTBEAT_STALE_EXIT_CODE`). Phase 4 likely needs: `0` for full success and idempotent no-op, `1` for any abort path. Reuse existing `2` for `AuthExpired` (already routed). No new codes unless dry-run calibration surfaces a real need.
- **Notify-ladder payload shape** — current `notify_failure(error, run_id, state)` signature is enough. Planner decides whether to wrap the abort exception in a `RunAborted(WorkJournalError)` exception that carries `last_completed_day` + `next_day_to_retry` for richer notify text, or just pass the original.
- **Per-source watermark update timing** — D-10 says watermarks update as a debug breadcrumb. Planner decides whether to set `last_item_timestamp_utc = max(item.occurred_at for item in result.items)` or `= chunk_end_utc`. Both are defensible.
- **`tzlocal` version pin** — planner picks the minimum compatible release; no version constraints from this discussion.
- **`run_id` propagation through the day loop** — one `run_id` per `work-journal run` invocation, threaded into all log events (mirroring Phase 1 pattern). Planner shapes the log fields (e.g., `event="orchestrator.day.start" day="2026-05-10" run_id=...`).
- **Test seams** — orchestrator must be testable without spawning the real Copilot CLI subprocess. Planner picks the injection shape (constructor args vs. callables vs. monkeypatch fixtures).

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Project-level (read first)
- `.planning/PROJECT.md` — Core Value (anti-inflation, "real outcomes or empty"), constraints (Windows Task Scheduler, OneDrive storage, Python 3.x), explicit out-of-scope (no MCP runtime deps, no `--force` overwrite in v1, no real-time updates).
- `.planning/REQUIREMENTS.md` — 3 Phase 4 requirements: STATE-04 (per-day windowing), STATE-05 (7-day cap), CLI-03 (`work-journal run`). Read STATE-01..03 + STATE-06..08 too — they constrain Phase 4's state interactions even though they're already complete.
- `.planning/ROADMAP.md` §"Phase 4: Orchestration + Catch-up" — goal statement and 4 success criteria. **NOTE:** the goal text mentions `asyncio.gather(return_exceptions=True)` — D-01 in this file SUPERSEDES that to sequential. Update ROADMAP at phase wrap-up.
- `.planning/STATE.md` — current project state.

### Phase 1 carry-forward (state, journal writer, notify ladder, CLI scaffold)
- `src/work_journal/state/models.py` — `RunState` (pydantic v2), `SourceWatermark`, `SCHEMA_VERSION=1`. Phase 4 reads/writes `last_successful_run_utc` and (per D-10) updates per-source `watermarks` as a breadcrumb.
- `src/work_journal/state/store.py` — `load()`, `save(state)`. Atomic temp+os.replace. `default_state_path()` resolves to `%LOCALAPPDATA%/work-journal/state.json`. NEVER OneDrive.
- `src/work_journal/util/timewindow.py` — `clamp_to_max_days(start, end, max_days=7)`, `partition_by_local_day(start, end, local_tz: ZoneInfo)`, `ensure_aware_utc(dt)`. Phase 4's window math is entirely composed from these functions — no new timewindow code in this phase.
- `src/work_journal/journal/writer.py` — `append_day(month_md, day, body_md) -> bool`. Atomic, idempotent, line-anchored on `## YYYY-MM-DD`. Returns `False` when the day already exists. Phase 4 must respect this return value (D-11).
- `src/work_journal/journal/onedrive.py` — OneDrive root resolution via `%OneDriveCommercial%`. Phase 4 builds `<one_drive>/work-journal/YYYY/MM.md` from this.
- `src/work_journal/notify/ladder.py` — `notify_failure(error, run_id, state, ...)`. 5 rungs. Phase 4 calls this exactly once per run on the first abort (D-04).
- `src/work_journal/exceptions.py` — `WorkJournalError`, `AuthExpired`, `SummarizerUnavailable`, `PromptOutputInvalid`. The abort-classification list in D-03 maps to these.
- `src/work_journal/cli/__init__.py` — top-level CLI dispatch + `AuthExpired` routing. Phase 4 adds the `run` subcommand here.
- `src/work_journal/obs/logging.py` — `get_logger(__name__)`. Structured event prefixes: planner adds `orchestrator.day.start`, `orchestrator.day.end`, `orchestrator.abort`, `orchestrator.idempotent_skip`.

### Phase 2 carry-forward (sources contract)
- `src/work_journal/sources/harvest.py` — `harvest_all(window, sources) -> dict[name, FetchResult]`. **Sequential, never raises out** (D-01 keeps it that way). Phase 4 is the only caller in production.
- `src/work_journal/sources/registry.py` — `V1_SOURCE_NAMES`, `build_source(name, cfg)`. Phase 4 builds the same source dict `cli/dry_run.py` builds today.
- `src/work_journal/sources/base.py` — `Source` protocol, `FetchResult`, `FetchStats`, `ActivityKind` literal. Phase 4 only consumes these.

### Phase 3 carry-forward (filter + summarize + render)
- `src/work_journal/cli/dry_run.py` — **the reference orchestration template.** The `cmd_dry_run` body is essentially `run_one_day` minus the writer call. Planner mirrors its sequence: build sources → harvest → filter → empty-day branch / build_prompt → run_copilot → validate_output → render_body. Reuse, do not duplicate.
- `src/work_journal/filter/inclusion.py` — `filter_harvest(harvest_results) -> FilterReport` with `is_empty_day` flag (FILT-05).
- `src/work_journal/summarize/copilot.py` — `run_copilot(prompt_text)`. Raises `SummarizerUnavailable`. Phase 4 catches this as part of D-03.
- `src/work_journal/summarize/post_validate.py` — `validate_output(stdout, citation_set)`. Raises `PromptOutputInvalid`. Phase 4 catches this as part of D-03.
- `src/work_journal/summarize/render.py` — `render_body(filter_report, validation_result | None)`. Returns the markdown body string. Phase 4 hands this to `journal/writer.append_day`.

### Config + dependency
- `src/work_journal/config.py` — `Config(ado_org)`. Phase 4 adds `local_tz: ZoneInfo` resolved via `tzlocal.get_localzone()` at `from_env()`. **New runtime dep:** `tzlocal` (D-05). `pyproject.toml` updated.

### Research outputs
- `.planning/research/PITFALLS.md` — Phase 4 carries forward Pitfall #2 (sync over async) via D-01. Pitfall #11 (DST/tz hand-rolling) is mitigated by tzlocal + `partition_by_local_day` reuse. Pitfall #5 (state corruption on crash) is mitigated by the atomic per-day save in D-11.
- `.planning/research/STACK.md` — add `tzlocal` to the runtime deps list at phase wrap-up.

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- **`util/timewindow.py`** — every line of catch-up math Phase 4 needs is already there. `clamp_to_max_days` for STATE-05; `partition_by_local_day` for STATE-04; `ensure_aware_utc` for the input-validation guard. Zero new timewindow code.
- **`state/{models,store}.py`** — `RunState` model + atomic `load`/`save`. Phase 4's per-day-save loop is `state.last_successful_run_utc = chunk_end_utc; save(state)`. No new state code beyond the orchestrator's call sites.
- **`sources/harvest.py`** — sequential, failure-isolated, never-raises. Reused as-is per D-01.
- **`sources/registry.py`** — `V1_SOURCE_NAMES` + `build_source(name, cfg)` already factor source construction. Phase 4 builds the same dict `dry_run.py` does.
- **`cli/dry_run.py`** — the orchestration sequence template. Phase 4's `run_one_day` is the same sequence with `journal/writer.append_day` at the end instead of `print`.
- **`journal/writer.append_day`** — atomic + idempotent. Phase 4 trusts the `False` return value as the idempotency signal.
- **`notify/ladder.notify_failure`** — 5-rung cascade already wired. Single call site per run on abort.
- **`obs/logging.py`** — `get_logger(__name__)`. Phase 4 adds `event="orchestrator.*"` namespace lines.

### Established Patterns
- **Port + adapter at orchestration boundary** — Phase 4 IS the orchestrator. All other modules (`sources/`, `filter/`, `summarize/`, `journal/`, `state/`, `notify/`, `util/`) expose pure-ish functions or simple classes. The orchestrator wires them; nothing else does.
- **Sync everywhere; sequential within harvest** — D-01 + Pitfall #2. Phase 4 has zero `asyncio` / `await` / `concurrent.futures` code.
- **Atomic temp+replace for any persisted artifact** — `state/store.save` and `journal/writer.append_day` already do this. Phase 4 only invokes them.
- **Run_id propagation** — Phase 1 set the idiom in `cli/__init__.py` + `notify/ladder` + `obs/logging`. One `run_id` per `work-journal run` invocation, threaded through all events and the notify call.
- **Structured logging with `event=` namespaces** — Phase 4 adds `orchestrator.run.start`, `orchestrator.day.start`, `orchestrator.day.end`, `orchestrator.day.empty`, `orchestrator.day.idempotent_skip`, `orchestrator.abort`, `orchestrator.run.end`.
- **Failure isolation at the source level; abort at the pipeline level** — D-02 + D-03 codify this. Sources can fail without aborting the day; Phase-4-level operations (summarize, write, auth) abort the run.
- **Dependency injection via callables for testability** — `notify/ladder.notify_failure` already accepts `teams_fn`, `toast_fn`, etc. Phase 4 follows the same shape so the orchestrator can be tested without spawning real subprocesses or hitting OneDrive.

### Integration Points
- **Input:** `RunState` from `state/store.load()`, `Config` from `config.Config.from_env()`, `now_utc = datetime.now(timezone.utc)`, source dict from `registry.build_source(name, cfg) for name in V1_SOURCE_NAMES`.
- **Output:** mutated `RunState` saved per-day; markdown appended to `<OneDrive>/work-journal/YYYY/MM.md` per-day; structured log lines per event; `notify_failure` call on abort; process exit code.
- **CLI surface:** new `run` subcommand registered in `cli/__init__.py` argparse dispatcher. Mirrors the wiring style of the existing `dry-run`, `fetch`, `bootstrap`, `doctor`, `heartbeat` subcommands.
- **`cfg.local_tz`** — read by `dry_run.py` (when `--tz` absent) and `fetch.py` (when `--tz` absent), in addition to the new orchestrator. Plan must update those two call sites.
- **Doctor check** — `cli/doctor.py` gains a `local_tz` line that surfaces the resolved IANA name.

</code_context>

<specifics>
## Specific Ideas

- **Recoverability is the per-day-failure invariant.** D-03's abort-don't-soft-fail choice exists specifically because writing a permanent `_(no substantive activity)_` marker on a day that was actually busy violates the journal's Core Value (anti-inflation cuts both ways — anti-deflation matters too). The writer is idempotent + JOUR-05 has no `--force` in v1, so any day that gets written is effectively immutable. Therefore: only write a day when you're confident the content is real. A failed run leaves no journal trace and gets retried tomorrow.
- **First-ever run is today-only, not 7 days back.** D-09 is a deliberate departure from "catch-up always = up to 7 days." On a fresh install, the user has no expectation of historical entries. Filling in 7 days of low-quality marginal entries before the user even reads the first one would damage trust before it's earned.
- **`run_id` is one per CLI invocation, not one per day.** Mirrors Phase 1 and means the notify ladder, all log events, and any abort breadcrumb share one trace ID. Easier post-hoc debugging across the catch-up loop.
- **The orchestrator owns one new module file.** Resist the urge to invent new sub-packages — `src/work_journal/orchestrator.py` (~150 lines including the day loop, the abort-classification block, and the notify-on-abort hook) plus a thin `src/work_journal/cli/run.py` (argparse + composition root) is the whole shape. Everything else is reuse.
- **`asyncio` mention in ROADMAP gets corrected at phase wrap-up.** Don't leave the contradiction sitting in the doc tree once Phase 4 ships sequential.

</specifics>

<deferred>
## Deferred Ideas

- **`--force` overwrite of an already-written day** (JOUR-05 v2 escape hatch). Surfaced again here because the recoverability story for permanently-blanked days depends on it. Stays v2.
- **`--no-notify` flag on `run` for testing.** D-08 chose bare-flag-only. If smoke testing surfaces a real need (e.g., paging yourself on every dry test), revisit. Easy to add later without API break.
- **`--max-days N` flag to override the 7-day cap.** Not requested. The 7-day cap is in `util/timewindow.DEFAULT_MAX_CATCHUP_DAYS`; if real use shows a 14-day or 3-day need, change the default or add the flag then.
- **`--since ISO_TIMESTAMP` to manually set the catch-up start.** Same — manual `state.json` edit is the v1 escape hatch.
- **`--date YYYY-MM-DD` for forcing a single-day `run`.** Overlaps with `dry-run --date` (which is calibration-only, no journal write). If the v2 `--force` lands, this becomes useful. Until then, no.
- **Per-source watermark used to drive per-source fetch windows.** D-10 chose global window. If a source ever gets so expensive that re-fetching 7 days × every run is painful (M365 in v2 is the realistic candidate), revisit. Cheap today.
- **Async harvest.** D-01 chose sequential. Revisit when v2 adds 3 Graph paginators if their wall-clock sum is uncomfortable. Likely still not worth the rewrite cost for a single-user job.
- **Soft-fail summarizer with empty-day marker.** Considered and rejected (D-03). If repopulation-via-retry consistently fails to recover a real day during the first weeks of real use, revisit — but the right fix would be `--force` (v2) not soft-fail.
- **WorkIQ / Microsoft 365 Copilot enrichment plane.** Same as Phase 2 deferred — different runtime context, conflicts with anti-inflation Core Value.
- **Drift-audit job (V2-AUDIT-01).** Not Phase 4.

</deferred>

---

*Phase: 4-Orchestration + Catch-up*
*Context gathered: 2026-05-13*
