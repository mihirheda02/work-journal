# Phase 1: Foundation - Research

**Researched:** 2026-05-07
**Domain:** Auth + atomic FS + state + notification + CLI + observability primitives (Windows-only)
**Confidence:** HIGH (stack pre-locked in CLAUDE.md / STACK.md; versions previously verified)

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions
- **D-01:** Use stdlib `argparse` for the `work-journal` command and all subcommands. Subparser per subcommand.
- **D-02:** Mixed-style models. **pydantic v2** for persisted/loaded types (`RunState`, `SourceWatermark`, `Config`); frozen `@dataclass` for in-memory pass-through types (`ActivityItem`, `DaySummary`, `DayWindow`).
- **D-03:** `RunState` MUST carry an explicit `schema_version: int` field from day one (start at `1`). No silent auto-upgrade — bad version = explicit error.
- **D-04:** Dual sinks via `structlog` — JSON file sink to `%LOCALAPPDATA%/work-journal/logs/work-journal.log`; stdout key=value (ConsoleRenderer with timestamps) for interactive subcommands.
- **D-05:** Daily rotation, keep 14 days via `logging.handlers.TimedRotatingFileHandler(when='midnight', backupCount=14)`. Active file `work-journal.log`; rotated `work-journal.log.YYYY-MM-DD`.
- **D-06:** Operational logs (local, 14d retention) ≠ journal content (OneDrive, append-only forever). Reinforce in `doctor` and README.
- **D-07:** NOTIF-03 weekly heartbeat is a `work-journal heartbeat` Python subcommand, NOT a separate PowerShell script. Reuses `state.py` loader, `notify.teams` ladder, logging.
- **Bootstrap consent strategy (locked in CONTEXT specifics):** Acquire full Phase 2 scope set during Phase 1 bootstrap so user sees ONE consent screen. Includes `Chat.ReadWrite`, `Chat.Read`, `Mail.Read`, `Calendars.Read`, `User.Read` for Graph + ADO `499b84ac-1321-427f-aa17-267ca6975798/.default`.
- **Heartbeat exit code:** When `last_successful_run` is stale, heartbeat writes Event Log AND exits non-zero so Task Scheduler "Last Run Result" surfaces it.
- **`%OneDriveCommercial%`** is the canonical OneDrive root discovery (JOUR-06); explicit error if unset.

### Claude's Discretion
- Notes-to-Self chat resolution technique (researcher recommends — see Subsystem 4).
- File-lock implementation: default to stdlib `msvcrt.locking` (Windows-only, no deps).
- `doctor` exact output format and exit codes.
- Bootstrap-time validation probe set (researcher enumerates — see Subsystem 1).
- Tmp-file naming for atomic writes (`.md.tmp.{pid}` pattern from ARCHITECTURE.md is fine).

### Deferred Ideas (OUT OF SCOPE for Phase 1)
- `work-journal show [YYYY-MM]` — Phase 5.
- `work-journal run` — Phase 4. `work-journal dry-run` — Phase 3.
- Task Scheduler XML / install script — Phase 5 (DEPLOY-02/03). The `heartbeat` subcommand exists in Phase 1; *registration* is Phase 5.
- Sensitivity-label / codename redaction — v2.
- Cross-platform file locking (`portalocker`) — out unless concrete need surfaces.
</user_constraints>

## Phase 1 Goal Recap

Build the trust primitives the entire pipeline depends on, with no business logic, sources, or LLM yet. Deliverables: MSAL device-code bootstrap with DPAPI-encrypted token cache and silent refresh for both Graph and ADO scopes; atomic OneDrive markdown append (read-splice-temp-replace, idempotent on `## YYYY-MM-DD` headers, per-month lock); atomic `state.json` with versioned schema and per-source watermarks; a four-rung failure-notify ladder (Teams Notes-to-Self → OneDrive `FAILURE-*.md` → Windows Event Log → local logfile); pure time-window module; `work-journal` CLI with `bootstrap`, `doctor`, and `heartbeat` subcommands; structlog dual-sink observability with 14-day rotation; `pip install -e .` packaging.

## Domain Map

The 7 subsystems and their dependencies:

```
                  ┌─────────────────┐
                  │ 6. Logging      │  (depended on by all)
                  │   structlog     │
                  └────────┬────────┘
                           │
   ┌───────────────────────┼───────────────────────────┐
   │                       │                           │
┌──▼───────┐         ┌─────▼──────┐            ┌───────▼──────┐
│ 1. Auth  │         │ 3. State   │            │ 5. CLI       │
│  MSAL +  │◄───────►│  state.json│◄──────────►│  argparse    │
│  DPAPI   │         │  pydantic  │            │  bootstrap/  │
└────┬─────┘         └──────┬─────┘            │  doctor/     │
     │                      │                  │  heartbeat   │
     │                      │                  └──────┬───────┘
     │  ┌──────────────┐    │                         │
     └─►│ 4. Notify    │◄───┘                         │
        │   ladder     │◄─────────────────────────────┘
        │  (uses Auth  │
        │   for Teams) │
        └──────┬───────┘
               │
        ┌──────▼─────────┐                  ┌────────────────┐
        │ 2. Atomic write│                  │ 7. Scheduler   │
        │  OneDrive .md  │                  │  (Phase 5; XML │
        │  + .lock       │                  │   skeleton only│
        └────────────────┘                  │   in Phase 1)  │
                                            └────────────────┘
```

