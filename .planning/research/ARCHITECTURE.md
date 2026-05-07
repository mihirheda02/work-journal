# Architecture Research

**Domain:** Single-user, scheduled, ETL-style automation pipeline (multi-source harvest → deterministic filter → LLM summarize → file append)
**Researched:** 2026-05-07
**Confidence:** HIGH (stack and shape are well-understood; uncertainty is concentrated in Copilot CLI subprocess ergonomics and OneDrive sync semantics, called out below)

## Standard Architecture

### System Overview

```
┌───────────────────────────────────────────────────────────────────────┐
│                  Entry Point (CLI: work_journal.cli)                  │
│   bootstrap | run | dry-run | show | doctor                           │
└──────────┬────────────────────────────────────────────────────────────┘
           │
           ▼
┌───────────────────────────────────────────────────────────────────────┐
│                    Orchestrator (pipeline.run_daily)                  │
│   Owns: window planning, per-day loop, error boundary, exit code      │
└──┬─────────┬──────────────────────────┬──────────────┬────────────────┘
   │         │                          │              │
   │         ▼                          ▼              ▼
   │   ┌─────────┐              ┌─────────────┐  ┌─────────┐
   │   │  state  │              │    auth     │  │ notify  │
   │   │ (json)  │              │ (msal cache)│  │ (Teams) │
   │   └─────────┘              └──────┬──────┘  └─────────┘
   │                                   │
   ▼                                   │
┌──────────────────────────────────────┴────────────────────────────────┐
│                          Sources Layer (fetchers)                     │
│  ┌───────┐ ┌────────┐ ┌─────────┐ ┌─────┐ ┌────────┐ ┌────────────┐   │
│  │ teams │ │outlook │ │calendar │ │ ado │ │ claude │ │  copilot   │   │
│  │(graph)│ │(graph) │ │(graph)  │ │(rest│ │(jsonl) │ │  (jsonl)   │   │
│  └───┬───┘ └───┬────┘ └────┬────┘ └──┬──┘ └───┬────┘ └─────┬──────┘   │
│      │         │           │         │        │            │          │
│      └─────────┴───────────┴─────────┴────────┴────────────┘          │
│                              │                                        │
│                              ▼                                        │
│                  Iterable[ActivityItem]  (canonical)                  │
└──────────────────────────────┬────────────────────────────────────────┘
                               ▼
┌───────────────────────────────────────────────────────────────────────┐
│                  Filter / Normalize (filter.py)                       │
│  - Outcomes + key threads inclusion bar                               │
│  - Drop "thanks" / one-liner / pure-receive noise                     │
│  - Group session-JSONL events into per-session digests                │
│  - Group-by-day partitioner                                           │
└──────────────────────────────┬────────────────────────────────────────┘
                               ▼
┌───────────────────────────────────────────────────────────────────────┐
│              Summarizer (summarize.copilot_cli)                       │
│  - Renders day-digest markdown prompt                                 │
│  - Spawns `copilot -p` subprocess, captures stdout                    │
│  - Returns DaySummary (markdown body)                                 │
└──────────────────────────────┬────────────────────────────────────────┘
                               ▼
┌───────────────────────────────────────────────────────────────────────┐
│              Journal Writer (journal.writer)                          │
│  - Resolves <OneDrive>/work-journal/YYYY/MM.md                        │
│  - Read → append section → temp-write → os.replace (atomic)           │
│  - Lock file (per-month .lock) for concurrent-write protection        │
└───────────────────────────────────────────────────────────────────────┘
```

### Component Responsibilities

