# Phase 3: filter-summarize - Pattern Map

**Mapped:** 2026-05-10
**Files analyzed:** 13 new + 2 modified
**Analogs found:** 11 / 13 (2 brand-new patterns: subprocess wrapper + prompt-template loader)

## File Classification

| New/Modified File | Role | Data Flow | Closest Analog | Match Quality |
|-------------------|------|-----------|----------------|---------------|
| `src/work_journal/filter/__init__.py` | package marker | n/a | `src/work_journal/sources/__init__.py` | exact |
| `src/work_journal/filter/inclusion.py` | filter (pure) | transform | `src/work_journal/sources/harvest.py` | role-match (pure dict-in/dict-out) |
| `src/work_journal/filter/prompts/daily_v1.txt` | prompt template (data) | file-read | none — brand new | NO ANALOG |
| `src/work_journal/summarize/__init__.py` | package marker | n/a | `src/work_journal/sources/__init__.py` | exact |
| `src/work_journal/summarize/copilot.py` | subprocess wrapper | request-response (subprocess) | `src/work_journal/sources/_http.py` (retry), `src/work_journal/cli/doctor.py::_check_copilot_cli` (which) | partial — NO subprocess analog yet |
| `src/work_journal/summarize/prompt.py` | template loader + builder | file-read + transform | `src/work_journal/config.py::load_dotenv_if_present` (file read), `src/work_journal/cli/fetch.py::_to_jsonable` (digest serialization) | role-match |
| `src/work_journal/summarize/validate.py` | validator (pure) | transform | `src/work_journal/sources/ado.py::_build_pr_review_item` (drop-with-reason loop) | role-match |
| `src/work_journal/summarize/render.py` | renderer (pure) | transform | `src/work_journal/journal/writer.py::_splice` (markdown assembly) | partial |
| `src/work_journal/cli/dry_run.py` | CLI subcommand | request-response | `src/work_journal/cli/fetch.py` | exact |
| `src/work_journal/cli/__init__.py` | CLI composition root | n/a (modified) | itself (add subparser) | exact |
| `src/work_journal/exceptions.py` | model (modified) | n/a | itself (`SummarizerUnavailable` already declared) | exact |
| `tests/phase3/__init__.py` | test marker | n/a | `tests/sources/__init__.py` | exact |
| `tests/phase3/conftest.py` | test fixtures | n/a | `tests/sources/conftest.py` | exact |
| `tests/phase3/test_inclusion.py` | unit test | n/a | `tests/sources/test_claude.py` | exact |
| `tests/phase3/test_copilot_subprocess.py` | unit test (subprocess mock) | n/a | none in repo (introduce monkeypatch on `subprocess.run`) | role-match |
| `tests/phase3/test_validate.py` | unit test | n/a | `tests/sources/test_claude.py` | exact |
| `tests/phase3/test_render.py` | unit test | n/a | `tests/test_journal.py` | role-match |
| `tests/phase3/test_dry_run_cli.py` | CLI integration test | n/a | `tests/sources/test_fetch_cli.py` | exact |

## Pattern Assignments

### `src/work_journal/filter/inclusion.py` (pure filter)

**Analog:** `src/work_journal/sources/ado.py` (drop-with-reason accumulator) and `src/work_journal/sources/harvest.py` (per-source dict iteration shape).

**Imports pattern** — mirror sources modules (`src/work_journal/sources/ado.py:52-75`):
```python
from __future__ import annotations

from work_journal.obs import get_logger
from work_journal.sources.base import ActivityItem, FetchResult, FetchStats

log = get_logger(__name__)
```

**Drop-with-reason accumulator** (copy from `src/work_journal/sources/ado.py:370-374` and `src/work_journal/sources/claude.py:219-221`):
```python
if vote == NO_VOTE:
    dropped["no_vote"] = dropped.get("no_vote", 0) + 1
    log.info("ado.pr_review.dropped", pr_id=pr_id, reason="no_vote")
    return None
```
Phase 3 event namespace per CONTEXT D-13 / Code Insights: `event="filter.drop"`, `source="..."`, `kind="..."`, `reason="..."`.