Dependencies:
- **Logging (6)** is a leaf dep — everything imports it; must be initialized first in every CLI entry point.
- **Auth (1)** depends on logging + state (caches notes-to-self chatId in state).
- **State (3)** depends on logging only.
- **Atomic write (2)** depends on logging only — pure FS module.
- **Notify ladder (4)** depends on auth (for Teams), atomic write (for FAILURE.md), logging (for last rung).
- **CLI (5)** is the composition root; depends on all of 1-4 + 6.
- **Scheduler (7)** is a Phase-5 deliverable; only the *task XML skeleton* is sketched here (informational — do not register in Phase 1).

## Subsystem Research

### 1. MSAL device-code + DPAPI cache

**Concrete pattern:**
```python
# auth/msal_client.py
import msal
from msal_extensions import (
    PersistedTokenCache, FilePersistenceWithDataProtection, build_encrypted_persistence,
)
from pathlib import Path

GRAPH_SCOPES = [
    "Chat.ReadWrite",   # Notes-to-Self send + bootstrap-time chat list
    "Chat.Read",        # Phase 2 read
    "Mail.Read", "Calendars.Read", "User.Read",
]
ADO_SCOPES = ["499b84ac-1321-427f-aa17-267ca6975798/.default"]
TENANT_ID = "<configured>"
CLIENT_ID = "<configured public-client app id>"

def _cache(cache_path: Path) -> PersistedTokenCache:
    persistence = build_encrypted_persistence(str(cache_path))  # DPAPI on Windows
    return PersistedTokenCache(persistence)

def app(cache_path: Path) -> msal.PublicClientApplication:
    return msal.PublicClientApplication(
        client_id=CLIENT_ID,
        authority=f"https://login.microsoftonline.com/{TENANT_ID}",
        token_cache=_cache(cache_path),
    )

def acquire_silent(pca, scopes: list[str]) -> str:
    accts = pca.get_accounts()
    if not accts:
        raise AuthExpired("no cached account; run `work-journal bootstrap`")
    res = pca.acquire_token_silent(scopes, account=accts[0])
    if not res or "access_token" not in res:
        # Empty result OR explicit error == refresh failure
        raise AuthExpired(res.get("error_description") if res else "silent refresh returned None")
    return res["access_token"]

def acquire_device_code(pca, scopes: list[str]) -> dict:
    flow = pca.initiate_device_flow(scopes=scopes)
    if "user_code" not in flow:
        raise RuntimeError(f"device flow init failed: {flow.get('error_description')}")
    print(flow["message"])  # tells user to visit URL + code
    return pca.acquire_token_by_device_flow(flow)  # blocks until user completes
```

**Bootstrap validation probes (smallest sufficient set):**
- Graph: `GET https://graph.microsoft.com/v1.0/me` → 200 confirms token + tenant + user identity. One call, no perms beyond `User.Read`.
- ADO: `GET https://dev.azure.com/{org}/_apis/connectionData?api-version=7.1` → 200 confirms Entra token accepted by ADO and the org/user is reachable.
- (Optional, recommended) Notes-to-Self chat resolution at bootstrap (see Subsystem 4 for details), then cache the resolved `chatId` in `state.json`.

**Gotchas:**
- `acquire_token_silent` returns `None` on no account, returns a dict with `error="invalid_grant"` on revoked refresh — handle BOTH paths as `AuthExpired`. Do NOT only check exception type.
- Two scope sets means **two `acquire_token_silent` calls** per run. Conditional Access can revoke one but not the other (rare). Treat them as independent failures.
- DPAPI cache is encrypted under the **interactive user's profile**. A Task Scheduler task running as SYSTEM cannot decrypt it. The task MUST run as the user with "Run only when user is logged on" disabled but with stored credentials OR with the password — Phase 5 problem, but flag it.
- Public-client app registration in Entra: ensure "Allow public client flows" = Yes; redirect URI must include `https://login.microsoftonline.com/common/oauth2/nativeclient` for device-code.
- The `build_encrypted_persistence` path should live under `platformdirs.user_data_dir("work-journal")` — e.g. `token_cache.bin`. Do NOT put it on OneDrive.