| Component | Responsibility | Typical Implementation |
|-----------|----------------|------------------------|
| `cli/` | Argument parsing, subcommand dispatch, exit codes | `argparse` or `typer`; thin — delegates to `pipeline` |
| `pipeline/` | Orchestrate the daily run; window planning; per-day loop; top-level error boundary | Pure-Python orchestrator; no I/O of its own beyond calling collaborators |
| `auth/` | MSAL device-code bootstrap, token cache (encrypted on disk), `get_token(scope)` | `msal.PublicClientApplication` with `SerializableTokenCache` persisted to `%APPDATA%\work-journal\token_cache.bin` |
| `sources/<src>/` | One module per source. Fetches *raw* events for a `(start, end)` window, yields `ActivityItem`s | `httpx.AsyncClient` (Graph/ADO) or local JSONL streaming reader (Claude/Copilot) |
| `filter/` | Apply "outcomes + key threads" inclusion rules; group session events into session digests; partition by calendar day | Pure functions over `ActivityItem` lists — no I/O, fully testable |
| `summarize/` | Render prompt, spawn `copilot -p`, parse output | `subprocess.run` with stdin pipe + timeout; returns `DaySummary` |
| `journal/` | Resolve OneDrive path; idempotent append; atomic write; per-month lock | `pathlib.Path` + `os.replace`; cross-process lock via `portalocker` or `msvcrt.locking` |
| `state/` | Per-source watermarks, last successful run, last bootstrap | Single `state.json` file under `%APPDATA%\work-journal\`; load/save with atomic replace |
| `notify/` | Send Teams "Notes to Self" failure messages | `POST /me/chats/{notesToSelf}/messages` via Graph |
| `models/` | Canonical dataclasses: `ActivityItem`, `DaySummary`, `RunState`, `SourceWatermark` | `@dataclass(frozen=True)` or `pydantic.BaseModel` |
| `config/` | Resolve OneDrive root, ADO org/project, scopes, paths | TOML or env-driven; single `Config.load()` |

## Recommended Project Structure

```
work_journal/
├── pyproject.toml              # uv/hatch project metadata
├── README.md
├── src/work_journal/
│   ├── __init__.py
│   ├── __main__.py             # `python -m work_journal` entry
│   ├── cli.py                  # argparse/typer surface
│   ├── config.py               # Config dataclass + load()
│   ├── pipeline.py             # run_daily(now) orchestrator
│   ├── models.py               # ActivityItem, DaySummary, RunState, SourceWatermark
│   ├── auth/
│   │   ├── __init__.py
│   │   ├── msal_client.py      # PublicClientApplication wiring
│   │   ├── token_cache.py      # Disk-persisted, encrypted (DPAPI on Windows)
│   │   └── scopes.py           # GRAPH_SCOPES, ADO_SCOPES constants
│   ├── sources/
│   │   ├── __init__.py
│   │   ├── base.py             # Source protocol: async fetch(window) -> AsyncIterator[ActivityItem]
│   │   ├── teams.py            # Graph: chats/messages, mentions
│   │   ├── outlook.py          # Graph: sentItems with substantive filter
│   │   ├── calendar.py         # Graph: calendarView with attendance
│   │   ├── ado.py              # ADO REST: PRs, reviews, work items
│   │   ├── claude.py           # Local JSONL: ~/.claude/projects/**/*.jsonl
│   │   └── copilot.py          # Local JSONL: ~/.copilot/session-state/**
│   ├── filter/
│   │   ├── __init__.py
│   │   ├── inclusion.py        # outcomes + key threads rules
│   │   ├── sessions.py         # group session events into per-session digest
│   │   └── partition.py        # group_by_day(items, tz) -> dict[date, list[Item]]
│   ├── summarize/
│   │   ├── __init__.py
│   │   ├── prompt.py           # render_day_prompt(day, items) -> str
│   │   └── copilot_cli.py      # spawn `copilot -p`, return DaySummary
│   ├── journal/
│   │   ├── __init__.py
│   │   ├── paths.py            # resolve <OneDrive>/work-journal/YYYY/MM.md
│   │   ├── writer.py           # append_section(month_path, day, body)
│   │   └── lock.py             # per-month file lock
│   ├── state/
│   │   ├── __init__.py
│   │   └── store.py            # load()/save() RunState atomically
│   ├── notify/
│   │   ├── __init__.py
│   │   └── teams.py            # send_notes_to_self(text)
│   └── util/
│       ├── timewindow.py       # plan_windows(last_run, now, cap=7d)
│       ├── logging.py          # rotating file logger
│       └── retry.py            # retry-with-backoff for HTTP
└── tests/
    ├── conftest.py             # fakes: FakeSource, FakeSummarizer, FakeNotifier
    ├── unit/
    │   ├── test_filter_*.py
    │   ├── test_partition.py
    │   ├── test_writer.py      # uses tmp_path
    │   ├── test_state.py
    │   └── test_timewindow.py
    ├── contract/
    │   └── test_source_protocol.py   # every source matches Source protocol
    └── integration/
        ├── fixtures/                 # canned Graph/ADO JSON, sample JSONLs
        ├── test_pipeline_dry_run.py  # full pipeline with FakeSummarizer
        └── test_jsonl_reader.py
