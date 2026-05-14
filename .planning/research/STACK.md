# Stack Research

**Domain:** Personal automated work-journal pipeline (Python 3.x, Windows Task Scheduler, Microsoft 365 Graph + Azure DevOps + GitHub Copilot CLI)
**Researched:** 2026-05-07
**Confidence:** HIGH (versions verified against PyPI 2026-05-07; auth + SDK behavior verified against Microsoft Learn / GitHub repos)

---

## Executive Recommendation

For a single-user, daily, headless Windows pipeline, the right stack is **deliberately minimal** — `msal` + `msal-extensions` for auth, raw `httpx` for both Graph and ADO REST, stdlib `json`/`logging`, `subprocess` for Copilot CLI, and `pip install -e .` for packaging. The "modern Microsoft" SDKs (`msgraph-sdk` and `azure-devops`) are tempting but each carries real downsides for this exact shape of work — see "What NOT to Use" below for the reasoning.

---

## Recommended Stack

### Core Technologies

| Technology | Version | Purpose | Why Recommended |
|------------|---------|---------|-----------------|
| Python | 3.12.x (or 3.13) | Runtime | 3.12 is the de-facto stable target in 2026; 3.13 is fine. Avoid 3.10 or older — `tenacity` 9.1.x requires 3.10+, `msal-extensions` 1.3.x requires 3.9+. |
| `msal` | **1.36.0** (Apr 9, 2026) | Entra device-code flow + silent refresh | The canonical Microsoft auth library. `PublicClientApplication` is exactly the right primitive for a user-delegated headless job that bootstraps once via device code and then refreshes silently. |
| `msal-extensions` | **1.3.1** (Mar 14, 2025) | DPAPI-encrypted token cache on Windows | Provides `PersistedTokenCache` + `build_encrypted_persistence(...)` which uses Windows DPAPI under the user's account. This is the right answer to "where do I store the refresh token on a Windows laptop." |
| `httpx` | **0.28.1** (Dec 6, 2024) | HTTP client for Graph + ADO REST | Modern, typed, `http2` capable, sync + async, sane timeouts, built-in retries via `Transport(retries=...)` for connect-level retries. Better defaults than `requests` and actively maintained. |
| `tenacity` | **9.1.4** (Feb 7, 2026) | Application-level retry (429, 5xx, network) | Decorator-based retry-with-backoff is far cleaner than hand-rolled loops. Pair with `Retry-After` header parsing for Graph throttling. |
| `structlog` | **25.5.0** (Oct 27, 2025) | Structured logging for a daily job | Daily unattended jobs *must* produce machine-greppable logs. `structlog` with a JSON renderer to a rotating file gives you "what failed at 17:31 yesterday" answers in seconds. Plain stdlib `logging` is acceptable but weaker. |
| `platformdirs` | **4.9.6** (Apr 9, 2026) | Resolve `%APPDATA%/work-journal/` correctly | Returns `user_data_dir("work-journal")` and `user_log_dir("work-journal")` — the right Windows paths without hardcoding. Successor to the unmaintained `appdirs`. |
| `tzlocal` | **>=5.2** | Auto-detect Windows IANA timezone name for local-tz day partitioning | Hand-rolling Windows-registry → IANA mapping is brittle (hand-maintained CLDR table that rots when MS adds zones); `tzlocal` is the canonical solution. Per Phase 4 D-05. |
| GitHub Copilot CLI | latest (system-installed) | Summarization engine | Already licensed, no API key. Invoked via `subprocess.run(["copilot", "-p", prompt, "--no-ask-user", ...])`. |

### Supporting Libraries

| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| `python-dateutil` | 2.9+ | Timezone-aware date math + ISO 8601 parsing | Graph and ADO return mixed UTC/Z formats; `dateutil.parser.isoparse` is more forgiving than `datetime.fromisoformat` on `Z` suffixes (3.11+ handles `Z`, but `dateutil` is universally safer). |
| `pydantic` | 2.x | Optional: typed config + state-file schema | If you want `state.json` to validate on load (`last_successful_run`, `version`), Pydantic v2 is worth the dependency. Skip if config stays trivial. |
| `tomli` / stdlib `tomllib` | stdlib (3.11+) | Read project config | Use stdlib `tomllib` for `pyproject.toml`; no extra dependency. |
| `python-dotenv` | 1.x | Load `client_id`, `tenant_id`, `ado_org` from `.env` | Optional — `os.environ` works fine, but `.env` keeps the laptop config out of source control. |

**Explicitly NOT recommended as supporting libs:**
- `ijson` — your JSONL files are line-delimited; `for line in f: json.loads(line)` is already streaming. `ijson` is for parsing one giant JSON document, which is not your case.
- `requests` — see "What NOT to Use."
- `aiohttp` — async buys nothing for a sequential daily job; adds complexity.

### Development Tools

| Tool | Purpose | Notes |
|------|---------|-------|
| `uv` | Package + venv manager | In 2026 `uv` is the ergonomic default for Python tooling — `uv venv`, `uv pip install -e .`, `uv run`. Works fine on Windows. Keep `pip` as a fallback. |
| `ruff` | Linter + formatter | One tool, very fast, replaces black/isort/flake8. Set in `pyproject.toml`. |
| `pytest` | Tests | Standard. Mock `httpx` calls with `respx` if you want recorded fixtures. |
| `mypy` (optional) | Type-check | Worth it once code crosses ~500 lines; not urgent for v0. |

---

## Installation

```bash
# One-time on the laptop
uv venv .venv
.venv\Scripts\activate

# Core (pin in pyproject.toml)
uv pip install \
  "msal>=1.36,<2" \
  "msal-extensions>=1.3,<2" \
  "httpx>=0.28,<0.29" \
  "tenacity>=9.1,<10" \
  "structlog>=25.5,<26" \
  "platformdirs>=4.9,<5" \
  "python-dateutil>=2.9,<3"

# Dev
uv pip install -D pytest respx ruff
```

Then install the project itself:

```bash
uv pip install -e .
```

---

## Answers to the Specific Questions

### 1. MSAL on a headless daily job — `msal` + `msal-extensions`

**Recommendation:** `msal` (the library) + `msal-extensions` (the cache).

- **Not `azure-identity`.** `azure-identity` is excellent for Azure resource access (Key Vault, Storage, ARM) and offers `DeviceCodeCredential`, but it is opinionated toward Azure-resource scenarios and adds a much larger dependency tree (`azure-core`, MSAL underneath, etc.). For a script whose entire auth surface is Graph + ADO, going one layer down to `msal` directly is simpler and more transparent.
- **Pattern:**
  ```python
  from msal import PublicClientApplication
  from msal_extensions import PersistedTokenCache, build_encrypted_persistence
  from platformdirs import user_data_dir
  from pathlib import Path

  cache_path = Path(user_data_dir("work-journal")) / "msal_cache.bin"
  cache_path.parent.mkdir(parents=True, exist_ok=True)
  persistence = build_encrypted_persistence(str(cache_path))   # DPAPI on Windows
  cache = PersistedTokenCache(persistence)

  app = PublicClientApplication(
      client_id=CLIENT_ID,
      authority=f"https://login.microsoftonline.com/{TENANT_ID}",
      token_cache=cache,
  )

  # Try silent first (uses cached refresh token), fall back to device code on first run.
  accounts = app.get_accounts()
  result = app.acquire_token_silent(SCOPES, account=accounts[0]) if accounts else None
  if not result:
      flow = app.initiate_device_flow(scopes=SCOPES)
      print(flow["message"])     # one-time, on bootstrap day
      result = app.acquire_token_by_device_flow(flow)
  ```
- **DPAPI cache** is exactly what `build_encrypted_persistence` does on Windows — encrypts under the current user's profile, so only that Windows user can decrypt. Verified against the official `microsoft-authentication-extensions-for-python` repo.
- **Confidence: HIGH.**