**Open question for planner:**
- Where does `CLIENT_ID` / `TENANT_ID` live? `.env` via `python-dotenv` (CONTEXT specifies it as optional), `pyproject.toml` `[tool.work-journal]`, or hardcoded for the personal-tenant case? Recommend `.env` loaded via stdlib if present, with a clear error otherwise.

---

### 2. Atomic OneDrive write

**Concrete pattern:**
```python
# journal/writer.py
import os, msvcrt, tempfile
from pathlib import Path
from datetime import date

DAY_HEADER = "## "  # "## 2026-05-07"

def append_day(month_md: Path, day: date, body_md: str) -> bool:
    """Returns True if appended, False if header already present (idempotent)."""
    month_md.parent.mkdir(parents=True, exist_ok=True)
    header = f"{DAY_HEADER}{day.isoformat()}"

    lock_path = month_md.with_suffix(month_md.suffix + ".lock")
    with open(lock_path, "a+b") as lock_fp:
        msvcrt.locking(lock_fp.fileno(), msvcrt.LK_LOCK, 1)  # blocking exclusive
        try:
            existing = ""
            if month_md.exists():
                # Defensive: OneDrive Files-On-Demand may raise OSError errno 22 mid-hydration
                for attempt in range(3):
                    try:
                        existing = month_md.read_text(encoding="utf-8", newline="\n")
                        break
                    except OSError as e:
                        if e.errno == 22 and attempt < 2:
                            import time; time.sleep(0.5 * (attempt + 1)); continue
                        raise
                if header in existing:
                    return False  # idempotent no-op (JOUR-05)

            new_content = existing
            if new_content and not new_content.endswith("\n"):
                new_content += "\n"
            new_content += f"\n{header}\n\n{body_md.rstrip()}\n"

            tmp = month_md.with_name(f"{month_md.name}.tmp.{os.getpid()}")
            with open(tmp, "w", encoding="utf-8", newline="\n") as f:
                f.write(new_content)
                f.flush(); os.fsync(f.fileno())
            os.replace(tmp, month_md)  # atomic on same volume
            return True
        finally:
            msvcrt.locking(lock_fp.fileno(), msvcrt.LK_UNLCK, 1)
```

**Gotchas:**
- **NEVER** `open(..., 'a')` — race with OneDrive sync on placeholder/hydration files. Always read-whole, append-in-memory, atomic-replace.
- `os.replace` is atomic only on the same volume — `*.tmp` MUST be in the same directory as the target, not in `%TEMP%`.
- UTF-8 **no BOM**: `encoding="utf-8"` (not `"utf-8-sig"`). `newline="\n"` to force LF; otherwise Python will translate to CRLF on Windows and the file becomes inconsistent across re-writes.
- Idempotency check is a **substring** match on `## YYYY-MM-DD`. Be careful of false positives: a future entry that quotes the header in a code block. Mitigation: anchor to start-of-line (`f"\n{header}\n" in f"\n{existing}"`).
- OneDrive Files-On-Demand: a "cloud-only" file shows `os.path.getsize` as the real size but `open(...)` triggers download. During hydration, sporadic `OSError errno 22 (Invalid argument)` can occur — retry 2-3x with short sleep.
- The `.lock` file lives next to the journal file inside OneDrive — that's fine, OneDrive will sync it but `msvcrt.locking` is local-OS only and cross-machine concurrency isn't a concern (single-laptop tool).
- Long-path support: `<OneDrive>\work-journal\YYYY\MM.md` is well under MAX_PATH (~260) for normal `%OneDriveCommercial%` locations, but if the user has a deeply nested OneDrive root, prefix with `\\?\` — defer until it actually breaks.

**Open question for planner:**
- Do we lock per-month-file (recommended) or a single global `work-journal.lock` in `%LOCALAPPDATA%`? Per-month allows concurrent writes across months, which won't happen in practice for a daily job — pick whichever is simpler. Recommend per-month at the OneDrive folder.

---

### 3. Atomic state.json

**Concrete pattern:**
```python
# state/store.py
import json, os
from pathlib import Path
from typing import Optional
from datetime import datetime
from pydantic import BaseModel, Field
from platformdirs import user_data_dir

STATE_DIR = Path(user_data_dir("work-journal"))
STATE_PATH = STATE_DIR / "state.json"
SCHEMA_VERSION = 1

class SourceWatermark(BaseModel):
    last_item_timestamp_utc: Optional[datetime] = None
    last_run_status: str = "never"  # ok | failed | never

class RunState(BaseModel):
    schema_version: int = SCHEMA_VERSION
    last_successful_run_utc: Optional[datetime] = None
    notes_to_self_chat_id: Optional[str] = None
    watermarks: dict[str, SourceWatermark] = Field(default_factory=lambda: {
        "graph_mail": SourceWatermark(),
        "graph_calendar": SourceWatermark(),
        "graph_teams": SourceWatermark(),
        "ado_pr": SourceWatermark(),
        "ado_workitems": SourceWatermark(),
        "local_sessions": SourceWatermark(),
    })
    processed_session_ids: list[str] = Field(default_factory=list)  # cap at 500 LRU

