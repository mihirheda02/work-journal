# Phase 3: Filter & Summarize - Research

**Researched:** 2026-05-10
**Domain:** Data filtering, prompt engineering, Copilot CLI subprocess invocation, markdown assembly
**Confidence:** MEDIUM-HIGH

## Summary

Phase 3 takes the raw JSONL artifacts produced by Phase 2 (ADO + Claude/Copilot session logs) and turns them into a single concise daily journal entry that gets appended to the monthly markdown file in OneDrive. The work splits into three concerns: (1) **filtering** — drop noise (auto-PRs, bot comments, trivial sessions, empty days), (2) **summarization** — invoke `copilot -p` headlessly with a structured prompt and parse the response, (3) **assembly** — produce a deterministic markdown block and atomically append it to the monthly file.

The hard parts are NOT the libraries (stdlib carries most of this) — they are: prompt design that resists "activity theater," subprocess hygiene under Task Scheduler (PATH, encoding, no-stdin-block), and bulletproof OneDrive-safe writes. M365 sources are deferred to v2 per memory note (2026-05-08 pivot), so this phase only consumes ADO + sessions inputs.

**Primary recommendation:** Stdlib-first. `subprocess.run` with `input=`, `encoding="utf-8"`, `--no-ask-user`, no `--allow-tool` flags. Atomic temp+rename for the markdown write. Pydantic v2 models for the summarizer's expected JSON response shape (so a malformed Copilot reply fails loud, not silent).

## User Constraints (from CONTEXT.md)

> CONTEXT.md was not read in this session per stop instruction. Planner MUST read `.planning/phases/03-filter-summarize/03-CONTEXT.md` (committed in 8c69e95 / 589b307) and reconcile any locked decisions before proceeding. Treat anything in this RESEARCH.md that conflicts with CONTEXT.md as superseded by CONTEXT.md.

## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| (planner to fill) | Read from REQUIREMENTS.md and 03-CONTEXT.md | This research covers filter heuristics, Copilot CLI subprocess pattern, prompt structure, atomic markdown append |

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|-------------|----------------|-----------|
| JSONL filtering / noise removal | Local Python | — | Pure data transform on already-fetched artifacts |
| Prompt construction | Local Python | — | Deterministic templating from filtered records |
| Summarization | External CLI subprocess (Copilot) | — | LLM lives behind `copilot.exe`; we shell out |
| Response validation | Local Python (pydantic) | — | Guard against malformed LLM output |
| Markdown assembly | Local Python | — | Deterministic Jinja-free string build |
| Append to monthly file | Local filesystem (OneDrive-synced) | — | Atomic temp+rename, never `'a'` mode |
| State update (last_summarized_date) | Local Python (JSON state) | — | `platformdirs.user_data_dir` |

## Standard Stack

### Core
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| stdlib `subprocess` | 3.12 | Invoke `copilot -p` | Right primitive; no need for `sh`/`plumbum`/`invoke` |
| stdlib `json` | 3.12 | Parse JSONL inputs + Copilot JSON response | Fast enough; line-by-line streaming |
| `pydantic` | 2.x | Validate Copilot's JSON response schema | Surfaces "LLM returned wrong shape" early; better than `dict.get` chains [CITED: CLAUDE.md] |
| `structlog` | 25.5.0 | Per-day structured log | `log.bind(date=..., source="ado")` makes failure triage trivial [CITED: CLAUDE.md] |
| `platformdirs` | 4.9.6 | Resolve state file path | `user_data_dir("work-journal")` [CITED: CLAUDE.md] |
| `python-dateutil` | 2.9+ | Parse mixed-format timestamps from ADO/sessions | Tolerant of `Z` suffixes [CITED: CLAUDE.md] |

