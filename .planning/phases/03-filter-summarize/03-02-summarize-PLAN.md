---
phase: 03-filter-summarize
plan: 02
type: execute
wave: 2
depends_on: [01]
files_modified:
  - src/work_journal/summarize/__init__.py
  - src/work_journal/summarize/copilot.py
  - src/work_journal/summarize/prompt.py
  - src/work_journal/summarize/prompts/daily_v1.txt
  - src/work_journal/summarize/post_validate.py
  - src/work_journal/summarize/render.py
  - src/work_journal/exceptions.py
  - tests/phase3/test_copilot_subprocess.py
  - tests/phase3/test_prompt.py
  - tests/phase3/test_post_validate.py
  - tests/phase3/test_render.py
autonomous: true
requirements: [FILT-02, FILT-03, FILT-04, SUMM-01, SUMM-02, SUMM-03]
must_haves:
  truths:
    - "Copilot CLI subprocess runs with absolute path (shutil.which), --no-ask-user, encoding=utf-8, NO_COLOR=1, TERM=dumb, stdin via input= or DEVNULL, hard timeout, shell=False"
    - "Prompt file (daily_v1.txt) embeds prompt_version 'daily_v1', forbidden-phrase list (D-13), 25-word soft cap, citation grammar [PR <id>] / [WI <id>] / [session: <path>]"
    - "Post-validator extracts LAST fenced ```json block, parses, drops bullets where citation is empty OR not a literal substring of the input digest (D-11)"
    - "Render assembles status header (FilterReport.status_line) + bullets; empty-day path renders deterministic '_(no substantive activity)_' marker without invoking Copilot (D-14, D-15)"
    - "ANSI escape codes stripped from Copilot stdout before JSON-fence extraction; SummarizerUnavailable raised on subprocess non-zero/timeout/missing PATH"
  artifacts:
    - path: "src/work_journal/summarize/copilot.py"
      provides: "run_copilot(prompt: str, *, timeout_s: int = 180) -> str"
      min_lines: 60
    - path: "src/work_journal/summarize/prompt.py"
      provides: "build_prompt(filter_report) -> tuple[str, str]  # returns (prompt_text, digest_text)"
      min_lines: 40
    - path: "src/work_journal/summarize/prompts/daily_v1.txt"
      provides: "Versioned prompt template (D-07)"
      min_lines: 30
      contains: "daily_v1"
    - path: "src/work_journal/summarize/post_validate.py"
      provides: "validate_output(stdout: str, digest_text: str) -> ValidationResult"
      min_lines: 40
    - path: "src/work_journal/summarize/render.py"
      provides: "render_body(filter_report, validation_result) -> str  (markdown body, no ## header)"
      min_lines: 30
  key_links:
    - from: "src/work_journal/summarize/copilot.py"
      to: "shutil.which('copilot')"
      via: "module-level resolution at import (Pitfall #1)"
      pattern: "shutil\\.which\\([\"']copilot"
    - from: "src/work_journal/summarize/copilot.py"
      to: "subprocess.run with shell=False"
      via: "argv list-form invocation"
      pattern: "subprocess\\.run\\("
    - from: "src/work_journal/summarize/post_validate.py"
      to: "Citation substring check against digest_text"
      via: "if citation not in digest_text: drop"
      pattern: "not in digest_text"
---

<objective>
Build Layer-2 summarization stack: hardened Copilot CLI subprocess, versioned prompt loader + digest builder, fenced-JSON post-validator with citation substring check, and markdown renderer. Empty-day short-circuits before Copilot is invoked. Reuses Plan 01's `FilterReport`.

Purpose: This is the integrity gate. Citation grammar + post-validation prevents the "activity-theater" failure mode that the project's Core Value names explicitly. Subprocess hardening prevents Task Scheduler hangs (Pitfall #4) and encoding corruption (Pitfall #2).

Output: `src/work_journal/summarize/{__init__.py, copilot.py, prompt.py, prompts/daily_v1.txt, post_validate.py, render.py}` plus exception class and 4 test modules.
</objective>

<execution_context>
@$HOME/.claude/get-shit-done/workflows/execute-plan.md
@$HOME/.claude/get-shit-done/templates/summary.md
</execution_context>

<context>
@.planning/phases/03-filter-summarize/03-CONTEXT.md
@.planning/phases/03-filter-summarize/03-PATTERNS.md
@.planning/phases/03-filter-summarize/03-RESEARCH.md
@src/work_journal/exceptions.py
@src/work_journal/cli/doctor.py
@src/work_journal/cli/fetch.py
@src/work_journal/sources/base.py
@src/work_journal/filter/report.py
@src/work_journal/obs/__init__.py
</context>