def load() -> RunState:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    if not STATE_PATH.exists():
        return RunState()
    raw = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    if raw.get("schema_version") != SCHEMA_VERSION:
        raise StateSchemaMismatch(
            f"state.json schema_version={raw.get('schema_version')} != expected {SCHEMA_VERSION}; "
            "delete state.json and re-run `work-journal bootstrap` if upgrading"
        )
    return RunState.model_validate(raw)  # ValidationError surfaces field paths

def save(state: RunState) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = STATE_PATH.with_name(f"state.json.tmp.{os.getpid()}")
    payload = state.model_dump_json(indent=2)
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(payload)
        f.flush(); os.fsync(f.fileno())
    os.replace(tmp, STATE_PATH)
```

**Gotchas:**
- All datetimes stored as **UTC ISO 8601 with explicit `+00:00`** (pydantic v2 serializes timezone-aware datetimes correctly; ensure all callers pass `datetime.now(timezone.utc)`, never naive `datetime.utcnow()`).
- `processed_session_ids` grows unbounded if not capped — keep last 500 (LRU on append) so the file stays <50KB.
- `state.json` MUST be in `%LOCALAPPDATA%`, NEVER OneDrive (sync conflicts are nasty for a state file). `platformdirs.user_data_dir("work-journal")` gives the right path.
- pydantic v2 `model_dump_json` uses ISO format for datetimes by default — verify in tests, don't assume.
- `StateSchemaMismatch` should be a distinct exception, listed alongside `AuthExpired` in the exceptions module — surfaced via the notify ladder with explicit "delete state.json and re-bootstrap" remediation text.

**Open question for planner:**
- Where exactly do we cap `processed_session_ids` — in the model (validator), in the orchestrator? Suggest: validator with `max_length=500` + LRU trim helper on the model. Phase 2 will need the answer; Phase 1 just establishes the field.

---

### 4. Failure-notify ladder

**Four rungs, each independently invocable, each catching its own exceptions and falling through:**

```python
# notify/ladder.py
def notify_failure(error: BaseException, run_id: str, state) -> None:
    rungs = [
        ("teams", lambda: notify_teams(error, run_id, state)),
        ("onedrive_failure_md", lambda: notify_onedrive_failure_md(error, run_id)),
        ("event_log", lambda: notify_event_log(error, run_id)),
        ("local_log", lambda: log.error("notify_failure", error=str(error), run_id=run_id)),
    ]
    for name, fn in rungs:
        try:
            fn()
            log.info("notify.rung_succeeded", rung=name, run_id=run_id)
            return
        except Exception as inner:
            log.warning("notify.rung_failed", rung=name, error=str(inner), run_id=run_id)
            continue
    # Final rung never raises (it's just a log call); if we get here something is very wrong
```

**Rung 1 — Teams Notes-to-Self via Graph (verified scope: `ChatMessage.Send` for the actual send):**

```python
# notify/teams.py
import httpx
def notify_teams(error, run_id, state) -> None:
    chat_id = state.notes_to_self_chat_id or _resolve_notes_to_self_chat_id(state)
    token = auth.acquire_silent(graph_app, ["Chat.ReadWrite"])  # broader scope already cached from bootstrap
    body = {"body": {"contentType": "text",
                     "content": f"work-journal failure (run {run_id}): {error}\n"
                                f"Action: run `work-journal doctor` then re-bootstrap if needed."}}
    r = httpx.post(
        f"https://graph.microsoft.com/v1.0/chats/{chat_id}/messages",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        json=body, timeout=10.0,
    )
    r.raise_for_status()

def _resolve_notes_to_self_chat_id(state) -> str:
    # Recommendation: at bootstrap, call POST /chats with members=[me] which returns
    # the existing self-chat (idempotent for chatType=oneOnOne with single member).
    # Fallback: GET /me/chats?$filter=chatType eq 'oneOnOne' and pick the one whose
    # only member is current user. Cache result in state.notes_to_self_chat_id.
    ...
```

**Required scope (verified in prior research turn):** `ChatMessage.Send` is least-privilege for the actual `POST /chats/{id}/messages`. Per CONTEXT.md locked decision, bootstrap requests the broader `Chat.ReadWrite` to enable bootstrap-time chat discovery in one consent screen. Both paths work; use `Chat.ReadWrite` (already cached) for the send.

**Rung 2 — OneDrive `FAILURE-*.md`:**
```python
def notify_onedrive_failure_md(error, run_id) -> None:
    onedrive = Path(os.environ["OneDriveCommercial"])
    target = onedrive / "work-journal" / f"FAILURE-{datetime.now().strftime('%Y-%m-%dT%H%M%S')}.md"
    content = f"# work-journal failure\n\nrun_id: {run_id}\n\n```\n{traceback.format_exc()}\n```\n"
    # Use the same atomic-write helper from journal/writer.py
    target.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(target, content)