```

### Structure Rationale

- **`sources/<src>/` symmetric layout:** Each source implements the same `Source` protocol so the orchestrator can iterate them uniformly. Adding a future source (e.g., GitHub.com PRs) is a one-file change.
- **`filter/`, `summarize/`, `journal/` as separate packages, not submodules of pipeline:** They're *independently testable units*. The pipeline is a thin composition layer. This is the single most important seam — keeps the LLM call and the filesystem write out of the orchestrator's body.
- **`models.py` at the top level:** Every layer needs `ActivityItem`. Putting it deep in any one package would create import cycles.
- **`auth/` separate from `sources/`:** Both Graph sources and ADO source need tokens. Putting `auth` *under* a source would be wrong; it's a horizontal capability.
- **`state/` separate from `journal/`:** State is small, frequent, hidden (`%APPDATA%`). The journal is large, append-only, user-visible (OneDrive). They have different write semantics and different failure modes.
- **`util/timewindow.py` extracted:** The "plan per-day windows from last_run with 7-day cap" logic is the single most bug-prone piece of date math in the project. It deserves its own module + heavy unit tests.

## Architectural Patterns

### Pattern 1: Source Protocol (uniform fetcher interface)

**What:** Every source module exports a class implementing a tiny `Source` protocol. The orchestrator never knows which source is which.

**When to use:** Any pipeline harvesting from N heterogeneous sources where adding source N+1 should not require touching the orchestrator.

**Trade-offs:** (+) Trivially mockable in tests, parallelizable, extensible. (−) Forces all sources into the same shape — fine here because they all yield `ActivityItem`.

**Example:**
```python
# sources/base.py
from typing import Protocol, AsyncIterator
from datetime import datetime
from work_journal.models import ActivityItem

class Source(Protocol):
    name: str  # "teams", "ado", "claude", ...
    async def fetch(self, start: datetime, end: datetime) -> AsyncIterator[ActivityItem]: ...

# pipeline.py
SOURCES: list[Source] = [TeamsSource(...), OutlookSource(...), AdoSource(...), ...]

async def harvest(start, end) -> list[ActivityItem]:
    results = await asyncio.gather(
        *(_collect(s, start, end) for s in SOURCES),
        return_exceptions=True,  # one source's failure does not kill the run
    )
    return _merge_with_partial_failures(results)
```

### Pattern 2: Fan-out fetch, sequential rest

**What:** Sources run concurrently (asyncio.gather), then everything downstream — filter, summarize, append — runs sequentially per day.

**When to use:** When fetch is I/O-bound across independent endpoints (Graph + ADO + local files) but the rest of the pipeline is small/CPU-light and benefits from sequential clarity.

**Trade-offs:** (+) Wall-clock win on fetch (5–6 sources × seconds → max of them). (+) Sequential downstream is debuggable and order-preserving for the journal. (−) Need partial-failure handling at the merge point.

**Example:**
```python
# pipeline.py
async def run_daily(now: datetime) -> ExitCode:
    state = state_store.load()
    windows = plan_windows(state.last_successful_run, now, cap_days=7)
    for window in windows:                  # sequential per day
        items = await harvest(window.start, window.end)         # parallel sources
        kept = filter_module.apply(items)                       # sync
        if not kept:
            journal.writer.append_empty_day(window.day)         # honest empty entry
        else:
            summary = summarize.run(window.day, kept)           # subprocess
            journal.writer.append_section(window.day, summary)  # atomic
        state.advance(window.day, per_source_watermarks_from(items))
        state_store.save(state)             # save after each day → resumable
    return 0
```

### Pattern 3: Atomic append via read-modify-temp-replace

**What:** Journal append is *not* `open("a")`. It's: read full month file → splice new day section in chronological position → write to sibling temp file → `os.replace(temp, target)` → release lock.

**When to use:** Any append-only file on a sync-watched directory (OneDrive, Dropbox, iCloud) where partial writes get noticed and synced.

**Trade-offs:** (+) Crash-safe; OneDrive never sees a half-written file. (+) Idempotent re-runs naturally produce identical output (modulo timestamp). (−) O(n) on file size — fine because monthly files are tens-to-hundreds of KB.

**Example:**
```python
# journal/writer.py
def append_section(month_path: Path, day: date, body: str) -> None:
    with file_lock(month_path):                     # cross-process lock
        existing = month_path.read_text(encoding="utf-8") if month_path.exists() else _month_header(day)
        if _day_already_present(existing, day):
            return                                  # idempotent
        merged = _splice_in_chronological_order(existing, day, body)
        tmp = month_path.with_suffix(f".md.tmp.{os.getpid()}")
        tmp.write_text(merged, encoding="utf-8")
        os.replace(tmp, month_path)                 # atomic on Windows + NTFS
```

### Pattern 4: Per-source watermarks in state (partial-progress resilience)

**What:** `state.json` holds *both* a global `last_successful_run` and per-source watermarks. If Graph fails but ADO succeeds, ADO's watermark advances; the next run only re-fetches Graph.

**When to use:** Multi-source harvest where source failures are independent and re-fetching is expensive or rate-limited.

**Trade-offs:** (+) No re-pulling 24h of ADO data when only Teams flaked. (−) State schema is slightly larger and needs migration discipline. Worth it.

**Example:**
```python
# models.py
@dataclass
class SourceWatermark:
    source: str               # "teams", "ado", ...
    last_fetched_through: datetime
    last_status: Literal["ok", "failed"]
    last_error: str | None