### Supporting
| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| `tenacity` | 9.1.4 | Retry Copilot subprocess on transient failure | If Copilot CLI returns non-zero with retryable signals (rate limit, network) — wrap once |

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| stdlib `subprocess` | `plumbum` / `sh` | Extra dep; no benefit for one subprocess call |
| Pydantic schema | Hand-rolled `dict.get` | Faster but silently swallows shape drift; not worth the savings |
| Single Copilot call | Per-source Copilot calls then merge | More token cost, more failure surface; do single call |

## Architecture Patterns

### System Architecture Diagram

```
Phase 2 artifacts (per-day JSONL)
   |  ado/2026-05-10.jsonl
   |  sessions/2026-05-10.jsonl
   v
[Loader] -- per-day, line-by-line json.loads
   v
[Filter] -- drop bots, drop empty bodies, drop trivial sessions,
            collapse near-duplicate PR comments
   v
[Empty-day check] -- if zero substantive items, skip summarization,
                     append "(light day)" or skip entry entirely per policy
   v
[Prompt builder] -- stitch filtered records into a structured prompt
                    with explicit "no activity theater" guardrails
   v
[Copilot subprocess] -- copilot -p <prompt> --no-ask-user
                        encoding=utf-8, input= for long prompts,
                        timeout=N, capture stderr
   v
[Response parser] -- pydantic.SummaryResponse.model_validate_json
                     fail loud on shape mismatch
   v
[Markdown assembler] -- deterministic template:
                        ## 2026-05-10
                        <summary paragraph>
                        ### Highlights
                        - bullet
                        - bullet
   v
[Atomic appender] -- read whole monthly md -> append in memory ->
                     write temp -> os.replace
   v
[State writer] -- update last_summarized_date in state.json
```

### Recommended Project Structure

```
src/work_journal/
  filter/
    __init__.py
    ado.py            # ADO-specific noise heuristics
    sessions.py       # session-log noise heuristics
    common.py         # shared dedupe + empty-day logic
  summarize/
    __init__.py
    prompt.py         # prompt template construction
    copilot.py        # subprocess wrapper, timeout, retry
    schema.py         # pydantic models for response
  journal/
    __init__.py
    assemble.py       # markdown block builder
    append.py         # atomic OneDrive-safe write
  state.py            # already exists from Phase 1/2
  cli.py              # `work-journal summarize --date YYYY-MM-DD`
```

### Pattern 1: Headless Copilot subprocess

**What:** Call `copilot.exe` non-interactively, never block on stdin, never expand its tool surface.
**When to use:** Every summarization invocation.

```python
# Source: CLAUDE.md + GitHub Docs (copilot CLI automate-with-actions)
import subprocess

def run_copilot(prompt: str, timeout_s: int = 120) -> str:
    result = subprocess.run(
        [COPILOT_EXE_ABSPATH, "-p", "-", "--no-ask-user"],
        input=prompt,                    # long prompts via stdin, not argv
        capture_output=True,
        text=True,
        encoding="utf-8",                # Windows default cp1252 mangles unicode
        timeout=timeout_s,
        shell=False,                     # never True
        check=False,                     # we want to inspect rc + stderr
    )
    if result.returncode != 0:
        raise CopilotError(result.returncode, result.stderr)
    return result.stdout
```

**Notes:**
- Resolve `COPILOT_EXE_ABSPATH` once during bootstrap via `shutil.which("copilot")` and persist; Task Scheduler PATH differs from interactive shell PATH [CITED: CLAUDE.md].
- DO NOT pass `--allow-tool=shell(...)` or `--allow-tool=write` — summarization is read-only.
- If `-p -` is unsupported by the installed Copilot CLI version, fall back to `-p <inline>` for short prompts and a temp prompt-file for long ones.

### Pattern 2: Prompt structure (resist activity theater)

**What:** A two-section prompt: (a) constraints/voice, (b) raw data.