```

**Rung 3 — Windows Event Log via `eventcreate.exe` (no pywin32 dep):**
```python
def notify_event_log(error, run_id) -> None:
    msg = f"work-journal failure (run {run_id}): {str(error)[:500]}"
    subprocess.run(
        ["eventcreate.exe", "/T", "ERROR", "/ID", "1000",
         "/L", "APPLICATION", "/SO", "WorkJournal", "/D", msg],
        check=True, timeout=10, capture_output=True, encoding="utf-8",
    )
```
**Recommendation:** use `eventcreate.exe` over `logging.handlers.NTEventLogHandler` to avoid the pywin32 dependency. `eventcreate.exe` ships with every Windows install; only constraint is event ID range 1-1000 and message ≤ 16KB. Source `WorkJournal` is auto-registered on first use.

**Rung 4 — Local rotating logfile** — already exists from Subsystem 6's structlog config. This rung is just `log.error("notify_failure", ...)` which writes to the structlog file sink that's already in place.

**Gotchas:**
- Each rung MUST catch its own exceptions internally so the orchestrator's `for` loop continues. Final rung (logfile) is the only one guaranteed not to raise.
- Rung 1 uses `httpx.post(..., timeout=10.0)` — never default timeout (would hang the process).
- Rung 3: `eventcreate.exe` requires elevation only for sources that don't exist yet AND non-Application logs. Application log + auto-source registration works for non-elevated users. Verify on first run.
- The Teams chat-id resolution should happen at **bootstrap time** (interactive, can prompt if it fails) and be cached in `state.notes_to_self_chat_id`; never resolve at notify time on a degraded run — auth might already be the failure.
- Do NOT include the full stack trace in the Teams message body (too long; Teams truncates ugly). Put trace in OneDrive `FAILURE-*.md` (rung 2).

**Open question for planner:**
- Should bootstrap probe rung 3 (Event Log write) and rung 1 (test Teams message) as part of `doctor`? Recommend yes — `doctor` should fire a "test heartbeat" Teams message (with explicit "this is a test" content) on demand via a `--test-notify` flag, so the user can verify the path before relying on it.

---

### 5. CLI surface (CLI-01, CLI-02, NOTIF-03/D-07)

**Concrete pattern (stdlib argparse, per D-01):**
```python
# cli/__init__.py
import argparse, sys
from work_journal import __version__

def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="work-journal")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("bootstrap", help="Interactive Entra device-code flow + validation")

    doctor_p = sub.add_parser("doctor", help="Health report: token cache, OneDrive, Copilot CLI")
    doctor_p.add_argument("--test-notify", action="store_true",
                          help="Fire a test Teams Notes-to-Self message")

    sub.add_parser("heartbeat", help="Weekly staleness check (NOTIF-03)")

    args = p.parse_args(argv)
    setup_logging(interactive=args.cmd in {"bootstrap", "doctor"})
    try:
        if args.cmd == "bootstrap":  return cmd_bootstrap()
        if args.cmd == "doctor":     return cmd_doctor(test_notify=args.test_notify)
        if args.cmd == "heartbeat":  return cmd_heartbeat()
    except AuthExpired as e:
        notify_failure(e, run_id=new_run_id(), state=state.load())
        return 2
    except Exception as e:
        notify_failure(e, run_id=new_run_id(), state=state.load())
        return 1

if __name__ == "__main__":
    sys.exit(main())
```

`pyproject.toml` console script:
```toml
[project.scripts]
work-journal = "work_journal.cli:main"
```

**Gotchas:**
- `argparse` with `required=True` on subparsers needs Python 3.7+ (we're on 3.12, fine).
- Exit codes: 0 ok, 1 generic failure, 2 auth-needs-bootstrap, 3 stale-heartbeat (per D-07 specifics). Document explicitly — Task Scheduler surfaces `Last Run Result` from these.
- Setup logging FIRST, before any state.load() (so load failures get logged).
- `heartbeat` MUST exit non-zero when stale (per CONTEXT specifics) so Task Scheduler reports it as a backup signal.

**Open question for planner:**
- `doctor` exact output format — table? JSON-on-`--json`? Single-line summary + per-check details? Recommend: human-readable lines with ✓/✗ prefix to stdout, JSON on `--json` for scripting.

---

### 6. Logging (OBS-01, OBS-02, D-04, D-05)

**Concrete pattern:**
```python
# obs/logging.py
import logging, logging.handlers, structlog
from pathlib import Path
from platformdirs import user_log_dir

LOG_DIR = Path(user_log_dir("work-journal"))