### 2. Microsoft Graph access — raw `httpx`

**Recommendation:** Raw `httpx` against `https://graph.microsoft.com/v1.0/...`.

- `msgraph-sdk` (1.49.0, Nov 2025) is the modern Kiota-generated SDK. It is *huge* (hundreds of generated model classes), pulls in `msgraph-core`, `kiota-*`, and `azure-identity`, and is optimized for typed enterprise apps.
- `msgraph-core` alone gives you a thin `GraphRequestAdapter` over the auth provider but still drags Kiota dependencies.
- For a script that hits maybe 5-8 endpoints (`/me/messages`, `/me/calendarView`, `/me/chats/{id}/messages`, Teams `chatMessage` search), the SDK overhead vastly outweighs the typing benefit. Raw `httpx` with the bearer token from MSAL is ~30 lines and trivially debuggable.
- The Graph endpoints you need (Notes-to-Self chat send, calendar view, sent mail) all have stable v1.0 paths — no need for the SDK to abstract pagination since `@odata.nextLink` is dead simple to follow.
- **Confidence: HIGH.**

### 3. Azure DevOps REST — raw `httpx` (not the `azure-devops` SDK)

**Recommendation:** Raw `httpx` against `https://dev.azure.com/{org}/...` with the Entra token in `Authorization: Bearer ...`.

- The `azure-devops` Python package is at **7.1.0b4 (November 2023)** — a *beta* over 2 years old as of May 2026. That alone is a yellow flag for a tool you want to depend on for years.
- The SDK does technically support OAuth tokens (it imports `OAuthTokenAuthentication` from `msrest`), but `msrest` itself is in maintenance mode (Microsoft is migrating to `azure-core` everywhere). The SDK's documentation and examples almost exclusively show `BasicAuthentication('', PAT)`.
- For Entra tokens, the canonical pattern is dead simple over raw HTTP:
  ```python
  # Acquire Entra token for ADO via MSAL with scope:
  ADO_SCOPE = ["499b84ac-1321-427f-aa17-267ca6975798/.default"]   # ADO resource appId

  headers = {"Authorization": f"Bearer {access_token}", "Accept": "application/json"}
  r = httpx.get(f"https://dev.azure.com/{org}/_apis/git/pullrequests", headers=headers, params={"api-version": "7.1"})
  ```
- The ADO resource AppId `499b84ac-1321-427f-aa17-267ca6975798` is the well-known Microsoft-published value for "Azure DevOps" in the v1 endpoint and is what you put `/.default` on. (Verified pattern; widely documented in MS samples.)
- **Confidence: HIGH** on the recommendation; **MEDIUM** on whether the SDK's OAuth path works cleanly with a fresh Entra v2 token — there are Stack Overflow reports of `msrest` choking on certain token formats. Avoid the dependency.

### 4. JSONL streaming — stdlib `json` line-by-line

**Recommendation:** `for line in f: json.loads(line)` with explicit error handling.

```python
with open(path, "r", encoding="utf-8", errors="replace") as f:
    for line_no, line in enumerate(f, 1):
        line = line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError as e:
            log.warning("malformed jsonl", path=path, line=line_no, error=str(e))
            continue
```

**Traps to flag in your code:**
1. **Encoding.** Claude Code / Copilot CLI session files are UTF-8, but Windows defaults to cp1252 if you don't pass `encoding="utf-8"`. Always set it. `errors="replace"` so one weird emoji doesn't kill the run.
2. **Long lines.** Tool-result entries can be hundreds of KB. `json.loads` handles this fine, but if you're regex-pre-filtering, `re` on a 500KB line is slow — filter on parsed fields instead.
3. **Truncated tail.** A session file currently being written may have a half-line at the end. The `try/except JSONDecodeError` above catches this. Don't `f.read().splitlines()` — stream.
4. **BOM.** Some tools prepend `\ufeff` on first line — `json.loads` will fail. Use `encoding="utf-8-sig"` if you see this in practice.