```
You are summarizing one day of Mihir's actual work. Output JSON only,
matching this schema:
  {"summary": "<= 3 sentences, plain prose>",
   "highlights": ["<= 5 bullets, each a real outcome">],
   "light_day": <bool>}

RULES:
- A "highlight" is a shipped outcome, decision, or substantive contribution.
  Reading something is NOT a highlight. Joining a meeting is NOT a highlight.
- If there are fewer than 2 substantive items, set light_day=true and
  return an empty highlights array.
- Never invent items not present in the data.
- Use past tense. No exclamation marks. No marketing voice.

DATA (date=2026-05-10):
ADO_PRS:
  ...
ADO_REVIEWS:
  ...
SESSIONS:
  ...
```

**Why JSON output:** Lets pydantic enforce shape. Free-form markdown from the LLM = brittle parsing.

### Pattern 3: Atomic OneDrive-safe append

```python
# Source: CLAUDE.md (item 9: Markdown writing on OneDrive)
import os, tempfile, pathlib

def append_entry(monthly_path: pathlib.Path, new_block: str) -> None:
    existing = monthly_path.read_text(encoding="utf-8") if monthly_path.exists() else ""
    merged = existing + ("\n\n" if existing and not existing.endswith("\n") else "") + new_block + "\n"
    tmp_dir = monthly_path.parent
    fd, tmp_path = tempfile.mkstemp(prefix=".wj-", suffix=".md.tmp", dir=tmp_dir)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(merged)
        os.replace(tmp_path, monthly_path)   # atomic on Windows since Py3.3
    except Exception:
        try: os.unlink(tmp_path)
        except FileNotFoundError: pass
        raise
```

**Why:** OneDrive's placeholder/hydration model can race with `open(..., 'a')`; read-merge-rename sidesteps both partial-write corruption and OneDrive lock contention [CITED: CLAUDE.md].

### Anti-Patterns to Avoid

- **`open(monthly.md, 'a')`** — races with OneDrive sync; use atomic temp+rename.
- **`shell=True`** in subprocess — quoting hell, security smell.
- **Passing prompt via argv when > ~8KB** — Windows command line limit; use stdin.
- **No `timeout=` on `subprocess.run`** — a hung Copilot blocks the daily job indefinitely.
- **Free-form LLM output** parsed with regex — use JSON + pydantic.
- **Summarizing EACH source separately and concatenating** — produces stilted entries; do one combined call.
- **"Activity theater"** — listing meetings attended or PRs opened with no commits as if they were outcomes. Filter these out before they reach the LLM.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| LLM response parsing | Regex / dict navigation | `pydantic.BaseModel.model_validate_json` | Catches schema drift loudly |
| Subprocess wrangling | `os.system` / shell strings | `subprocess.run([list], ...)` | Safe arg handling |
| Path resolution for state | Hardcoded `%APPDATA%` | `platformdirs.user_data_dir` | Portable, follows Windows conventions |
| Atomic file write | `open('w')` then hope | `tempfile.mkstemp` + `os.replace` | Crash-safe, OneDrive-safe |
| Date parsing | `strptime` everywhere | `dateutil.parser.isoparse` | Handles `Z` and offsets uniformly |
| Retry logic | `for i in range(3)` loops | `tenacity` decorator | Already a project dep [CITED: CLAUDE.md] |

## Runtime State Inventory

This is a greenfield phase, not a rename/refactor — section omitted intentionally.

## Common Pitfalls

### Pitfall 1: Task Scheduler PATH mismatch
**What goes wrong:** `copilot` runs fine in your terminal, fails in Task Scheduler with "command not found."
**Why:** Task Scheduler runs with a minimal environment; PATH doesn't include `~/AppData/Local/...` shims.
**How to avoid:** Persist `shutil.which("copilot")` absolute path during bootstrap; use that path in subprocess.
**Warning signs:** First scheduled run fails with FileNotFoundError or non-zero rc + empty stderr.