def setup_logging(interactive: bool = False, run_id: str | None = None) -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_path = LOG_DIR / "work-journal.log"

    file_handler = logging.handlers.TimedRotatingFileHandler(
        log_path, when="midnight", backupCount=14, encoding="utf-8", utc=True,
    )
    file_handler.setFormatter(logging.Formatter("%(message)s"))

    handlers = [file_handler]
    if interactive:
        stream = logging.StreamHandler()
        stream.setFormatter(logging.Formatter("%(message)s"))
        handlers.append(stream)

    logging.basicConfig(level=logging.INFO, handlers=handlers, force=True)

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            # Per-handler: file gets JSON, stdout gets ConsoleRenderer.
            # Simplest approach: route both through JSON on file, separate logger config for stdout.
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.INFO),
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )
    if run_id:
        structlog.contextvars.bind_contextvars(run_id=run_id)
```

**Note on D-04 dual-rendering:** structlog renders once per `configure()` call. To get **JSON on file + key=value on stdout simultaneously**, the cleanest approach is `structlog.stdlib.ProcessorFormatter` with two stdlib handlers each using a different formatter. Implementation detail for the planner:

```python
# Outline: use ProcessorFormatter to swap renderer per handler
file_handler.setFormatter(structlog.stdlib.ProcessorFormatter(
    processor=structlog.processors.JSONRenderer()))
stream.setFormatter(structlog.stdlib.ProcessorFormatter(
    processor=structlog.dev.ConsoleRenderer(colors=False)))
```

**Gotchas:**
- `TimedRotatingFileHandler` with `utc=True` ensures rollover on UTC midnight — predictable across DST shifts.
- `bind_contextvars(run_id=...)` is thread-safe and survives across modules — set once at run start.
- ConsoleRenderer with `colors=True` writes ANSI; in Task Scheduler context (no TTY) this becomes garbage in the log. Default `colors=False` for non-interactive paths.
- Log directory creation can fail if `%LOCALAPPDATA%` is on a roaming profile being mid-sync — wrap in try/except and fall back to `tempfile.gettempdir()` with a warning.

**Open question for planner:**
- Do we want a separate `work-journal-errors.log` (only WARN/ERROR) for fast triage, or is grepping the main log fine? Recommend: skip — keep it simple, structlog's level field is greppable.

---

### 7. Windows Task Scheduler (DEPLOY-01 only — NOT registration)

**Phase 1 scope per CONTEXT.md:** Only `pip install -e .` packaging (DEPLOY-01). The `bootstrap` subcommand does NOT register the scheduled task — that's Phase 5 (DEPLOY-02/03). This subsystem is included only as informational *skeleton* for what Phase 5 will produce, so Phase 1 design doesn't paint Phase 5 into a corner.

**Skeleton Task Scheduler XML (informational — do NOT ship in Phase 1):**
```xml
<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.4" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <Triggers>
    <CalendarTrigger>
      <StartBoundary>2026-05-08T17:30:00</StartBoundary>
      <ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay>
      <Enabled>true</Enabled>
    </CalendarTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>DOMAIN\mihirheda</UserId>
      <LogonType>InteractiveToken</LogonType>  <!-- required for DPAPI -->
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <StartWhenAvailable>true</StartWhenAvailable>   <!-- catch missed triggers -->
    <WakeToRun>true</WakeToRun>                      <!-- DEPLOY-03 -->
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <ExecutionTimeLimit>PT30M</ExecutionTimeLimit>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>C:\Path\To\.venv\Scripts\pythonw.exe</Command>
      <Arguments>-m work_journal run</Arguments>
      <WorkingDirectory>C:\Path\To\work-journal</WorkingDirectory>  <!-- DEPLOY-03 -->
    </Exec>
  </Actions>