@dataclass
class RunState:
    schema_version: int = 1
    last_successful_run: datetime | None = None   # set only when ALL sources OK on this day
    watermarks: dict[str, SourceWatermark] = field(default_factory=dict)
    last_bootstrap: datetime | None = None
```

### Pattern 5: Dry-run / preview as a first-class CLI mode

**What:** `work-journal dry-run --date 2026-05-06` runs the entire pipeline through summarize and prints the markdown to stdout instead of writing to the journal.

**When to use:** Any pipeline that mutates user-visible output. Indispensable for debugging the inclusion filter and for manually backfilling.

**Trade-offs:** (+) Cuts feedback loop from "run task scheduler, open OneDrive" to "run command, see stdout". (+) Doubles as the manual-backfill tool. (−) None meaningful.

## Data Flow

### Canonical `ActivityItem` shape

```python
# models.py
from datetime import datetime
from typing import Literal, Any

ItemType = Literal[
    "teams.message", "teams.mention",
    "outlook.email_sent", "outlook.email_replied",
    "calendar.meeting_attended",
    "ado.pr_authored", "ado.pr_reviewed", "ado.workitem_updated",
    "claude.session", "copilot.session",
]

@dataclass(frozen=True)
class ActivityItem:
    source: str                 # "teams" | "outlook" | "calendar" | "ado" | "claude" | "copilot"
    type: ItemType              # narrow classification used by filter rules
    timestamp: datetime         # UTC, source-of-truth time for day partitioning
    title: str                  # short human-readable label
    summary: str                # 1–3 sentence pre-LLM digest
    raw_ref: str                # stable id/url to find original (msg id, PR url, file path)
    # Type-specific structured payload — preserved for the filter and prompt renderer:
    payload: dict[str, Any]     # e.g. for claude.session:
                                # {"session_id", "started_at", "ended_at",
                                #  "user_prompts": [...], "files_modified": [...],
                                #  "commands_run": [...], "cwd": "..."}
    # For partial-progress reporting:
    fetch_status: Literal["ok", "partial", "failed"] = "ok"
```

The deterministic pre-filter for session JSONLs runs *inside* `sources/claude.py` and `sources/copilot.py` — by the time an item leaves the source, the 95% size reduction is already done and lives in `payload`. The downstream `filter/` module never sees the raw transcript.

### Request Flow

```
[Task Scheduler 5:30pm]
        ↓
[python -m work_journal run]
        ↓
[cli.py]  →  [pipeline.run_daily(now=datetime.now())]
                         ↓
                 [state.load()] → RunState
                         ↓
                 [timewindow.plan_windows(last_run, now)] → [DayWindow, DayWindow, ...]
                         ↓
                 ┌───── for window in windows: ────────────────────────────┐
                 │                                                          │
                 │  asyncio.gather(                                         │
                 │     teams.fetch(w),  outlook.fetch(w),  calendar.fetch(w),│
                 │     ado.fetch(w),    claude.fetch(w),   copilot.fetch(w) │
                 │  )                                                       │
                 │     ↓                                                    │
                 │  list[ActivityItem]                                      │
                 │     ↓                                                    │
                 │  filter.inclusion.apply()  →  list[ActivityItem]         │
                 │     ↓                                                    │
                 │  summarize.copilot_cli.run(day, items) → DaySummary      │
                 │     ↓                                                    │
                 │  journal.writer.append_section(day, summary)             │
                 │     ↓                                                    │
                 │  state.advance(window.day, watermarks); state.save()     │
                 │                                                          │
                 └──────────────────────────────────────────────────────────┘
                         ↓
                 [exit 0]

  on any uncaught exception:
        ↓
  [notify.teams.send_notes_to_self(traceback)] → [exit non-zero]
```

### State Management

```
%APPDATA%\work-journal\
├── token_cache.bin          # MSAL serialized cache (DPAPI-encrypted)
├── state.json               # RunState (last_successful_run, per-source watermarks)
├── logs\
│   └── work-journal.log     # rotating, last 30 days
└── locks\
    └── 2026-05.md.lock      # per-month write lock