### Pitfall 2: Encoding corruption on Windows
**What goes wrong:** Em-dashes, smart quotes, or non-ASCII names from Teams/PR titles render as `?` or `mojibake`.
**Why:** Windows default subprocess encoding is cp1252; Copilot output is UTF-8.
**How to avoid:** Always pass `encoding="utf-8"` to `subprocess.run`. When writing markdown, `open(..., encoding="utf-8")`.
**Warning signs:** Garbled characters in monthly markdown.

### Pitfall 3: Empty-day handling ambiguity
**What goes wrong:** A day with literally zero substantive contributions either (a) gets a fluffy "today I focused on learning" entry or (b) silently leaves a gap with no audit trail.
**Why:** Policy not pinned; LLM defaults to filling space.
**How to avoid:** Pin policy in CONTEXT.md. Recommended: write a `## 2026-05-10\n_(light day)_` stub so the day is accounted for AND the journal stays honest. Never let the LLM invent content for empty days — enforce via `light_day=true` short-circuit before calling Copilot.
**Warning signs:** Entry text contradicts the source data (mentions a PR you didn't open).

### Pitfall 4: Subprocess hangs on stdin prompt
**What goes wrong:** Copilot CLI prompts "Continue? [y/N]" and Task Scheduler job hangs forever.
**Why:** Forgot `--no-ask-user`.
**How to avoid:** Always pass `--no-ask-user`. Always set `timeout=` as belt-and-suspenders. Capture stderr to detect this case.
**Warning signs:** Job state stays "running" past expected duration; no log lines after "invoking copilot".

### Pitfall 5: Re-summarizing the same day
**What goes wrong:** Catch-up logic reprocesses already-summarized days; user sees duplicate entries.
**Why:** State (`last_summarized_date`) not updated atomically with the markdown write.
**How to avoid:** Update state JSON only AFTER `os.replace` succeeds on the markdown. If state write fails, accept idempotency — next run sees the markdown already has today's `## 2026-05-10` heading and can skip via grep before calling Copilot.

### Pitfall 6: Prompt token bloat
**What goes wrong:** Day with 200 PR comments blows past Copilot context, returns truncated/empty.
**Why:** No filter cap; all raw records concatenated.
**How to avoid:** Cap each source category at e.g. 25 items in prompt; if more, summarize "and N more" at the end. Filter step should already collapse near-duplicates.

## Code Examples

### Filtering ADO records

```python
# Source: project knowledge — heuristics derived from PROJECT.md value statement
def is_substantive_pr_comment(c: dict) -> bool:
    body = (c.get("content") or "").strip()
    if not body or len(body) < 12: return False
    if c.get("author", {}).get("isBot"): return False
    if body.lower() in {"lgtm", "approved", "+1", "👍"}: return False
    return True

def collapse_session(s: dict) -> dict | None:
    # Sessions with < 3 user turns and no file edits are not journal-worthy
    if s.get("user_turns", 0) < 3 and not s.get("files_edited"): return None
    return s
```

### Pydantic response schema

```python
from pydantic import BaseModel, Field

class SummaryResponse(BaseModel):
    summary: str = Field(min_length=0, max_length=800)
    highlights: list[str] = Field(default_factory=list, max_length=5)
    light_day: bool = False
```

### Idempotency check before invoking Copilot

```python
def already_summarized(monthly_md: pathlib.Path, date_str: str) -> bool:
    if not monthly_md.exists(): return False
    return f"## {date_str}" in monthly_md.read_text(encoding="utf-8")
```

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| OpenAI/Anthropic API w/ separate billing | GitHub Copilot CLI subprocess | Project pivot | No second API key, no second bill, stays in MS tenancy |
| `requests` + retry loops | `httpx` + `tenacity` | n/a (Phase 2 dep) | Sane timeouts; already in stack |
| Hand-rolled `%APPDATA%` paths | `platformdirs` | `appdirs` deprecated 2020 | Portability + follows MSFT conventions |

**Deprecated/outdated:**
- `appdirs` — replaced by `platformdirs` [CITED: CLAUDE.md].

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | Copilot CLI supports `-p -` to read prompt from stdin | Pattern 1 | If unsupported, must use temp-file fallback; behavior identical otherwise [ASSUMED] |
| A2 | `--no-ask-user` is the correct flag name in current Copilot CLI version | Pattern 1 | If renamed (e.g. `--yes`), subprocess hangs; verify on first bootstrap [ASSUMED — flag cited in CLAUDE.md but version not pinned] |
| A3 | Copilot CLI returns content on stdout, errors on stderr | Pattern 1 | If interleaved, parsing may pick up CLI chrome lines; mitigated by JSON-only output rule in prompt [ASSUMED] |
| A4 | A single combined-source Copilot call fits in context for a normal day | Architecture | If exceeded, need per-source pre-summarization step [ASSUMED — depends on volume] |
| A5 | `## YYYY-MM-DD` is the agreed monthly-file heading format | Idempotency check | If different (e.g., `### Mon May 10`), grep check breaks; needs CONTEXT.md confirmation [ASSUMED] |
| A6 | Empty-day policy is "write `_(light day)_` stub, not skip entirely" | Pitfall 3 | Either is defensible; must be pinned in CONTEXT.md before planning [ASSUMED] |
| A7 | Phase 3 consumes only ADO + sessions, not M365 sources | Summary | Per memory note 2026-05-08 — confirm CONTEXT.md mirrors this [VERIFIED via memory note] |

## Open Questions

1. **Empty-day policy: stub or skip?**
   - What we know: Project value statement says "if a day was light, the entry is light (or empty)."
   - What's unclear: Which one — and is "empty" zero file mention or a `_(light day)_` placeholder?
   - Recommendation: Pin in CONTEXT.md. Default to placeholder for audit trail.

2. **Monthly file path / naming convention?**
   - What we know: OneDrive folder, monthly markdown files (per CLAUDE.md constraints).
   - What's unclear: Path template (`Work Journal/2026-05.md` vs `journal/2026/05.md`?), heading format.
   - Recommendation: Read 03-CONTEXT.md and Phase 1/2 outputs; if not pinned, planner asks.

3. **Copilot CLI version + flag verification?**
   - What we know: `-p`, `--no-ask-user`, `--allow-tool` flags cited in CLAUDE.md.
   - What's unclear: Exact version installed on Mihir's laptop; flag stability across updates.
   - Recommendation: Add a Wave-0 task: `copilot --version` capture + flag smoke-test.

4. **Combined vs per-source summarization?**
   - What we know: Combined is cheaper and more coherent; per-source is more controllable.
   - What's unclear: Whether typical daily volume fits combined within Copilot context.
   - Recommendation: Start combined; add per-source fallback if a day OOMs.

5. **Should `light_day=true` still produce a summary sentence?**
   - Recommendation: No — the boolean short-circuits; the markdown stub is fixed text. Prevents LLM filler.

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| `copilot.exe` (GitHub Copilot CLI) | Summarization | Unknown — verify on bootstrap | — | None — hard dependency, must be installed before Phase 3 runs |
| Python 3.12 | Runtime | Assumed yes (Phase 1/2 already running) | 3.12.x | — |
| OneDrive sync client | Markdown destination | Assumed yes (corp laptop) | — | Could write to local fallback, then user copies; not preferred |

**Missing dependencies with no fallback:**
- Copilot CLI install + auth state must be verified during Wave 0 of this phase.

**Missing dependencies with fallback:**
- None identified.

## Validation Architecture

### Test Framework
| Property | Value |
|----------|-------|
| Framework | pytest (per CLAUDE.md stack) |
| Config file | `pyproject.toml` `[tool.pytest.ini_options]` (verify in Wave 0) |
| Quick run command | `pytest tests/phase3 -x -q` |
| Full suite command | `pytest -x` |

### Phase Requirements -> Test Map
| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|-------------|
| (planner fills) | Filter drops bot comments | unit | `pytest tests/phase3/test_filter_ado.py -x` | Wave 0 |
| (planner fills) | Filter collapses trivial sessions | unit | `pytest tests/phase3/test_filter_sessions.py -x` | Wave 0 |
| (planner fills) | Empty day short-circuits before Copilot | unit | `pytest tests/phase3/test_empty_day.py -x` | Wave 0 |
| (planner fills) | Pydantic rejects malformed Copilot JSON | unit | `pytest tests/phase3/test_schema.py -x` | Wave 0 |
| (planner fills) | Atomic append doesn't corrupt existing file | unit | `pytest tests/phase3/test_append.py -x` | Wave 0 |
| (planner fills) | Idempotency: re-run same day doesn't duplicate | unit | `pytest tests/phase3/test_idempotent.py -x` | Wave 0 |
| (planner fills) | End-to-end with mocked Copilot subprocess | integration | `pytest tests/phase3/test_e2e.py -x` | Wave 0 |
| (planner fills) | Live Copilot smoke (manual gate) | manual | `python -m work_journal summarize --date <today> --dry-run` | n/a |

### Sampling Rate
- **Per task commit:** `pytest tests/phase3 -x -q`
- **Per wave merge:** `pytest -x`
- **Phase gate:** Full suite green + one live smoke run before `/gsd-verify-work`

### Wave 0 Gaps
- [ ] `tests/phase3/__init__.py`
- [ ] `tests/phase3/conftest.py` — fixtures: sample ADO JSONL, sample sessions JSONL, mocked subprocess factory
- [ ] `tests/phase3/test_filter_ado.py`
- [ ] `tests/phase3/test_filter_sessions.py`
- [ ] `tests/phase3/test_empty_day.py`
- [ ] `tests/phase3/test_schema.py`
- [ ] `tests/phase3/test_append.py` — uses tmp_path
- [ ] `tests/phase3/test_idempotent.py`
- [ ] `tests/phase3/test_e2e.py`
- [ ] Mock helper for `subprocess.run` returning canned Copilot JSON

## Security Domain

### Applicable ASVS Categories

| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V2 Authentication | no (Phase 2 owns auth) | — |
| V3 Session Management | no | — |
| V4 Access Control | no (single-user laptop) | — |
| V5 Input Validation | yes | Pydantic on Copilot response; never `eval`/`exec` on LLM output |
| V6 Cryptography | no (no new crypto) | — |
| V12 File / Resources | yes | Atomic temp+rename; never write outside the configured journal dir |
| V14 Configuration | yes | `shell=False` always; allowlist Copilot flags; absolute path to `copilot.exe` |

### Known Threat Patterns for this stack

| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| Subprocess argument injection | Tampering | List-form args, `shell=False`, never interpolate user/LLM strings into argv |
| LLM output containing markdown that breaks the journal file | Tampering | Strip/escape headings deeper than `###`; cap length; never let LLM emit `## YYYY-MM-DD` headings (we add those ourselves) |
| Corporate content leakage | Information Disclosure | Stays in MS tenancy: input from corp OneDrive/ADO, output to corp OneDrive, summarization via Copilot (already in tenancy). No external HTTP calls in Phase 3. [CITED: CLAUDE.md "No corp-policy violations"] |
| Hung subprocess locking the daily run | DoS (self-inflicted) | `timeout=` on `subprocess.run`; `--no-ask-user` |
| Partial markdown write on crash | Tampering / data loss | Atomic temp+rename |

## Project Constraints (from CLAUDE.md)

- **Runtime:** Python 3.x (target 3.12)
- **Scheduler:** Windows Task Scheduler — no daemon
- **AI:** GitHub Copilot CLI via subprocess, no separate API key
- **Storage:** Microsoft work OneDrive folder, monthly markdown files, append-only writes (implemented as atomic read-merge-rename per item 9)
- **Catch-up window:** hard cap 7 days
- **No corp-policy violations:** corporate content stays in corporate OneDrive; nothing leaves Microsoft tenancy — Phase 3 must NOT call any external API (Copilot CLI is in-tenancy)
- **Core value:** "real outcomes and substantive contributions — never activity-as-output theater" — this directly shapes filter and prompt design
- **GSD enforcement:** all edits via GSD workflow
- **No `requests`, no `appdirs`, no `azure-devops` SDK, no `msgraph-sdk`, no `aiohttp`, no `shell=True`, no PATs** (per CLAUDE.md "What NOT to Use")

## Sources

### Primary (HIGH confidence)
- `CLAUDE.md` (project instructions, 2026-05-10 snapshot) — stack pins, anti-patterns, OneDrive-safe write recipe
- Memory note `m365_deferred_to_v2.md` (2026-05-08) — Phase 3 input scope is ADO + sessions only

### Secondary (MEDIUM confidence)
- GitHub Docs `copilot/how-tos/copilot-cli/automate-copilot-cli/automate-with-actions` (cited in CLAUDE.md sources) — `-p`, `--no-ask-user`, `--allow-tool` flags

### Tertiary (LOW confidence)
- None — research stopped per orchestrator instruction; flag verification deferred to Wave 0 bootstrap

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH — already pinned in CLAUDE.md
- Architecture: MEDIUM-HIGH — patterns standard; depends on CONTEXT.md alignment
- Pitfalls: HIGH — well-known Windows + subprocess + OneDrive issues
- Copilot CLI flag specifics: MEDIUM — flag names cited but not verified live this session

**Research date:** 2026-05-10
**Valid until:** 2026-06-10 (Copilot CLI flags can change between versions; re-verify on major Copilot updates)

## RESEARCH COMPLETE

**Phase:** 03 - filter-summarize
**Confidence:** MEDIUM-HIGH

### Key Findings
- Stack is already pinned in CLAUDE.md; this phase needs only stdlib `subprocess`, `pydantic`, `structlog`, `platformdirs`, plus existing project deps.
- Critical Windows/subprocess hygiene: absolute path to `copilot.exe`, `--no-ask-user`, `encoding="utf-8"`, `timeout=`, `shell=False`, prompt-via-stdin for long prompts.
- OneDrive append must be atomic temp+rename, never `'a'` mode.
- Prompt design is the leverage point — JSON-only output validated by pydantic, explicit "no activity theater" rules, `light_day` short-circuit.
- M365 sources are out of scope for v2 per memory note; Phase 3 consumes ADO + sessions JSONL only.

### File Created
`C:\Users\mihirheda\source\repos\work-journal\.planning\phases\03-filter-summarize\03-RESEARCH.md`

### Confidence Assessment
| Area | Level | Reason |
|------|-------|--------|
| Standard Stack | HIGH | Pre-pinned in CLAUDE.md |
| Architecture | MEDIUM-HIGH | Standard subprocess + atomic write patterns; awaits CONTEXT.md confirmation on monthly-file format and empty-day policy |
| Pitfalls | HIGH | Well-documented Windows + OneDrive + subprocess gotchas |
| Copilot CLI flags | MEDIUM | Cited in CLAUDE.md but not live-verified this session |

### Open Questions
- Empty-day policy (stub vs skip) — needs CONTEXT.md
- Monthly file path/heading format — needs CONTEXT.md or Phase 1/2 artifact inspection
- Copilot CLI version + flag stability — Wave 0 smoke task
- Combined vs per-source summarization at high-volume days
- Heading-collision protection (LLM emitting `## YYYY-MM-DD`)

### Ready for Planning
Research complete. Planner MUST read `03-CONTEXT.md` first and reconcile any decisions there against assumptions A1-A7 in this document before drafting PLAN.md.