<interfaces>
From Plan 01:
- `from work_journal.filter.report import FilterReport`
- `FilterReport.per_source: dict[str, FetchResult]`, `.kept_total`, `.is_empty_day`, `.status_line()`

From `work_journal.exceptions`:
- `SummarizerUnavailable(WorkJournalError)` — already declared at exceptions.py:37-43; reuse.
- ADD: `PromptOutputInvalid(WorkJournalError)` — for missing JSON fence / schema mismatch / parse error.

From `work_journal.cli.fetch`:
- `_to_jsonable(obj)` — reuse (or import) for digest serialization.

From stdlib:
- `subprocess.run`, `subprocess.DEVNULL`, `subprocess.CompletedProcess`, `subprocess.TimeoutExpired`
- `shutil.which`
- `re` for ANSI strip and JSON fence extraction
- `json` for parsing

Citation tokens emitted into digest by `build_prompt` (so post-validator substring check works):
- ADO PR: `[PR <pr_id>]`
- ADO Work Item: `[WI <work_item_id>]`
- coding_session: `[session: <project_path>]`
</interfaces>

<tasks>

<task type="auto" tdd="true">
  <name>Task 1: Prompt template + builder + digest serialization</name>
  <read_first>
    - .planning/phases/03-filter-summarize/03-CONTEXT.md (D-05, D-07, D-08, D-10, D-12, D-13 — prompt contract)
    - src/work_journal/cli/fetch.py lines 60-81 (_to_jsonable analog)
    - src/work_journal/config.py lines 30-50 (file read with encoding='utf-8')
  </read_first>
  <behavior>
    - `build_prompt(filter_report) -> tuple[str, str]` returns `(prompt_text, digest_text)`
    - `prompt_text` contains: prompt template body (loaded from daily_v1.txt) + a JSON-serialized digest section
    - `digest_text` is the JSON serialization of every kept ActivityItem with citation tokens woven in (`[PR 123]`, `[WI 456]`, `[session: foo/bar]`) so the post-validator's substring check (D-11) succeeds
    - The forbidden-phrase list and prompt_version "daily_v1" are present as literal strings in prompt_text
    - Test: prompt loads, contains "daily_v1", contains "collaborated", "leveraged", contains every kept item's citation token in digest_text
  </behavior>
  <files>src/work_journal/summarize/__init__.py, src/work_journal/summarize/prompt.py, src/work_journal/summarize/prompts/daily_v1.txt, tests/phase3/test_prompt.py</files>
  <action>
Create `src/work_journal/summarize/__init__.py` — empty package marker.

Create `src/work_journal/summarize/prompts/daily_v1.txt` (plain text, UTF-8, version anchor at top — exact content):

```
prompt_version: daily_v1

You are summarizing one day of Mihir's actual work for his personal work journal.
Your output must be a SINGLE fenced JSON block matching this schema and NOTHING else
of substance:

```json
{
  "prompt_version": "daily_v1",
  "bullets": [
    {"text": "<= 25-word past-tense bullet", "citation": "[PR 12345]", "source_kind": "pr_authored"}
  ]
}
```

RULES (failure to follow drops the bullet from the journal):

1. EVERY bullet MUST end with a citation token copied verbatim from the DATA section.
   Allowed forms: [PR <id>] | [WI <id>] | [session: <project_path>].
   Invented IDs are dropped silently by post-validation.

2. source_kind MUST be one of: pr_authored | pr_review | work_item | coding_session.

3. Soft cap 25 words per bullet. Past tense. No exclamation marks. No marketing voice.

4. NEVER use these vague-collaboration phrases:
   collaborated, collaborated cross-functionally, cross-functional, drove alignment,
   aligned with, partnered with, stakeholder, leveraged, facilitated, unblocked,
   spearheaded, orchestrated, championed, evangelized.

5. For coding_session bullets, PRESERVE the user's intent wording verbatim where it
   captures intent — do not paraphrase the project_path or the intent string.

6. Sessions without a same-day PR are still substantive — surface them honestly
   with the [session: ...] citation; do not pretend they shipped.

7. Order bullets by importance, not by source.

DATA:
```

Create `src/work_journal/summarize/prompt.py`:

```python
"""Prompt template loader + digest builder (D-05, D-07, D-10).

Citation tokens woven into digest_text so post-validator substring check (D-11) works.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from work_journal.cli.fetch import _to_jsonable
from work_journal.filter.report import FilterReport
from work_journal.sources.base import ActivityItem

PROMPT_VERSION = "daily_v1"
_PROMPT_PATH = Path(__file__).parent / "prompts" / "daily_v1.txt"


def _load_template() -> str:
    return _PROMPT_PATH.read_text(encoding="utf-8")


def _citation_for(item: ActivityItem) -> str:
    p = item.payload
    if item.kind == "pr_authored" or item.kind == "pr_review":
        return f"[PR {p.get('pr_id', 'unknown')}]"
    if item.kind == "work_item":
        return f"[WI {p.get('work_item_id', 'unknown')}]"
    if item.kind == "coding_session":
        return f"[session: {p.get('project_path', 'unknown')}]"
    return f"[{item.kind}]"


def _digest_entry(item: ActivityItem) -> dict[str, Any]:
    return {
        "kind": item.kind,
        "source": item.source,
        "occurred_at": item.occurred_at.isoformat(),
        "citation": _citation_for(item),
        "payload": _to_jsonable(item.payload),
    }


def build_prompt(filter_report: FilterReport) -> tuple[str, str]:
    """Return (prompt_text, digest_text). digest_text is also embedded in prompt_text."""
    template = _load_template()
    digest_obj = {
        "date_kept_count": filter_report.kept_total,
        "by_source": {
            name: [_digest_entry(it) for it in result.items]
            for name, result in filter_report.per_source.items()
        },
    }
    digest_text = json.dumps(digest_obj, indent=2, ensure_ascii=False)
    prompt_text = template + "\n" + digest_text + "\n"
    return prompt_text, digest_text
```

Create `tests/phase3/test_prompt.py`:
- `test_prompt_template_loads` — `_load_template()` returns non-empty string containing "daily_v1"
- `test_prompt_contains_forbidden_phrases_list` — assert `"collaborated"` and `"leveraged"` in prompt template
- `test_prompt_contains_citation_grammar` — assert `"[PR <id>]"` and `"[WI <id>]"` and `"[session:"` in template
- `test_build_prompt_includes_pr_citation_in_digest` — FilterReport with one pr_authored (pr_id=12345); `digest_text` contains `"[PR 12345]"`
- `test_build_prompt_includes_session_citation` — FilterReport with one coding_session (project_path="work-journal"); `digest_text` contains `"[session: work-journal]"`
- `test_build_prompt_includes_work_item_citation` — work_item with work_item_id=999 -> `"[WI 999]"` in digest
- `test_build_prompt_returns_tuple` — assert isinstance of (str, str)
  </action>
  <verify>
    <automated>python -m pytest tests/phase3/test_prompt.py -x -q</automated>
  </verify>
  <acceptance_criteria>
    - `grep -q 'daily_v1' src/work_journal/summarize/prompts/daily_v1.txt`
    - `grep -q 'collaborated' src/work_journal/summarize/prompts/daily_v1.txt`
    - `grep -q 'leveraged' src/work_journal/summarize/prompts/daily_v1.txt`
    - `grep -q '\[PR <id>\]' src/work_journal/summarize/prompts/daily_v1.txt`
    - `grep -q 'def build_prompt' src/work_journal/summarize/prompt.py`
    - `grep -q 'PROMPT_VERSION = "daily_v1"' src/work_journal/summarize/prompt.py`
    - `python -m pytest tests/phase3/test_prompt.py -x -q` exits 0 with 7 tests passing
  </acceptance_criteria>
  <done>Prompt loader + builder produce well-formed prompt+digest with all required citation tokens; tests pass.</done>
</task>