</Task>
```

**Gotchas (Phase 5 will need these — flagged here):**
- `LogonType=InteractiveToken` requires the user to be logged in. For a sleeping laptop that wakes for the task, this works. For "user not logged in," DPAPI cache becomes unreadable — there is no clean workaround for this design (Entra refresh tokens encrypted with user DPAPI fundamentally require the user session).
- `pythonw.exe` (not `python.exe`) avoids a console window flashing.
- Task Scheduler's PATH is minimal — give absolute paths to `pythonw.exe` and `WorkingDirectory`.

**Open question for planner:**
- Phase 1 ships only `pip install -e .` + console-script entry point. Confirm the planner does NOT need to write any task XML in Phase 1. (Per CONTEXT.md deferred ideas, this is Phase 5.)

---

## Validation Architecture

Per the project's nyquist_validation default (assumed enabled), every Phase 1 success criterion needs a runnable verification path.

### Test Framework

| Property | Value |
|----------|-------|
| Framework | `pytest` 8.x + `respx` 0.21.x (httpx mocking) |
| Config file | `pyproject.toml` `[tool.pytest.ini_options]` (Wave 0 — does not exist yet) |
| Quick run command | `uv run pytest tests/ -x --ff` |
| Full suite command | `uv run pytest tests/ -v --cov=work_journal` |

### Phase Requirements → Test Map

| SC | Behavior | Test Type | Automated Command |
|----|----------|-----------|-------------------|
| SC1 (AUTH-01..05) | Bootstrap completes; silent refresh both scopes | integration + manual | `pytest tests/auth/test_silent_refresh.py -x` (mocked PCA); manual smoke for actual device flow |
| SC1 | `acquire_token_silent` returning None raises `AuthExpired` | unit | `pytest tests/auth/test_msal_client.py::test_silent_no_account_raises -x` |
| SC1 | `acquire_token_silent` returning error dict raises `AuthExpired` | unit | `pytest tests/auth/test_msal_client.py::test_silent_invalid_grant_raises -x` |
| SC2 (CLI-02) | `doctor` prints health report covering token cache + OneDrive + Copilot CLI | unit + integration | `pytest tests/cli/test_doctor.py -x` (monkeypatch each probe) |
| SC3 (JOUR-01..06) | Atomic append produces `## YYYY-MM-DD` header in correct file | unit | `pytest tests/journal/test_writer.py::test_append_creates_header -x` |
| SC3 | Re-running same date is idempotent (no-op) | unit | `pytest tests/journal/test_writer.py::test_append_idempotent -x` |
| SC3 | Kill mid-write leaves either old or new file, never partial | fault injection (unit) | `pytest tests/journal/test_writer.py::test_atomic_under_simulated_crash -x` (use `monkeypatch` to raise after `f.write` but before `os.replace`; assert original file intact) |
| SC3 | OSError errno 22 mid-read is retried | unit | `pytest tests/journal/test_writer.py::test_handles_filesondemand_errno22 -x` |
| SC4 (NOTIF-01..03) | All four rungs invocable independently | unit | `pytest tests/notify/test_ladder.py -k each_rung -x` |
| SC4 | Rung 1 failure cascades to rung 2 | unit | `pytest tests/notify/test_ladder.py::test_teams_failure_cascades -x` (raise in `notify_teams` mock; assert `notify_onedrive_failure_md` called) |
| SC4 | Final rung (local log) never raises | unit | `pytest tests/notify/test_ladder.py::test_final_rung_silent -x` |
| SC4 | Notes-to-Self chatId cached in state after first resolution | unit | `pytest tests/notify/test_teams.py::test_chat_id_cached -x` |
| SC5 (STATE-01..08) | `state.json` write is atomic (kill-mid-write) | fault injection (unit) | `pytest tests/state/test_store.py::test_atomic_under_crash -x` |
| SC5 | Schema-version mismatch raises `StateSchemaMismatch` | unit | `pytest tests/state/test_store.py::test_bad_schema_version_raises -x` |
| SC5 | All required watermarks default-initialized | unit | `pytest tests/state/test_store.py::test_default_watermarks -x` |
| SC5 | UTC datetimes round-trip cleanly | unit | `pytest tests/state/test_store.py::test_utc_roundtrip -x` |
| SC5 | `processed_session_ids` capped at 500 | unit | `pytest tests/state/test_store.py::test_session_ids_capped -x` |
| OBS-01/02 | Logfile rotates at midnight, keeps 14 backups | unit | `pytest tests/obs/test_logging.py -x` (use `freezegun` or monkeypatch time) |
| Time-window math (STATE-06/07) | DST boundary day partitioning correct | unit | `pytest tests/util/test_timewindow.py -x` |

### Sampling Rate
- **Per task commit:** `uv run pytest tests/ -x --ff` (~5s expected)
- **Per wave merge:** `uv run pytest tests/ -v --cov=work_journal` (full suite + coverage)
- **Phase gate:** Full suite green + coverage ≥80% on `work_journal/{auth,journal,state,notify}` modules before `/gsd-verify-work`

### Wave 0 Gaps
- [ ] `pyproject.toml` — does not exist; create with `[project]`, `[project.scripts]`, `[tool.pytest.ini_options]`, `[tool.ruff]`, dependency pins.
- [ ] `tests/conftest.py` — shared fixtures: `tmp_path`-based `state_dir`, `monkeypatch`-based `frozen_clock`, `respx_mock` for httpx.
- [ ] `tests/auth/test_*.py` — AUTH-01..05 coverage.
- [ ] `tests/journal/test_writer.py` — JOUR-01..06 coverage.
- [ ] `tests/state/test_store.py` — STATE-01..08 coverage.
- [ ] `tests/notify/test_ladder.py` + `test_teams.py` — NOTIF-01..03.
- [ ] `tests/cli/test_*.py` — CLI-01, CLI-02.
- [ ] `tests/obs/test_logging.py` — OBS-01, OBS-02.
- [ ] `tests/util/test_timewindow.py` — STATE-06, STATE-07.
- [ ] Framework install: `uv add --dev pytest respx pytest-cov freezegun`.