```

State write is atomic (`tmp + os.replace`). State is read once per run, mutated in memory, saved after each day's successful append → resumable mid-window.

### Key Data Flows

1. **Daily run:** Scheduler → CLI → orchestrator → fan-out fetch → merge → filter → group-by-day → per-day [summarize → append → state.save] → exit.
2. **Failure:** Any uncaught exception in the pipeline → outer `try` in `cli.py` → `notify.teams.send_notes_to_self(short_traceback)` → exit 1. Per-source failures are caught inside `harvest()` and recorded as `fetch_status="failed"` so successful sources still progress.
3. **Catch-up:** Same code path as a normal run; `plan_windows` returns N windows instead of 1. Each window is independent — failure on day 3 of 5 leaves days 1–2 written and watermark at end-of-day-2.
4. **Bootstrap:** `work-journal bootstrap` → `auth.msal_client.acquire_via_device_flow(scopes)` → write `token_cache.bin` → done. Independent of pipeline.
5. **Dry-run:** Same as daily but `journal.writer` is replaced with `journal.preview` that prints to stdout. Composes by dependency injection in the orchestrator.

## Catch-Up Logic (where it lives)

`util/timewindow.py` owns this *entirely*. Single pure function:

```python
def plan_windows(
    last_successful_run: datetime | None,
    now: datetime,
    *,
    tz: ZoneInfo,                  # local tz for "calendar day" boundaries
    cap_days: int = 7,
) -> list[DayWindow]:
    """
    Returns one DayWindow per calendar day in (last_successful_run, now],
    capped at the most recent `cap_days`. Each window has UTC start/end and
    the local-tz `day` it represents.

    First-ever run (last_successful_run is None): returns [today_so_far].
    Same-day re-run: returns [today_so_far] — idempotent via journal writer.
    Older than cap: silently truncates; logs a warning.
    """