<task type="auto" tdd="true">
  <name>Task 2: Hardened Copilot CLI subprocess wrapper (SUMM-01)</name>
  <read_first>
    - src/work_journal/cli/doctor.py lines 50-65 (shutil.which precedent)
    - src/work_journal/exceptions.py (SummarizerUnavailable already declared)
    - .planning/phases/03-filter-summarize/03-CONTEXT.md (Claude's Discretion — flag set)
    - .planning/phases/03-filter-summarize/03-RESEARCH.md Pattern 1 (subprocess invocation)
  </read_first>
  <behavior>
    - `run_copilot(prompt: str, *, timeout_s: int = 180) -> str` returns stdout (ANSI-stripped) on success
    - Resolves absolute path to `copilot` exe via `shutil.which("copilot")` once at call (not module import — easier to mock); raises `SummarizerUnavailable("copilot not on PATH")` if missing
    - Invokes via `subprocess.run([abs_path, "-p", "-", "--no-ask-user"], input=prompt, capture_output=True, text=True, encoding="utf-8", timeout=timeout_s, shell=False, check=False, env={**os.environ, "NO_COLOR": "1", "TERM": "dumb", "PYTHONIOENCODING": "utf-8"})`
    - On non-zero rc: raise `SummarizerUnavailable(f"copilot rc={rc}: {stderr[:500]}")`
    - On `subprocess.TimeoutExpired`: raise `SummarizerUnavailable(f"copilot timed out after {timeout_s}s")`
    - On `FileNotFoundError`: raise `SummarizerUnavailable`
    - ANSI escape codes stripped from stdout before return: `re.sub(r"\x1b\[[0-9;]*[a-zA-Z]", "", stdout)`
    - Logs `summarize.subprocess.start` with `abs_path`, `prompt_bytes=len(prompt)`, `timeout_s`; logs `summarize.subprocess.end` with `rc`, `stdout_bytes`, `stderr_bytes` — never log prompt body or stdout body
    - Add `PromptOutputInvalid(WorkJournalError)` to `exceptions.py` (used by Task 3)
  </behavior>
  <files>src/work_journal/summarize/copilot.py, src/work_journal/exceptions.py, tests/phase3/test_copilot_subprocess.py</files>
  <action>
Edit `src/work_journal/exceptions.py` to ADD (after `SummarizerUnavailable`):

```python
class PromptOutputInvalid(WorkJournalError):
    """Copilot CLI returned output that failed parse / schema / citation validation.

    Remediation: inspect logs for `summarize.parse.fail` event; check prompt template
    version drift. Raised when no fenced JSON block is found, JSON parse fails, or
    schema mismatch (missing 'bullets' key, etc.).
    """
```

Create `src/work_journal/summarize/copilot.py`:

```python
"""Hardened Copilot CLI subprocess wrapper (SUMM-01, Pitfall #1, #2, #4).

Flag set (CONTEXT Claude's Discretion + RESEARCH.md Pattern 1):
- absolute path via shutil.which (Task Scheduler PATH differs from shell)
- -p - to read prompt from stdin (avoid Windows ~8KB argv limit)
- --no-ask-user to suppress interactive confirmation
- encoding=utf-8 (Windows default cp1252 mangles unicode)
- env: NO_COLOR=1, TERM=dumb, PYTHONIOENCODING=utf-8 (suppress banner ANSI)
- timeout=180s default (bounded; raise SummarizerUnavailable on hang)
- shell=False (always)

Errors mapped to SummarizerUnavailable so the failure-notify ladder routes uniformly.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess

from work_journal.exceptions import SummarizerUnavailable
from work_journal.obs import get_logger

log = get_logger(__name__)

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[a-zA-Z]")


def _strip_ansi(s: str) -> str:
    return _ANSI_RE.sub("", s)


def _resolve_copilot() -> str:
    abs_path = shutil.which("copilot")
    if not abs_path:
        raise SummarizerUnavailable(
            "copilot CLI not found on PATH. Install GitHub Copilot CLI and re-run "
            "`work-journal doctor` to confirm availability."
        )
    return abs_path


def run_copilot(prompt: str, *, timeout_s: int = 180) -> str:
    abs_path = _resolve_copilot()
    log.info(
        "summarize.subprocess.start",
        abs_path=abs_path,
        prompt_bytes=len(prompt),
        timeout_s=timeout_s,
    )
    env = {
        **os.environ,
        "NO_COLOR": "1",
        "TERM": "dumb",
        "PYTHONIOENCODING": "utf-8",
    }
    try:
        result = subprocess.run(
            [abs_path, "-p", "-", "--no-ask-user"],
            input=prompt,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=timeout_s,
            shell=False,
            check=False,
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        log.error(
            "summarize.subprocess.timeout",
            abs_path=abs_path,
            timeout_s=timeout_s,
            error_type=type(exc).__name__,
        )
        raise SummarizerUnavailable(
            f"copilot timed out after {timeout_s}s"
        ) from exc
    except FileNotFoundError as exc:
        raise SummarizerUnavailable(
            f"copilot exe disappeared after which: {abs_path}"
        ) from exc

    log.info(
        "summarize.subprocess.end",
        rc=result.returncode,
        stdout_bytes=len(result.stdout or ""),
        stderr_bytes=len(result.stderr or ""),
    )

    if result.returncode != 0:
        raise SummarizerUnavailable(
            f"copilot rc={result.returncode}: {(result.stderr or '')[:500]}"
        )

    return _strip_ansi(result.stdout or "")
```

Create `tests/phase3/test_copilot_subprocess.py`:
- `test_missing_copilot_raises_summarizer_unavailable` — monkeypatch `shutil.which` to return None; assert `pytest.raises(SummarizerUnavailable)` with message containing "PATH"
- `test_subprocess_invocation_uses_correct_argv` — monkeypatch `shutil.which` to return `"/fake/copilot"`; monkeypatch `subprocess.run` capturing `args` kwarg; call `run_copilot("test prompt")`; assert argv == `["/fake/copilot", "-p", "-", "--no-ask-user"]`, `shell=False`, `encoding="utf-8"`, `timeout=180`, env contains `NO_COLOR=1` and `TERM=dumb`
- `test_subprocess_passes_prompt_via_stdin` — monkeypatch as above; assert `input="test prompt"` in captured kwargs
- `test_nonzero_rc_raises` — fake_run returns CompletedProcess(rc=1, stderr="bad token"); assert `SummarizerUnavailable` with "rc=1" and "bad token" in message
- `test_timeout_raises` — fake_run raises `subprocess.TimeoutExpired(cmd="copilot", timeout=180)`; assert `SummarizerUnavailable` with "timed out"
- `test_ansi_stripped_from_stdout` — fake_run returns stdout `"\x1b[31mhello\x1b[0m world"`; assert `run_copilot(...) == "hello world"`
- `test_success_returns_stripped_stdout` — fake_run returns stdout `"```json\n{\"bullets\":[]}\n```"`; assert returned string equals input (no ANSI to strip)

Use a helper in test:
```python
def _patch_copilot(monkeypatch, *, which="/fake/copilot", run_result=None, run_exc=None):
    from work_journal.summarize import copilot as mod
    monkeypatch.setattr(mod.shutil, "which", lambda name: which)
    captured = {}
    def fake_run(*args, **kwargs):
        captured["args"] = args[0]
        captured["kwargs"] = kwargs
        if run_exc:
            raise run_exc
        return run_result
    monkeypatch.setattr(mod.subprocess, "run", fake_run)
    return captured
```
  </action>
  <verify>
    <automated>python -m pytest tests/phase3/test_copilot_subprocess.py -x -q</automated>
  </verify>
  <acceptance_criteria>
    - `grep -q 'class PromptOutputInvalid' src/work_journal/exceptions.py`
    - `grep -q 'shutil.which("copilot")' src/work_journal/summarize/copilot.py`
    - `grep -q '"--no-ask-user"' src/work_journal/summarize/copilot.py`
    - `grep -q 'shell=False' src/work_journal/summarize/copilot.py`
    - `grep -q 'encoding="utf-8"' src/work_journal/summarize/copilot.py`
    - `grep -q '"NO_COLOR": "1"' src/work_journal/summarize/copilot.py`
    - `grep -q '"TERM": "dumb"' src/work_journal/summarize/copilot.py`
    - `grep -q 'timeout=timeout_s' src/work_journal/summarize/copilot.py`
    - `grep -q 'TimeoutExpired' src/work_journal/summarize/copilot.py`
    - `grep -v '^#\|^\s*#' src/work_journal/summarize/copilot.py | grep -c 'shell=True'` returns 0
    - `python -m pytest tests/phase3/test_copilot_subprocess.py -x -q` exits 0 with 7 tests passing
  </acceptance_criteria>
  <done>run_copilot is hardened per all SUMM-01 controls; 7 unit tests pass; PromptOutputInvalid exception added.</done>
</task>

<task type="auto" tdd="true">
  <name>Task 3: Post-validator (fenced JSON extract + citation substring check)</name>
  <read_first>
    - .planning/phases/03-filter-summarize/03-CONTEXT.md (D-05, D-11, D-12 — fence parsing, citation substring, soft cap)
    - .planning/phases/03-filter-summarize/03-PATTERNS.md lines 180-210 (validate.py analog)
    - src/work_journal/sources/ado.py lines 365-380 (drop-with-reason scan style)
  </read_first>
  <behavior>
    - `validate_output(stdout: str, digest_text: str) -> ValidationResult` returns `ValidationResult(bullets=[...], dropped={"no_citation":N, "schema_mismatch":N}, prompt_version=str|None)`
    - Extracts the LAST fenced ```json block from stdout via regex `r"```json\s*\n(.+?)\n```"` with `re.DOTALL`
    - If no fence found OR JSON parse fails OR top-level not a dict OR no "bullets" key: raises `PromptOutputInvalid` with reason
    - For each bullet in `payload["bullets"]`: drop iff `bullet.get("citation","")` is empty OR `citation not in digest_text`; log `validate.drop_bullet` with `reason="no_citation"` (citation field omitted from log to avoid leaking content)
    - Bullets exceeding 25 words emit `log.warning("validate.bullet_over_cap", words=N)` but are NOT dropped (D-12 soft cap)
    - `prompt_version` from payload preserved on result (caller may compare to expected)
  </behavior>
  <files>src/work_journal/summarize/post_validate.py, tests/phase3/test_post_validate.py</files>
  <action>
Create `src/work_journal/summarize/post_validate.py`:

```python
"""Post-validation of Copilot CLI output (D-05, D-11, D-12).

- Extract LAST fenced ```json block (banners come first; output last).
- Citation substring check against the digest fed to the LLM (anti-hallucination).
- 25-word soft cap (warn-only; do NOT drop).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from work_journal.exceptions import PromptOutputInvalid
from work_journal.obs import get_logger

log = get_logger(__name__)

_FENCE_RE = re.compile(r"```json\s*\n(.+?)\n```", re.DOTALL)
_WORD_CAP = 25


@dataclass(frozen=True)
class ValidationResult:
    bullets: list[dict]
    dropped: dict[str, int] = field(default_factory=dict)
    prompt_version: str | None = None


def _bump(d: dict[str, int], k: str) -> None:
    d[k] = d.get(k, 0) + 1


def validate_output(stdout: str, digest_text: str) -> ValidationResult:
    matches = _FENCE_RE.findall(stdout)
    if not matches:
        log.error("summarize.parse.fail", reason="no_fenced_json")
        raise PromptOutputInvalid("no fenced ```json block found in copilot stdout")

    raw = matches[-1]
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        log.error("summarize.parse.fail", reason="json_decode_error", error=str(exc))
        raise PromptOutputInvalid(f"json decode failed: {exc}") from exc

    if not isinstance(payload, dict) or "bullets" not in payload:
        log.error("summarize.parse.fail", reason="schema_mismatch")
        raise PromptOutputInvalid("payload missing 'bullets' key or not a dict")

    bullets_in = payload.get("bullets", [])
    if not isinstance(bullets_in, list):
        raise PromptOutputInvalid("'bullets' is not a list")

    kept: list[dict] = []
    dropped: dict[str, int] = {}

    for bullet in bullets_in:
        if not isinstance(bullet, dict):
            _bump(dropped, "schema_mismatch")
            log.info("validate.drop_bullet", reason="schema_mismatch")
            continue
        citation = bullet.get("citation", "")
        if not citation or citation not in digest_text:
            _bump(dropped, "no_citation")
            log.info("validate.drop_bullet", reason="no_citation")
            continue
        text = bullet.get("text", "")
        word_count = len(text.split())
        if word_count > _WORD_CAP:
            log.warning("validate.bullet_over_cap", words=word_count)
        kept.append(bullet)

    return ValidationResult(
        bullets=kept,
        dropped=dropped,
        prompt_version=payload.get("prompt_version"),
    )
```

Create `tests/phase3/test_post_validate.py`:
- `test_no_fence_raises_prompt_output_invalid` — stdout="just banner text"; assert `pytest.raises(PromptOutputInvalid)` with "no fenced"
- `test_invalid_json_raises` — stdout has fence but contents `"{not json"`; assert `PromptOutputInvalid` with "json decode"
- `test_missing_bullets_key_raises` — fenced `{"prompt_version":"daily_v1"}` (no bullets); assert `PromptOutputInvalid` with "bullets"
- `test_picks_last_fence` — stdout has TWO fenced json blocks; second is `{"prompt_version":"daily_v1","bullets":[{"text":"x","citation":"[PR 1]"}]}`; digest contains `"[PR 1]"`; assert returned bullets has 1 entry from the LAST fence
- `test_drops_bullet_without_citation` — bullet `{"text":"x","citation":""}`; digest is anything; assert dropped["no_citation"]==1 and bullets empty
- `test_drops_bullet_with_hallucinated_citation` — bullet citation="[PR 99999]"; digest does NOT contain "99999"; assert dropped["no_citation"]==1
- `test_keeps_bullet_with_valid_citation` — bullet citation="[PR 12345]"; digest contains "[PR 12345]"; assert kept count==1
- `test_over_25_words_warns_but_keeps` — bullet text=30 words, valid citation; assert returned bullets has the bullet; no drop (use caplog to assert warning emitted is OK but optional)
- `test_prompt_version_preserved` — payload has `prompt_version="daily_v1"`; result.prompt_version == "daily_v1"
- `test_non_dict_bullet_dropped_as_schema_mismatch` — bullets=[{"text":"a","citation":"[PR 1]"}, "not a dict"]; digest has "[PR 1]"; assert kept=1, dropped["schema_mismatch"]==1
  </action>
  <verify>
    <automated>python -m pytest tests/phase3/test_post_validate.py -x -q</automated>
  </verify>
  <acceptance_criteria>
    - `grep -q 'def validate_output' src/work_journal/summarize/post_validate.py`
    - `grep -q 'matches\[-1\]' src/work_journal/summarize/post_validate.py`  # last-fence rule
    - `grep -q 'not in digest_text' src/work_journal/summarize/post_validate.py`
    - `grep -q '_WORD_CAP = 25' src/work_journal/summarize/post_validate.py`
    - `python -m pytest tests/phase3/test_post_validate.py -x -q` exits 0 with 10 tests passing
  </acceptance_criteria>
  <done>Post-validator extracts last fence, drops bullets without verifiable citations, soft-caps at 25 words; 10 tests pass.</done>
</task>

<task type="auto" tdd="true">
  <name>Task 4: Markdown renderer (status header + bullets + empty-day marker)</name>
  <read_first>
    - .planning/phases/03-filter-summarize/03-CONTEXT.md (D-09, D-14 — body shape)
    - src/work_journal/journal/writer.py lines 40-60 (_splice analog — but Phase 3 only renders BODY, no ## header)
    - src/work_journal/filter/report.py (status_line method from Plan 01)
  </read_first>
  <behavior>
    - `render_body(filter_report: FilterReport, validation_result: ValidationResult | None) -> str` returns the markdown BODY (no `## YYYY-MM-DD` header — Phase 4 writer prepends that)
    - Empty-day path: when `filter_report.is_empty_day` OR `validation_result is None`: returns `f"{filter_report.status_line()}\n_(no substantive activity)_"` (D-14)
    - Non-empty path: returns `f"{filter_report.status_line()}\n\n{bullets_block}"` where bullets_block is `"\n".join(f"- {b['text']} {b['citation']}" for b in validation_result.bullets)` — bullet text and citation rendered with single space separator
    - When non-empty filter_report but validation_result.bullets is empty: render status header + `_(no substantive activity after validation)_`
  </behavior>
  <files>src/work_journal/summarize/render.py, tests/phase3/test_render.py</files>
  <action>
Create `src/work_journal/summarize/render.py`:

```python
"""Markdown renderer (D-09 layout, D-14 empty-day marker).

Returns BODY only. Phase 4 writer prepends `## YYYY-MM-DD` header.
"""
from __future__ import annotations

from work_journal.filter.report import FilterReport
from work_journal.summarize.post_validate import ValidationResult


def render_body(
    filter_report: FilterReport,
    validation_result: ValidationResult | None,
) -> str:
    status = filter_report.status_line()
    # Empty day (FILT-05): Copilot was skipped, validation_result is None
    if filter_report.is_empty_day or validation_result is None:
        return f"{status}\n_(no substantive activity)_"
    bullets = validation_result.bullets
    if not bullets:
        return f"{status}\n_(no substantive activity after validation)_"
    bullet_lines = "\n".join(
        f"- {b.get('text', '').rstrip()} {b.get('citation', '')}".rstrip()
        for b in bullets
    )
    return f"{status}\n\n{bullet_lines}"
```

Create `tests/phase3/test_render.py`:
- `test_empty_day_renders_marker` — empty FilterReport ({}); validation_result=None; assert output contains "_(no substantive activity)_" and contains status_line ("ADO" and "Sessions")
- `test_status_header_present_in_non_empty` (-k header) — non-empty FilterReport, validation_result with 1 bullet; first line of output is `_ADO: ...` italic status; assert `output.split("\n")[0].startswith("_")` and contains "→"
- `test_bullets_rendered_with_dash_prefix` — validation_result has bullets `[{"text":"Merged x","citation":"[PR 1]"}]`; assert `"- Merged x [PR 1]"` substring in output
- `test_multiple_bullets_separated_by_newlines` — 3 bullets; assert output has 3 lines starting with `"- "`
- `test_validation_dropped_all_renders_post_validation_marker` — non-empty FilterReport but validation_result.bullets is []; assert `"_(no substantive activity after validation)_"` in output
- `test_no_double_header_emitted` — output never contains `"##"` (Phase 4 owns the date header)
  </action>
  <verify>
    <automated>python -m pytest tests/phase3/test_render.py -x -q</automated>
  </verify>
  <acceptance_criteria>
    - `grep -q 'def render_body' src/work_journal/summarize/render.py`
    - `grep -q 'no substantive activity' src/work_journal/summarize/render.py`
    - `grep -v '^#\|^\s*"""' src/work_journal/summarize/render.py | grep -c '"## "' ` returns 0  # never emits ## header
    - `python -m pytest tests/phase3/test_render.py -x -q` exits 0 with 6 tests passing
    - `python -m pytest tests/phase3 -x -q` (full Plan 01+02 suite) passes
  </acceptance_criteria>
  <done>render_body produces D-09-shaped markdown body, handles all three cases (empty-day, validated-bullets, post-validation-empty); 6 tests pass.</done>
</task>

</tasks>

<threat_model>
## Trust Boundaries

| Boundary | Description |
|----------|-------------|
| Plan 01 FilterReport → prompt builder | ActivityItem payload contents flow into the prompt text sent to Copilot CLI subprocess. Source-bounded data (already validated upstream); no user-typed input crosses here. |
| prompt_text → Copilot CLI subprocess (stdin) | Prompt is data on stdin (input=), never argv. shell=False. Only flags are static literals (`-p`, `-`, `--no-ask-user`). |
| Copilot CLI stdout → post-validator → renderer | LLM output is untrusted text; post-validator parses ONLY a fenced JSON block; renderer string-formats validated bullets without HTML/markdown injection risk (output goes to stdout/markdown file, not HTML). |

## STRIDE Threat Register

| Threat ID | Category | Component | Disposition | Mitigation Plan |
|-----------|----------|-----------|-------------|-----------------|
| T-3-02-01 | Tampering | Subprocess argument injection | mitigate | Argv list-form `[abs_path, "-p", "-", "--no-ask-user"]` — all literals. `shell=False` always. Prompt body passed via `input=` (stdin), never interpolated into argv. |
| T-3-02-02 | Denial of Service | Hung Copilot CLI subprocess (Pitfall #4) | mitigate | `subprocess.run(..., timeout=timeout_s)` default 180s; `--no-ask-user` flag prevents interactive prompt; `subprocess.TimeoutExpired` mapped to `SummarizerUnavailable` so failure-notify ladder runs. |
| T-3-02-03 | Information Disclosure | Logging leaking corp content | mitigate | structlog calls log only `prompt_bytes`, `stdout_bytes`, `rc`, `abs_path` — never the prompt body or stdout body itself. Mirrors `cli/fetch.py:19` T-02-06-03 pattern. |
| T-3-02-04 | Tampering | LLM hallucinated citation (fake PR ID) — Pitfall #9 | mitigate | Post-validator substring check (D-11): `if citation not in digest_text: drop`. Hallucinated `[PR 99999]` fails because "99999" is not in the digest fed to the LLM. |
| T-3-02-05 | Tampering | LLM emits markdown header that breaks journal file structure | mitigate | Renderer never copies LLM-emitted heading lines verbatim — bullets are template-formatted as `- {text} {citation}`. Phase 4 writer (out of scope here) owns `##` headers. |
| T-3-02-06 | Information Disclosure | Corporate content leaving MS tenancy | accept | Copilot CLI is in-tenancy. No external HTTP calls in this plan. Constraint enforced by absence of httpx/requests in summarize/. |
| T-3-02-07 | DoS | Encoding corruption (Pitfall #2) | mitigate | `encoding="utf-8"` on subprocess + `PYTHONIOENCODING=utf-8` env var prevents Windows cp1252 mangling. |
</threat_model>

<verification>
- No `shell=True` anywhere: `grep -rn 'shell=True' src/work_journal/summarize/` returns 0
- No `requests` / `httpx` / external HTTP in summarize: `grep -rE 'import (requests|httpx)' src/work_journal/summarize/` returns 0
- Citation substring check present: `grep -q 'not in digest_text' src/work_journal/summarize/post_validate.py`
- ANSI strip applied: `grep -q '_ANSI_RE\|_strip_ansi' src/work_journal/summarize/copilot.py`
- All Plan 02 tests pass: `python -m pytest tests/phase3/test_prompt.py tests/phase3/test_copilot_subprocess.py tests/phase3/test_post_validate.py tests/phase3/test_render.py -x -q`
- Full project suite remains green: `python -m pytest -x -q`
</verification>

<success_criteria>
- SUMM-01..04 verifiable via grep + tests above
- Citation grammar locked into both prompt template AND post-validator
- Empty-day short-circuit honored end-to-end (renderer accepts None validation_result)
- Subprocess never hangs (timeout + --no-ask-user belt-and-suspenders)
</success_criteria>

<output>
After completion, create `.planning/phases/03-filter-summarize/03-02-SUMMARY.md` recording: subprocess flag set actually used, prompt_version string, post-validator dropped reasons enumerated, ValidationResult schema.
</output>