`ijson` is **not warranted** here: each line is independently a small-to-medium JSON document, not one giant nested structure. Skip it.

**Confidence: HIGH.**

### 5. HTTP client — `httpx` over `requests`

**Recommendation:** `httpx`.

- `requests` is feature-frozen (psf/requests is in maintenance mode — no new features, only security fixes). Last meaningful release was years ago. Still works, but it's the legacy choice.
- `httpx` gives you: typed responses, sane default timeouts (`requests` has none — a hung connection hangs your job forever), HTTP/2 support, `Limits(max_connections=...)`, sync **and** async with the same API, and a `Transport` layer for retries.
- For 429/Retry-After handling on Graph, layer `tenacity` on top:
  ```python
  from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential
  import httpx

  @retry(
      retry=retry_if_exception_type(httpx.HTTPStatusError),
      stop=stop_after_attempt(5),
      wait=wait_exponential(min=1, max=60),
      reraise=True,
  )
  def get_graph(client, url, **kw):
      r = client.get(url, **kw)
      r.raise_for_status()
      return r
  ```
- For Graph throttling specifically, prefer reading `Retry-After` over exponential backoff when the header is present — write a small custom `wait` function for `tenacity`.
- **Confidence: HIGH.**

### 6. Subprocess invocation of `copilot -p` — stdlib `subprocess`

**Recommendation:** `subprocess.run` with explicit args. No wrapper library exists or is needed.

```python
result = subprocess.run(
    ["copilot", "-p", prompt, "--no-ask-user"],
    capture_output=True,
    text=True,
    encoding="utf-8",
    timeout=300,
    check=False,
)
if result.returncode != 0:
    log.error("copilot failed", stderr=result.stderr, returncode=result.returncode)
```

**Flags worth knowing (verified from GitHub Copilot docs):**
- `-p PROMPT` — non-interactive prompt (your bread and butter).
- `--no-ask-user` — **critical for headless** — suppresses interactive confirmation prompts. Without this, the CLI may block waiting on stdin and your Task Scheduler job hangs.
- `--allow-tool='shell(...)'` and `--allow-tool=write` — if you want Copilot to read git history or write files. **For summarization-only, you do NOT want these.** Pass no `--allow-tool` and Copilot stays read-only.
- Pass the prompt on stdin (`stdin=...`) instead of `-p` if it's longer than what Windows allows on the command line (~8KB practical limit). Use `input=prompt_text` on `subprocess.run`.

**Windows traps:**
- `shell=False` (the default) is correct. Never `shell=True` with user-derived content.
- If `copilot.exe` is not on PATH for the Task Scheduler context (Task Scheduler may have a different PATH than your shell), pass the absolute path or set `PATH` in the task definition.
- Set `encoding="utf-8"` — Windows default is cp1252 and Copilot output has Unicode.

**Confidence: HIGH** on `subprocess.run` pattern; **MEDIUM** on the exact CLI flag list — Copilot CLI flags evolve; verify with `copilot --help` on the laptop on bootstrap day.

### 7. Logging — `structlog` (recommended) or stdlib `logging` (acceptable)

**Recommendation:** `structlog` with a JSON renderer to a rotating file in `user_log_dir("work-journal")`.

- For a daily unattended job, the log file *is* your debugger. Three months from now when March 14 looks weird, you want to grep the log and see `event="ado_pr_fetch" status=429 retry_after=12`, not `"got 429, retrying"`.
- `structlog` lets you `log.bind(date="2026-05-07")` once and have every subsequent log line auto-tagged.
- Pipe to `RotatingFileHandler` (one file per week, keep 8). 1-2 MB/day max.
- Stdlib `logging` is fine if you want zero extra deps; you'll just write a bit more boilerplate for structured fields. Either is defensible. `structlog` is the better default.
- **Confidence: HIGH.**

### 8. State persistence — JSON file in `platformdirs.user_data_dir("work-journal")`