**Per-source iteration over harvest output** (copy shape from `src/work_journal/sources/harvest.py:49-70`):
```python
results: dict[str, FetchResult] = {}
for name, src in sources.items():
    log.info("harvest.source.start", source=name)
    try:
        result = src.fetch(window)
    except Exception as exc:
        ...
    results[name] = result
return results
```
Phase 3 equivalent: `for source_name, result in harvest_results.items():` then per-item filter, building a new `FetchResult` per source with updated `kept_count` and merged `dropped_breakdown` (the source's own drops + Layer-1 drops).

**`FetchStats` rebuild pattern** (copy from `src/work_journal/sources/ado.py:210-221`):
```python
raw_count = len(items) + sum(dropped.values())
return FetchResult(
    items=items,
    stats=FetchStats(
        source_name=self.name,
        raw_count=raw_count,
        kept_count=len(items),
        dropped_breakdown=dropped,
        fetch_status="ok",
        error=None,
    ),
)
```
Note: `ActivityItem` is `@dataclass(frozen=True)` (`src/work_journal/sources/base.py:42`). Phase 3 MUST NOT mutate items — filter is keep-or-drop only.

**Coding-session D-01 floor** (new logic; payload shape per `src/work_journal/sources/claude.py:242-251`):
```python
# D-01: drop if prompt_count < 3 AND files_modified is empty AND commands_run is empty
p = item.payload
if (
    item.kind == "coding_session"
    and p.get("prompt_count", 0) < 3
    and not p.get("files_modified")
    and not p.get("commands_run")
):
    _bump(dropped, "session_below_substantive_floor")
    continue
```

---

### `src/work_journal/summarize/copilot.py` (subprocess wrapper)

**Analog:** *No existing subprocess in the codebase.* Closest stylistic precedents:
- `src/work_journal/cli/doctor.py:56-60` — `shutil.which("copilot")` resolution.
- `src/work_journal/sources/_http.py` — `get_with_retry`/timeout discipline (style for the timeout argument).
- `src/work_journal/exceptions.py:37-43` — `SummarizerUnavailable(WorkJournalError)` already declared, including docstring "Copilot CLI subprocess invocation failed (not on PATH, timeout, non-zero exit). Used by Phase 3 — declared here for stable import path." → reuse as-is.

**`shutil.which` PATH resolution** (copy from `src/work_journal/cli/doctor.py:56-60`):
```python
def _check_copilot_cli() -> str:
    path = shutil.which("copilot")
    if not path:
        raise RuntimeError("`copilot` not on PATH (install GitHub Copilot CLI)")
    return f"found: {path}"
```
Phase 3 raises `SummarizerUnavailable` instead of `RuntimeError`; persist absolute path at module load (Pitfall #1).

**Subprocess invocation** (copy from RESEARCH.md Pattern 1, lines 130-145; no in-repo analog):
```python
result = subprocess.run(
    [COPILOT_EXE_ABSPATH, "-p", "-", "--no-ask-user"],
    input=prompt,
    capture_output=True,
    text=True,
    encoding="utf-8",
    timeout=timeout_s,
    shell=False,
    check=False,
    stdin=subprocess.DEVNULL if not prompt else None,  # CONTEXT Claude's Discretion
    env={**os.environ, "NO_COLOR": "1", "TERM": "dumb"},  # Pitfall #8
)
if result.returncode != 0:
    raise SummarizerUnavailable(f"copilot rc={result.returncode}: {result.stderr[:500]}")
return result.stdout
```

**Structured logging conventions** (copy from `src/work_journal/sources/ado.py:193-198`):
```python
log.error(
    "ado.fetch_failed",
    error=str(exc),
    error_type=type(exc).__name__,
)
```
Phase 3 events per CONTEXT Code Insights: `summarize.subprocess.start`, `summarize.subprocess.end`, `summarize.parse.fail`.

---

### `src/work_journal/summarize/prompt.py` (template load + digest builder)

**Analog:** `src/work_journal/config.py::load_dotenv_if_present` (file read with explicit utf-8) + `src/work_journal/cli/fetch.py::_to_jsonable` (digest serialization).

**File read** (copy from `src/work_journal/config.py:42-43`):
```python
if target.exists():
    for raw in target.read_text(encoding="utf-8").splitlines():
```
Phase 3: `Path(__file__).parent / "prompts" / "daily_v1.txt"` — package-relative resource.

**Digest JSON serialization** (copy from `src/work_journal/cli/fetch.py:60-81`):
```python
def _to_jsonable(obj: Any) -> Any:
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, ActivityItem):
        return {
            "kind": obj.kind,
            "source": obj.source,
            "occurred_at": obj.occurred_at.isoformat(),
            "payload": _to_jsonable(obj.payload),
        }
    ...
```
Phase 3 reuses (or imports) this helper to render the LLM-facing JSON digest. Citation tokens (D-10 `[PR <id>]`, `[WI <id>]`, `[session: <project_path>]`) must be present as literal strings in this digest so the post-validator's substring check (D-11) succeeds.

---

### `src/work_journal/summarize/validate.py` (post-validator, pure)

**Analog:** `src/work_journal/sources/ado.py::_build_pr_review_item` (drop-with-reason scan).

**JSON-fence extraction** (no in-repo analog; planner-defined per CONTEXT Claude's Discretion):
```python
# Prefer LAST fenced ```json block in stdout (banners come first; output last)
import re
_FENCE_RE = re.compile(r"```json\s*\n(.+?)\n```", re.DOTALL)
matches = _FENCE_RE.findall(stdout)
if not matches:
    raise PromptOutputInvalid("no fenced json block found")
payload = json.loads(matches[-1])
```

**Citation substring validation** (D-11 — new logic, drop-with-log style copied from `src/work_journal/sources/ado.py:425-427`):
```python
for bullet in payload.get("bullets", []):
    citation = bullet.get("citation", "")
    if not citation or citation not in digest_text:
        dropped["no_citation"] = dropped.get("no_citation", 0) + 1
        log.info("validate.drop_bullet", reason="no_citation", citation=citation)
        continue
    kept.append(bullet)
```

**Word-cap warn (D-12 soft cap)** — same `log.warning` shape as `src/work_journal/sources/claude.py:122`:
```python
log.warning("claude.file_too_large", path=str(path), size=stat.st_size)
```
Phase 3: `log.warning("validate.bullet_over_cap", words=n, citation=...)` — warn, do not drop.

---

### `src/work_journal/summarize/render.py` (markdown renderer, pure)

**Analog:** `src/work_journal/journal/writer.py::_splice` for assembly style.

**String assembly pattern** (copy shape from `src/work_journal/journal/writer.py:48-54`):
```python
def _splice(existing: str, header_line: str, body: str) -> str:
    out = existing
    if out and not out.endswith("\n"):
        out += "\n"
    out += f"\n{header_line}\n\n{body.rstrip()}\n"
    return out
```
Phase 3 produces only the BODY (no `## YYYY-MM-DD` header — `journal/writer.append_day` adds that). Per CONTEXT D-09 the body shape is:
```markdown
_ADO: 2 authored, 4 reviewed → 3 substantive | Sessions: 5 → 2 substantive_

- Merged refactor of auth/az_token error paths [PR 12345]
- ...
```

**Empty-day deterministic marker** (D-14, planner adds — no analog needed):
```python
if kept_total == 0:
    return f"{status_line}\n_(no substantive activity)_"
```

---

### `src/work_journal/cli/dry_run.py` (CLI subcommand)

**Analog:** `src/work_journal/cli/fetch.py` — exact same shape (subcommand handler invoked from `cli/__init__.py::main`).

**Module docstring + exit code conventions** (copy from `src/work_journal/cli/fetch.py:1-19`):
```python
"""`work-journal dry-run --date YYYY-MM-DD` — render-only journal preview (CLI-04).

Exit codes:
  0  pipeline ok (even if kept_count=0 — light day is valid per ROADMAP SC1)
  1  pipeline failed (Layer-1 error, summarizer failed, validator rejected all)
  2  AuthExpired (handled by cli/__init__.py top-level routing)
"""
```

**Window parsing helpers** — IMPORT and reuse from `cli/fetch.py:36-57`:
```python
from work_journal.cli.fetch import _parse_date_window, _parse_iso_window
```
(Or extract to `cli/_window.py` if planner prefers.)

**Subcommand handler signature** (copy from `src/work_journal/cli/fetch.py:84-93`):
```python
def cmd_dry_run(
    run_id: str,
    *,
    date_str: str,
    tz_arg: str | None = None,
) -> int:
    env = load_dotenv_if_present()
    try:
        cfg = Config.from_env(env=env)
    except ConfigError as e:
        print(f"ERROR: config -- {e}")
        return 1
    ...
```

**Argparse subparser registration** (copy from `src/work_journal/cli/__init__.py:73-99`):
```python
f = sub.add_parser("fetch", help="Run a single source for a given date (debug)")
f.add_argument("source", choices=("ado", "claude", "copilot"), ...)
f.add_argument("--date", help="YYYY-MM-DD -- fetch the local-tz calendar day")
f.add_argument("--tz", help="IANA timezone for --date ...")
f.add_argument("--json", action="store_true", help="Emit machine-parseable JSON")
```
Phase 3 dry-run subparser: `--date YYYY-MM-DD` (required), optional `--tz`. (Per CONTEXT Claude's Discretion `--out FILE` is optional; planner picks.)

**Dispatch in `main()`** (copy from `src/work_journal/cli/__init__.py:145-156`):
```python
if args.cmd == "fetch":
    from work_journal.cli.fetch import cmd_fetch
    return cmd_fetch(
        run_id=run_id,
        source_name=args.source,
        date_str=args.date,
        ...
    )
```

---

### `tests/phase3/conftest.py` & `tests/phase3/test_dry_run_cli.py`

**Analog:** `tests/sources/conftest.py` and `tests/sources/test_fetch_cli.py`.

**Fixture style** (copy from `tests/sources/conftest.py:14-28`):
```python
@pytest.fixture
def frozen_window():
    start = dt.datetime(2026, 5, 8, 0, 0, tzinfo=timezone.utc)
    end = dt.datetime(2026, 5, 9, 0, 0, tzinfo=timezone.utc)
    return (start, end)
```

**CLI test pattern with monkeypatched build_source** (copy from `tests/sources/test_fetch_cli.py:21-45, 66-92`):
```python
@dataclass
class _StubSource:
    name: str
    result: FetchResult
    def fetch(self, window):
        return self.result

def test_..._exits_zero(tmp_path, monkeypatch):
    from work_journal.cli import main
    from work_journal.cli import fetch as fetch_mod
    _set_min_env(monkeypatch, tmp_path)
    monkeypatch.setattr(fetch_mod, "build_source", lambda name, cfg: _StubSource(...))
    rc = main(["fetch", "claude", "--date", "2026-05-08"])
    assert rc == 0
```
Phase 3 dry-run test: monkeypatch `summarize.copilot.run_copilot` to return canned JSON-in-fence stdout; assert rendered markdown on stdout.

**Subprocess mock** (no in-repo analog) — introduce:
```python
def fake_run(*args, **kwargs):
    return subprocess.CompletedProcess(
        args=args[0], returncode=0,
        stdout='```json\n{"prompt_version":"1","bullets":[...]}\n```\n',
        stderr="",
    )
monkeypatch.setattr("work_journal.summarize.copilot.subprocess.run", fake_run)
```

---

### `src/work_journal/exceptions.py` (modified)

**No change needed** — `SummarizerUnavailable(WorkJournalError)` already declared at lines 37-43 with the right docstring. Planner may add `PromptOutputInvalid(WorkJournalError)` for the post-validator's "no fenced JSON" / "schema mismatch" failure mode (CONTEXT Code Insights). Pattern (copy from `src/work_journal/exceptions.py:37-43`):
```python
class SummarizerUnavailable(WorkJournalError):
    """Copilot CLI subprocess invocation failed (not on PATH, timeout, non-zero exit).

    Remediation: verify `copilot --version` works in user shell.
    Used by Phase 3 — declared here for stable import path.
    """
```

---

## Shared Patterns

### Structured logging — namespaced events
**Source:** `src/work_journal/obs/logging.py` (configures structlog) + `src/work_journal/sources/ado.py:264, 314, 372` (event naming).
**Apply to:** every Phase 3 module.
```python
log = get_logger(__name__)
log.info("filter.drop", source="ado", kind="pr_review", reason="words_below_threshold", count=1)
log.info("summarize.subprocess.start", abs_path=COPILOT_EXE_ABSPATH, prompt_bytes=len(prompt))
log.error("summarize.fetch_failed", error=str(exc), error_type=type(exc).__name__)
```
Conventions:
- Event name = `<module>.<event>` lowercase dotted.
- Include `error_type=type(exc).__name__` on errors.
- Never log raw prompt body or LLM stdout (T-02-06-03 mitigation already established in `cli/fetch.py:19`).

### Frozen-dataclass safety
**Source:** `src/work_journal/sources/base.py:42-53`
**Apply to:** `filter/inclusion.py`. `ActivityItem` is `@dataclass(frozen=True)` per D-07. Filter is keep-or-drop only — never mutate `payload` or rebuild items with edited fields.

### `FetchResult` shape preservation
**Source:** `src/work_journal/sources/base.py:66-77` and `src/work_journal/sources/ado.py:210-221`.
**Apply to:** `filter/inclusion.py` output. Layer-1 returns `dict[source_name, FetchResult]` matching `harvest_all`'s shape so the Phase 4 orchestrator pipes harvest → filter without re-shaping.

### CLI exit-code policy
**Source:** `src/work_journal/cli/__init__.py:18-21` + `src/work_journal/cli/fetch.py:11-19, 197`.
**Apply to:** `cli/dry_run.py`.
- 0 = pipeline ok (even kept=0 light day per ROADMAP SC1)
- 1 = generic failure
- 2 = AuthExpired (raised; routed by `cli/__init__.py:157-164`)

### UTF-8 everywhere
**Source:** `src/work_journal/cli/__init__.py:107-113` (stdout/stderr reconfigure) + `src/work_journal/journal/writer.py:36, 83`.
**Apply to:** `summarize/copilot.py` (`encoding="utf-8"` on subprocess.run), `summarize/prompt.py` (`read_text(encoding="utf-8")`), all rendered output.

### Test isolation: `tmp_state_dir` and `_set_min_env`
**Source:** `tests/conftest.py:11-24` (redirect platformdirs) + `tests/sources/test_fetch_cli.py:47-50` (min env).
**Apply to:** every Phase 3 test that loads config or writes logs.

## No Analog Found

| File | Role | Data Flow | Reason |
|------|------|-----------|--------|
| `src/work_journal/summarize/copilot.py` | subprocess wrapper | request-response (subprocess) | No `subprocess.run` exists anywhere in `src/`. Closest precedents are `shutil.which` in `doctor.py` and tenacity-style retry in `sources/_http.py`. Use RESEARCH.md Pattern 1 verbatim, mapping errors to existing `SummarizerUnavailable`. |
| `src/work_journal/filter/prompts/daily_v1.txt` | prompt template (text data) | n/a | No packaged text resources exist yet. Planner must add `[tool.setuptools.package-data]` (or hatch equivalent) to `pyproject.toml` so the file ships in the wheel — verify how the project's build backend is configured before writing. |

## Metadata

**Analog search scope:** `src/work_journal/{sources,journal,cli,obs,notify,exceptions,config}.py`, `tests/{conftest.py,sources/}`.
**Files scanned:** 14 source files + 4 test files.
**Pattern extraction date:** 2026-05-10
**Build backend confirmation gap:** `pyproject.toml` not opened in this pass — planner should grep `[build-system]` and `[tool.*]` to confirm the package-data incantation for the prompt `.txt` resource.