```

The orchestrator just iterates the result. All date-math complexity is contained in one ~50-line module with ~20 unit tests. **Do not put this logic in the orchestrator.**

## Auth Lifecycle

| Phase | Where it lives | Behavior |
|-------|----------------|----------|
| First-ever bootstrap | `cli.py: bootstrap` → `auth.msal_client.acquire_via_device_flow` | Print device-code URL + code; block until user completes; persist cache |
| Daily run, valid refresh token | `auth.msal_client.get_token(scope)` | Silent acquire from cache; refresh if needed |
| Daily run, expired refresh token | `get_token` raises `AuthExpired` | Caught at `cli.py` outer try → `notify.teams.send("Re-run: work-journal bootstrap")` → exit 2. **No interactive prompt during scheduled run** |
| Doctor / sanity check | `cli.py: doctor` | Tries silent acquire for each scope, reports OK / EXPIRED |

The `AuthExpired` distinct exception type is important: it has a different remediation (run bootstrap) than a generic Graph 5xx (just retry tomorrow).

## Build Order (dependency-grounded)

This is a strict topological order — each step depends only on what's above it. Recommended phase split below.

| # | Component | Why this order | Dependencies |
|---|-----------|----------------|--------------|
| 1 | `models.py` (ActivityItem, RunState, DaySummary, DayWindow) | Everything imports it | none |
| 2 | `config.py` | Auth needs OneDrive path, ADO org, scopes | models |
| 3 | `util/timewindow.py` + `util/logging.py` + `util/retry.py` | Pipeline math; pure functions; testable in isolation | models |
| 4 | `state/store.py` | Cheapest possible "real" component; build first to exercise atomic-write pattern | models |
| 5 | `journal/writer.py` + `journal/paths.py` + `journal/lock.py` | Same atomic-write pattern as state but on user-visible files; canary for OneDrive behavior | models, util |
| 6 | `auth/` (msal_client, token_cache, scopes) | Required by all Graph/ADO sources; bootstrap CLI works end-to-end before any source exists | config |
| 7 | `notify/teams.py` | Tiny Graph POST; validates the auth path; gives us the failure-reporting channel before we have things that fail | auth |
| 8 | **CLI skeleton: `bootstrap` + `doctor`** | Real, useful, deployable surface. Catches MSAL/Graph issues before any business logic exists | auth, notify |
| 9 | `sources/base.py` Source protocol | Defines the contract every source must satisfy | models |
| 10 | `sources/teams.py` (or any one Graph source) | First real fetcher; proves Graph paging, scope, rate-limit handling | auth, models |
| 11 | Remaining Graph sources: `outlook`, `calendar` | Same patterns as teams; cheap once teams is right | step 10 |
| 12 | `sources/ado.py` | Different auth scope, different REST shape; isolate after Graph is solid | auth, models |
| 13 | `sources/claude.py` + `sources/copilot.py` | Local file harvest + deterministic pre-filter — fully offline; can be built in parallel with Graph work but easier to leave for last | models, util |
| 14 | `filter/inclusion.py` + `filter/sessions.py` + `filter/partition.py` | Needs realistic ActivityItems from real sources to design rules well | models, sources |
| 15 | `summarize/prompt.py` + `summarize/copilot_cli.py` | Needs filtered items as input | filter |
| 16 | `pipeline.py` orchestrator | Composes everything | all of the above |
| 17 | `cli.py` `run` and `dry-run` subcommands | Final wiring | pipeline |
| 18 | Task Scheduler XML / `setup.ps1` | Last — only when end-to-end works manually | cli |

### Suggested phase boundaries (for the roadmap)

- **Phase A — Foundation (steps 1–8):** models, config, util, state, journal/writer, auth, notify, `bootstrap`/`doctor` CLI. Outcome: `work-journal bootstrap` and `work-journal doctor` work; auth + atomic write + Teams notify all proven.
- **Phase B — Sources (steps 9–13):** all six sources behind the `Source` protocol, each independently runnable via a hidden `work-journal fetch <source> --date X` debug command. Outcome: every source produces real `ActivityItem`s.
- **Phase C — Filter + Summarize (steps 14–15):** inclusion rules, session grouping, day partitioner, prompt renderer, Copilot CLI subprocess. Outcome: `dry-run` prints a real summary for a real day.
- **Phase D — Orchestration + Catch-up (steps 16–17):** pipeline, run subcommand, multi-day catch-up, partial-progress watermarks. Outcome: `work-journal run` works end-to-end.
- **Phase E — Deployment + Polish (step 18):** Task Scheduler entry, install script, log rotation, doctor improvements, idempotency tests.

Rationale for putting auth + journal-writer + notify ahead of sources: those are the three **trust-establishing** pieces. If atomic write to OneDrive is wrong, nothing downstream matters; if Teams notify doesn't work, we never see failures. Get them right against a single mocked source before scaling to six.

## Test Seams and Isolation Boundaries

| Seam | What it isolates | Test strategy |
|------|------------------|---------------|
| `Source` protocol | All HTTP / filesystem I/O for harvest | `FakeSource` returning canned `ActivityItem` lists; `tests/contract/` ensures every real source matches the protocol |
| `SummarizerPort` (interface above `summarize.copilot_cli`) | Subprocess + LLM nondeterminism | `FakeSummarizer` returning fixed markdown; integration tests skip the subprocess |
| `NotifierPort` (interface above `notify.teams`) | Graph POST | `RecordingNotifier` capturing messages; assert correct text on simulated failure |
| `Clock` injected into pipeline | `datetime.now()` | Pass `now: datetime` into `run_daily(now)`; tests pin time |
| `journal.writer.append_section(month_path, ...)` accepts `Path` | OneDrive vs `tmp_path` | Use `pytest`'s `tmp_path` fixture; never touch real OneDrive in tests |
| `state.store` accepts a path | `%APPDATA%` vs tmp | Same pattern |
| `filter/` is pure functions | Decoupled from I/O | Pure unit tests; large fixtures of `ActivityItem` lists |
| HTTP mocking for sources | Real Graph/ADO | `respx` (for httpx) at the source level; canned JSON fixtures in `tests/integration/fixtures/` |

The non-negotiable rule: **the orchestrator (`pipeline.py`) takes its collaborators as constructor/function arguments**, never imports concrete implementations. That single discipline makes a full end-to-end test possible without any network, subprocess, or OneDrive call.

```python
# pipeline.py
async def run_daily(
    now: datetime,
    *,
    sources: list[Source],
    summarizer: SummarizerPort,
    journal_writer: JournalWriter,
    state_store: StateStore,
    notifier: NotifierPort,
    config: Config,
) -> int: ...
```

## CLI Surface

| Command | Purpose | Behavior |
|---------|---------|----------|
| `work-journal bootstrap` | First-time auth | MSAL device-code; prints code+URL; blocks until cached |
| `work-journal run` | Default daily run (Task Scheduler invokes this) | Full pipeline, writes to journal, exits 0/non-zero |
| `work-journal dry-run [--date YYYY-MM-DD]` | Preview a day's entry without writing | Runs full pipeline; prints markdown to stdout; touches no files |
| `work-journal show [YYYY-MM]` | Open / print this month's journal | Prints contents (or `start` on Windows) of `<OneDrive>/work-journal/YYYY/MM.md` |
| `work-journal doctor` | Sanity check | Verifies: token cache valid, OneDrive path resolves, `copilot` on PATH, state.json readable, last run age |
| `work-journal fetch <source> [--date YYYY-MM-DD]` *(hidden/debug)* | Run a single source and dump JSON | For debugging a specific source in isolation |
| `work-journal backfill --from YYYY-MM-DD --to YYYY-MM-DD` *(stretch)* | Manual backfill bypassing the 7-day cap | Sequential per-day runs; explicit user opt-in |

Defaults that matter:
- No subcommand → print short status (last successful run, days since, next scheduled time) — friendlier than help text on a tool the user invokes rarely.
- Exit codes: `0` ok, `1` partial failure (some sources failed but day was written), `2` auth-needs-bootstrap, `3` unrecoverable.

## Failure Modes (Architecture-Level)

| Failure | Where caught | Recovery |
|---------|--------------|----------|
| One source 5xx / timeout | `harvest()` `return_exceptions=True` | Mark source `fetch_status="failed"`; do NOT advance that source's watermark; other sources proceed; day is written if any source returned content; partial flag in state |
| All sources fail | `harvest()` returns empty | No journal write for that day; do NOT advance `last_successful_run`; notify Teams |
| MSAL refresh expired | `get_token` raises `AuthExpired` | CLI catches; notifies; exits 2; user runs `bootstrap` |
| `copilot` CLI not on PATH or non-zero | `summarize.copilot_cli` raises `SummarizerUnavailable` | Notify; do not write empty/garbage; do not advance `last_successful_run` |
| OneDrive folder not present (offline first-run) | `journal.paths.resolve` raises | Notify; exit |
| Concurrent run (two task scheduler instances) | `journal/lock.py` per-month lock | Second instance blocks briefly or exits with "already running"; state file also lock-protected |
| Crash mid-multi-day catch-up | State saved after each day | Next run resumes from last-saved watermark; idempotent journal writer prevents duplicates |
| Idempotent re-run on same day | `journal.writer._day_already_present` check | Returns without modifying file; logs "already written" |

## Anti-Patterns

### Anti-Pattern 1: One mega-script

**What people do:** Single `work_journal.py` with `if __name__ == "__main__"` at the bottom, all sources inline.
**Why it's wrong:** Untestable, every change risks every source, no dry-run mode, can't debug a single source in isolation.
**Do this instead:** Layered packages with `Source` protocol from day one. Even for "small" automation tools — *especially* for them, because they grow.

### Anti-Pattern 2: `open(month_path, "a")` for journal append

**What people do:** Plain append mode.
**Why it's wrong:** OneDrive sync sees partial writes; concurrent runs corrupt the file; no idempotency check; rerunning duplicates entries.
**Do this instead:** Read-splice-temp-replace under a per-month file lock, with an idempotency check on `## YYYY-MM-DD` headers.