**Recommendation:** Single JSON file `state.json` next to the MSAL cache.

```python
from platformdirs import user_data_dir
from pathlib import Path
import json, tempfile, os

state_dir = Path(user_data_dir("work-journal"))
state_dir.mkdir(parents=True, exist_ok=True)
state_path = state_dir / "state.json"

def write_state_atomic(state: dict) -> None:
    # Write to temp + rename for crash safety
    fd, tmp = tempfile.mkstemp(dir=state_dir, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2)
        os.replace(tmp, state_path)   # atomic on Windows + POSIX
    except Exception:
        try: os.unlink(tmp)
        except OSError: pass
        raise
```

**Windows-specific:**
- `platformdirs.user_data_dir("work-journal")` resolves to `C:\Users\<user>\AppData\Local\work-journal\` on Windows — exactly where you want it. **Do not** put state on OneDrive — sync conflicts on a state file are nasty.
- `os.replace` is atomic across drives on Windows (since Python 3.3) — safe for crash recovery.
- No need for SQLite for this volume. JSON is easier to inspect, edit by hand if needed, and small.
- For schema validation, optional `pydantic` `BaseModel` on load.
- **Confidence: HIGH.**

### 9. Markdown writing on OneDrive-synced folders — atomic write, never append

**Recommendation:** Read-modify-write the *whole monthly file* atomically. Do **not** use `open(..., 'a')` on OneDrive paths.

**Why:**
- OneDrive sync watches the file; an open append handle that lingers can race with sync. While Files-On-Demand mostly handles this, `open(..., 'a')` on a hydrating placeholder file can hit `OSError: [Errno 22]` when OneDrive is mid-download.
- For a once-per-day write of a markdown file that's at most a few hundred KB by month-end, read-the-file, append-in-memory, write-via-temp-and-rename is bulletproof and avoids both the placeholder issue and partial-write corruption.

```python
def append_to_monthly(month_path: Path, new_entry: str) -> None:
    # Hydrate placeholder by reading (forces OneDrive to download)
    existing = month_path.read_text(encoding="utf-8") if month_path.exists() else ""
    new_content = existing.rstrip() + "\n\n" + new_entry.strip() + "\n"

    tmp = month_path.with_suffix(month_path.suffix + ".tmp")
    tmp.write_text(new_content, encoding="utf-8", newline="\n")
    os.replace(tmp, month_path)
```

**Concurrent-write safety:** Single-user, single-machine, one task per day — concurrency is not a real concern. The atomic-rename pattern handles the only real risk (crash mid-write).

**File locking (`portalocker`, `msvcrt.locking`):** Not needed for this workload. Skip.

**Confidence: HIGH** on the pattern; **MEDIUM** on the exact OneDrive-placeholder edge case (depends on OneDrive sync state at write time — read-first hydrates).

### 10. Packaging — `pip install -e .` with `pyproject.toml`

**Recommendation:** Editable-install package with a console script entry point. Use `uv` to manage the venv.

```toml
# pyproject.toml
[project]
name = "work-journal"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = [
  "msal>=1.36,<2",
  "msal-extensions>=1.3,<2",
  "httpx>=0.28,<0.29",
  "tenacity>=9.1,<10",
  "structlog>=25.5,<26",
  "platformdirs>=4.9,<5",
  "python-dateutil>=2.9,<3",
]