---

## Cross-cutting Concerns

### Run-id generation
**Recommendation:** `f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid4().hex[:8]}"` — sortable timestamp prefix + short uuid suffix. Bind to `structlog.contextvars` once at run start; appears on every log line and in every notification. Generated even for `bootstrap`/`doctor` (so all CLI invocations are correlatable).

### Timezone handling
- **Internal/state:** ALWAYS UTC, ALWAYS timezone-aware (`datetime.now(timezone.utc)`). Naive datetimes are a bug.
- **Display only:** local timezone via `zoneinfo.ZoneInfo("America/Los_Angeles")` (or whatever — make it discoverable from system, not hardcoded).
- **Day partitioning:** local-tz boundaries (a 6:30am email belongs to *that day's* journal entry, not the previous UTC day).
- **All TZ logic lives in `util/timewindow.py`** (per STATE-06) — single test target.

### Test seams
- **Clock injection:** all modules accept an optional `now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)` parameter, OR use a `Clock` protocol. Tests inject `freezegun` or a fixed-clock fake.
- **Filesystem injection:** modules accept paths as parameters (don't hardcode `STATE_PATH`). `tmp_path` fixture overrides for tests.
- **Token-acquirer injection:** `notify_teams(..., acquire_token=lambda scopes: "fake-token")` — defer real MSAL to integration tests only.
- **Subprocess injection:** wrap `subprocess.run` calls (eventcreate.exe) behind a thin `_run_event_create(msg)` helper that's monkeypatchable.

### Catch-up window (7-day cap)
**Architecturally:** lives in the *run loop* in `pipeline/orchestrator.py` (Phase 4), NOT in fetchers. Fetchers receive a `DayWindow` and produce items for that window — they don't know whether they're "catching up" or "live." The orchestrator computes `min(now - last_successful_run, timedelta(days=7))` and partitions into days. **In Phase 1**, only the time-window math primitive exists in `util/timewindow.py`; the orchestration loop that *uses* it ships in Phase 4. Phase 1 tests should cover the cap function in isolation.

---

## Open Questions for Planner (RESOLVED)

1. **`CLIENT_ID` / `TENANT_ID` configuration source** — `.env` (CONTEXT lists `python-dotenv` as optional), `pyproject.toml`, or hardcoded in a `config.py`? Recommend `.env` loaded via `python-dotenv` IF present; else stdlib `os.environ` lookup with a clear error from `bootstrap`. **RESOLVED:** stdlib `.env` parser per Plan 01 Task 1-01-01 (no python-dotenv dep).

2. **Per-month vs global file lock** for atomic OneDrive writes — recommend per-month-file `.lock` next to `MM.md`; planner confirms. **RESOLVED:** per-month `.lock` sibling file via msvcrt per Plan 03.

3. **`doctor` exact output format and exit codes** — text + ✓/✗ to stdout? `--json` for machine consumption? Exit 0 if all healthy, exit 1 if any failure? Planner decides. **RESOLVED:** ✓/✗ symbols + `--json` flag + exit 0 healthy / 1 unhealthy per Plan 06.

4. **`processed_session_ids` cap location** — pydantic validator with `max_length=500` + LRU helper, or orchestrator-side trim? Phase 1 needs the field defined; Phase 2 will write to it. **RESOLVED:** pydantic v2 field validator + LRU helper, cap=500 per Plan 04.

5. **Bootstrap probe set finality** — confirmed `GET /me` (Graph) and `GET /_apis/connectionData` (ADO). Anything else? Specifically: should bootstrap *also* resolve+cache the Notes-to-Self chatId so the notify ladder is hot the first time it's needed? **RESOLVED:** `cmd_bootstrap` probes Graph + ADO scopes and pre-resolves Notes-to-Self chatId per Plan 06.

6. **Notes-to-Self resolution method** — recommended path: at bootstrap, `POST /chats` with `chatType=oneOnOne` + `members=[me]` (Graph treats this as idempotent and returns the existing self-chat). Fallback: filter `GET /me/chats?$filter=chatType eq 'oneOnOne'` for single-member chats. Planner confirms which to ship. **RESOLVED:** `POST /chats` with `members: [self]` (idempotent — Graph returns existing if present) per Plan 05.

7. **Confirm Phase 1 ships NO Task Scheduler XML or PowerShell** — only the `pip install -e .` packaging surface (DEPLOY-01). Per CONTEXT.md deferred, registration is Phase 5. Worth re-confirming so the planner doesn't accidentally pull DEPLOY-02/03 in. **RESOLVED:** deferred to Phase 5 (DEPLOY-02/03); DEPLOY-01 satisfied by Plan 01 packaging per VALIDATION.md.

## RESEARCH COMPLETE