### Anti-Pattern 3: Single global watermark

**What people do:** Just `last_successful_run` in state, advanced only when everything succeeds.
**Why it's wrong:** A flaky Graph day causes ADO to be re-fetched on the next run, hitting rate limits and producing duplicate entries unless the writer is also idempotent (it is, but defense in depth).
**Do this instead:** Per-source watermarks; the global `last_successful_run` advances only when all sources reported `ok` on that day.

### Anti-Pattern 4: Sending raw JSONL transcripts to the LLM

**What people do:** `subprocess.run(["copilot", "-p", "summarize this:", raw_transcript])`.
**Why it's wrong:** Tens of MB per day, dominated by tool-result noise; blows context window; expensive; the LLM produces worse output from noisier input than from a clean structured digest.
**Do this instead:** Deterministic pre-filter inside `sources/claude.py` and `sources/copilot.py`. Extract user prompts, files modified, commands run, time range. The LLM sees a tidy bullet list, not a transcript. (This is in the project's stated decisions; flagging it as architecture so it's not "lost in implementation".)

### Anti-Pattern 5: Doing date math in the orchestrator

**What people do:** Compute "last 7 days" with ad-hoc `timedelta` and `datetime.now()` mixed into the loop.
**Why it's wrong:** Timezone bugs (UTC vs local "calendar day"), DST bugs, edge cases at midnight, untestable.
**Do this instead:** `util/timewindow.plan_windows(...)` — single pure function, time-zone-aware, exhaustively unit-tested. Orchestrator just iterates its output.

### Anti-Pattern 6: Interactive auth prompt during scheduled run

**What people do:** Fall through to device-code flow if refresh fails — but Task Scheduler has no console.
**Why it's wrong:** The run hangs invisibly; user has no idea anything failed.
**Do this instead:** Distinguish `AuthExpired` from other failures; on `AuthExpired`, notify Teams ("re-run `work-journal bootstrap`") and exit. Bootstrap is a *separate, manual* CLI command.

## Integration Points

### External Services