[project.scripts]
work-journal = "work_journal.cli:main"

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"
```

**Why this over alternatives:**
- **vs single-script:** As soon as you have 3+ files (auth, fetchers, summarizer, state), modules are clearer. The 5-minute investment pays back the first time you want to test one fetcher in isolation.
- **vs `pipx`-installed tool:** `pipx` is for *installable tools* you publish. For a personal repo you edit weekly, `pip install -e .` keeps your edits live.
- **vs `uv tool install`:** Same as pipx — better for published tools.

**Task Scheduler invocation:**
```
Program: C:\Users\<user>\source\repos\work-journal\.venv\Scripts\work-journal.exe
Arguments: run --catch-up
Start in: C:\Users\<user>\source\repos\work-journal
```

This avoids any "which Python" ambiguity — Task Scheduler runs the venv-pinned executable directly.

**Confidence: HIGH.**

---

## Alternatives Considered

| Recommended | Alternative | When to Use Alternative |
|-------------|-------------|-------------------------|
| `msal` + `msal-extensions` | `azure-identity` `DeviceCodeCredential` | If you also need Azure resource access (Key Vault, Storage) — `azure-identity` covers more ground with one credential abstraction. |
| Raw `httpx` for Graph | `msgraph-sdk` | Larger app with 30+ Graph endpoints, dedicated Graph engineer, type-safe models matter. Not worth it for ~8 endpoints. |
| Raw `httpx` for ADO | `azure-devops` Python SDK | If Microsoft ships a stable (non-beta) Entra-token-native SDK in the future. Currently 7.1.0b4 (Nov 2023) — beta, stale, msrest-based. |
| `httpx` | `requests` | Legacy code or you genuinely don't need timeouts/HTTP2/async. Default no in 2026. |
| `structlog` | stdlib `logging` | Allergic to extra deps. Acceptable but more boilerplate per log site. |
| JSON file state | SQLite | If state grows to thousands of rows or you need transactions. Overkill for `last_run + processed_session_ids`. |
| `pip install -e .` | Single-file `script.py` with PEP 723 inline metadata | Truly throwaway script. Yours isn't. |
| `uv` | `pip` + `venv` | If you can't install `uv` for some reason. `pip` works fine, just slower. |

---

## What NOT to Use

| Avoid | Why | Use Instead |
|-------|-----|-------------|
| `requests` | Maintenance mode; no default timeouts (a hung connection blocks your daily job indefinitely); no HTTP/2; no async path. | `httpx` |
| `msgraph-sdk` (for this project) | Hundreds of generated classes, large dependency tree, optimized for typed enterprise apps; provides little value for ~8 endpoints. | Raw `httpx` against `graph.microsoft.com/v1.0` |
| `azure-devops` Python SDK | Last release **7.1.0b4 in Nov 2023** — beta, stale, built on the maintenance-mode `msrest`; OAuth path is undocumented and fragile. | Raw `httpx` against `dev.azure.com/{org}/_apis` with Entra bearer |
| `appdirs` | Unmaintained since 2020; succeeded by `platformdirs`. | `platformdirs` |
| `ijson` | Designed for streaming one giant JSON document. Your files are JSONL — line-by-line `json.loads` is already streaming. | stdlib `json` per line |
| `aiohttp` / asyncio everywhere | Your job is sequential and runs once a day. Async adds complexity with no wall-clock benefit. | Sync `httpx` |
| `portalocker` / file locking | Single-machine, single-user, one task — no concurrent writers exist. | Atomic temp+rename |
| ADO Personal Access Tokens | Rotation pain, security policy headwind, explicitly out of scope per PROJECT.md. | Entra token via MSAL with scope `499b84ac-1321-427f-aa17-267ca6975798/.default` |
| `open(monthly.md, 'a')` on OneDrive folder | Race with OneDrive sync on placeholder/hydration; possible partial writes on crash. | Read whole file → append in memory → atomic temp+rename |
| Hardcoded `%APPDATA%` paths | Breaks if user profile is on a different drive; not portable. | `platformdirs.user_data_dir("work-journal")` |
| `shell=True` in `subprocess` | Quoting hell; security risk if any input is dynamic. | List-form args with `shell=False` (default) |

---

## Stack Patterns by Variant

**If first run (no cached refresh token):**
- Run `work-journal bootstrap` interactively from a terminal
- MSAL prints device code message
- User completes device flow in browser
- Refresh token written to DPAPI-encrypted cache
- Subsequent Task Scheduler runs use silent refresh

**If silent refresh fails (refresh token expired, ~90 days idle, or password change):**
- Catch `MsalUiRequiredError` (or empty result from `acquire_token_silent`)
- Send Teams self-message via Graph (uses last good Graph token, or skip if both expired)
- Log clearly: `event="auth_expired" action_required="run bootstrap manually"`
- Exit non-zero so Task Scheduler "Last Run Result" surfaces it

**If laptop offline at 5:30pm:**
- Task Scheduler "Run as soon as possible after a scheduled start is missed" handles wake-from-sleep retry
- Catch-up logic in app handles multi-day gaps (capped at 7 per PROJECT.md)

**If Copilot CLI not on PATH for Task Scheduler:**
- Resolve `copilot.exe` via `shutil.which("copilot")` *during interactive bootstrap*, persist absolute path in config
- Subsequent runs use the persisted absolute path

---

## Version Compatibility

| Package A | Compatible With | Notes |
|-----------|-----------------|-------|
| `msal 1.36` | `msal-extensions 1.3.1` | `msal-extensions` 1.3.x requires `msal>=1.30`. Compatible. |
| `azure-identity 1.25.3` | `msal>=1.35.1` | Per release notes 2026-03-12 — only matters if you go this route. |
| `msal-extensions 1.3.1` | Python 3.9+ | OK for 3.12. |
| `tenacity 9.1.4` | Python 3.10+ | OK for 3.12. |
| `httpx 0.28.1` | Python 3.9+ | OK for 3.12. |
| `structlog 25.5.0` | Python 3.9+ | OK for 3.12. |
| `platformdirs 4.9.6` | Python 3.9+ | OK for 3.12. |
| `msgraph-sdk 1.49.0` | requires `azure-identity`, `kiota-*` | Not used — listed for the record. |

---

## Sources

- PyPI `msal` — version 1.36.0, released 2026-04-09 (HIGH)
- PyPI `msal-extensions` — version 1.3.1, released 2025-03-14 (HIGH)
- PyPI `azure-identity` — version 1.25.3, released 2026-03-12 (HIGH)
- PyPI `msgraph-sdk` — version 1.49.0, released 2025-11-19 (HIGH)
- PyPI `msgraph-core` — version 1.3.8, released 2025-09-11 (HIGH)
- PyPI `azure-devops` — version 7.1.0b4 (BETA), released 2023-11-20 — staleness verified (HIGH)
- PyPI `httpx` — version 0.28.1, released 2024-12-06 (HIGH)
- PyPI `structlog` — version 25.5.0, released 2025-10-27 (HIGH)
- PyPI `tenacity` — version 9.1.4, released 2026-02-07 (HIGH)
- PyPI `platformdirs` — version 4.9.6, released 2026-04-09 (HIGH)
- GitHub `AzureAD/microsoft-authentication-extensions-for-python` — DPAPI on Windows, `PersistedTokenCache`, `build_encrypted_persistence` (HIGH)
- Microsoft Learn `azure/devops/integrate/get-started/authentication/entra` (updated 2026-04-22) — Entra ID is preferred over PATs; OAuth user-delegation pattern is right for desktop/headless apps (HIGH)
- GitHub `microsoft/azure-devops-python-api` — confirmed `OAuthTokenAuthentication` import exists but examples + docs lead with `BasicAuthentication(PAT)`; SDK is at 7.1.0b4 beta from Nov 2023 (MEDIUM on OAuth path quality, HIGH on staleness)
- GitHub Docs `copilot/how-tos/copilot-cli/automate-copilot-cli/automate-with-actions` — `-p`, `--no-ask-user`, `--allow-tool` flags verified (HIGH)
- ADO Entra resource AppId `499b84ac-1321-427f-aa17-267ca6975798` — Microsoft well-known (MEDIUM — widely used in MS samples; verify on first bootstrap)

---
*Stack research for: Personal automated work-journal pipeline (Python on Windows + M365 Graph + ADO + Copilot CLI)*
*Researched: 2026-05-07*