| Service | Integration Pattern | Notes |
|---------|---------------------|-------|
| Microsoft Graph (Teams, Outlook, Calendar) | `httpx.AsyncClient` + bearer token from MSAL; paginated via `@odata.nextLink`; respect `Retry-After` | Scopes: `Chat.Read`, `Mail.Read`, `Calendars.Read`, `User.Read`; `Chat.ReadWrite` for Notes-to-Self post |
| Azure DevOps REST | `httpx.AsyncClient` + Entra bearer token (audience `499b84ac-1321-427f-aa17-267ca6975798`); per-org base URL | Distinct scope from Graph; needs separate `get_token` call. Reference: learn.microsoft.com/azure/devops/integrate/get-started/authentication/entra |
| Local Claude Code session JSONL | Streaming line reader on `~/.claude/projects/<encoded-cwd>/*.jsonl`; mtime-based discovery | Files can be MB-sized; never load whole file into memory; pre-filter inline |
| Local Copilot CLI session state | Same pattern, different path: `~/.copilot/session-state/` | Schema may differ from Claude — isolate parsing in `sources/copilot.py` |
| GitHub Copilot CLI | `subprocess.run(["copilot", "-p", prompt], capture_output=True, timeout=120)` | Stdin or `-p` flag — verify which works headlessly. Exit non-zero → `SummarizerUnavailable`. **Confidence: MEDIUM — verify exact invocation against current Copilot CLI docs before building** |
| Microsoft OneDrive | Plain filesystem path (sync client mounts as a folder); resolve via `%OneDriveCommercial%` env var | Confidence: HIGH for path; MEDIUM for write semantics — atomic-replace pattern is the safe answer for any sync-watched folder |
| Windows Task Scheduler | `schtasks` XML import; trigger Daily 17:30 with "Run task as soon as possible after a scheduled start is missed" enabled | The "missed start" flag is what gives us catch-up after laptop-was-off; the 7-day cap inside the app gives us the upper bound |

### Internal Boundaries

| Boundary | Communication | Notes |
|----------|---------------|-------|
| `pipeline ↔ sources` | `Source.fetch(start, end) -> AsyncIterator[ActivityItem]` | Async generator; sources own their own HTTP clients; orchestrator owns concurrency |
| `pipeline ↔ filter` | Pure function: `apply(items: list[ActivityItem]) -> list[ActivityItem]` | No I/O in filter; trivially testable |
| `pipeline ↔ summarize` | Port: `SummarizerPort.summarize(day, items) -> DaySummary` | Hides subprocess; swappable for `FakeSummarizer` |
| `pipeline ↔ journal` | Port: `JournalWriter.append_section(day, body)` | Hides filesystem; swappable for `PreviewWriter` (dry-run) |
| `pipeline ↔ state` | `StateStore.load() / save(state)` | Hides JSON file location; swappable for in-memory store in tests |
| `pipeline ↔ notify` | Port: `NotifierPort.send(text)` | Hides Graph POST; swappable for `RecordingNotifier` |
| `auth ↔ sources (Graph)` | `auth.get_graph_token() -> str` | Sources never construct MSAL clients themselves |
| `auth ↔ sources (ADO)` | `auth.get_ado_token() -> str` | Distinct scope; distinct method to make the boundary explicit |

## Scaling Considerations

This is a *single-user* tool. Real scaling axes are:

| Axis | At normal load (1 user, 1 day) | At stress (1 user, 7-day catch-up after vacation) | Mitigation if it breaks |
|------|--------------------------------|----------------------------------------------------|--------------------------|
| Graph/ADO API calls | tens | low hundreds | Already use paging + `Retry-After`; rate limits are generous for delegated tokens |
| Local JSONL bytes | low MB | tens of MB | Streaming reader + inline pre-filter (already designed in) |
| LLM context | small per day | unchanged (we summarize per-day, not per-week) | Per-day boundary is the natural budget guard |
| Monthly journal file size | tens of KB | unchanged | Read-splice-write is fine up to a few MB |
| Wall-clock for full run | 10–30 s | 1–3 min (7 sequential days × parallel fetch) | Acceptable for an evening cron job; if it becomes painful, parallelize day-windows too — but don't until it hurts |

There is no realistic scenario where this tool needs distributed anything. Resist that gravitational pull.

## Sources

- Microsoft Graph Notes-to-Self chat pattern: `POST /me/chats/{notesToSelf}/messages` — Graph docs (referenced in PROJECT.md)
- ADO Entra auth: https://learn.microsoft.com/en-us/azure/devops/integrate/get-started/authentication/entra (HIGH confidence, official)
- MSAL Python token cache patterns: `msal.SerializableTokenCache` + DPAPI on Windows — official MSAL docs (HIGH)
- Copilot CLI headless invocation: https://docs.github.com/en/copilot/how-tos/copilot-cli/automate-copilot-cli/automate-with-actions (referenced in PROJECT.md; MEDIUM — verify exact `copilot -p` flags before building summarizer)
- Atomic file replace on Windows: `os.replace` is atomic on NTFS for same-volume targets — Python stdlib docs (HIGH)
- Pattern for sync-folder-safe writes (OneDrive/Dropbox/iCloud): community consensus — temp-write + rename, hold lock during the swap (MEDIUM, well-supported)

---
*Architecture research for: single-user scheduled multi-source ETL with LLM summarization*
*Researched: 2026-05-07*
