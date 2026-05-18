---
phase: 03-filter-summarize
plan: 03
type: execute
wave: 3
depends_on: [01, 02]
files_modified:
  - src/work_journal/cli/dry_run.py
  - src/work_journal/cli/__init__.py
  - tests/phase3/test_dry_run_cli.py
  - tests/phase3/test_e2e.py
autonomous: false
requirements: [SUMM-04, CLI-04]
user_setup:
  - service: github_copilot_cli
    why: "Live smoke test of dry-run requires authenticated `copilot` CLI on PATH"
    env_vars: []
    dashboard_config:
      - task: "Confirm `copilot --version` returns successfully in user shell"
        location: "user terminal"
must_haves:
  truths:
    - "`work-journal dry-run --date YYYY-MM-DD` invokes harvest -> filter -> (summarize|skip) -> render and prints body to stdout"
    - "Dry-run NEVER writes to journal/writer.py — verified by absence of import"
    - "Empty-day path skips Copilot CLI subprocess entirely (FILT-05) and prints empty-day marker; structured log event 'summarize.skipped' with reason='empty_day' emitted"
    - "Failed sources do not abort the run — pass-through preserves their FetchResult (Phase 2 source isolation contract carried forward)"
    - "Exit codes follow cli/fetch.py policy: 0 ok, 1 generic failure (config / pipeline error), 2 AuthExpired"
  artifacts:
    - path: "src/work_journal/cli/dry_run.py"
      provides: "cmd_dry_run(run_id, *, date_str, tz_arg) -> int"
      min_lines: 80
    - path: "src/work_journal/cli/__init__.py"
      provides: "argparse subparser for 'dry-run' + dispatch"
      contains: "dry-run"
  key_links:
    - from: "src/work_journal/cli/dry_run.py"
      to: "src/work_journal/sources/harvest.py (harvest_all)"
      via: "from work_journal.sources.harvest import harvest_all"
      pattern: "from work_journal\\.sources\\.harvest import"
    - from: "src/work_journal/cli/dry_run.py"
      to: "src/work_journal/filter/inclusion.py + summarize/{copilot,prompt,post_validate,render}"
      via: "import build_prompt, run_copilot, validate_output, render_body"
      pattern: "from work_journal\\.summarize"
    - from: "src/work_journal/cli/dry_run.py"
      to: "stdout (no journal write)"
      via: "print(rendered_body)"
      pattern: "print\\("
---

<objective>
Wire `work-journal dry-run --date YYYY-MM-DD` end-to-end (CLI-04). Invokes harvest → Layer-1 filter → (summarize|skip on empty-day) → post-validate → render → print to stdout. Never writes to the journal file. Includes integration tests with mocked Copilot subprocess and a manual checkpoint for live smoke.

Purpose: This is the calibration surface. Mihir uses this to compare Layer-1 thresholds and prompt phrasings against real past-day data without polluting the journal. Phase 4 will reuse cmd_dry_run's pipeline shape (minus the print) inside its run loop.

Output: New `cli/dry_run.py` module, dispatch in `cli/__init__.py`, two integration tests, and one manual checkpoint for live Copilot smoke.
</objective>

<execution_context>
@$HOME/.claude/get-shit-done/workflows/execute-plan.md
@$HOME/.claude/get-shit-done/templates/summary.md
</execution_context>

<context>
@.planning/phases/03-filter-summarize/03-CONTEXT.md
@.planning/phases/03-filter-summarize/03-PATTERNS.md
@src/work_journal/cli/__init__.py
@src/work_journal/cli/fetch.py
@src/work_journal/sources/harvest.py
@src/work_journal/sources/registry.py
@src/work_journal/config.py
@.planning/phases/03-filter-summarize/03-01-layer1-filter-PLAN.md
@.planning/phases/03-filter-summarize/03-02-summarize-PLAN.md
@tests/sources/test_fetch_cli.py
</context>

<interfaces>
From Plans 01 + 02:
- `from work_journal.filter.inclusion import filter_harvest`
- `from work_journal.filter.report import FilterReport`
- `from work_journal.summarize.prompt import build_prompt`
- `from work_journal.summarize.copilot import run_copilot`
- `from work_journal.summarize.post_validate import validate_output, ValidationResult`
- `from work_journal.summarize.render import render_body`

From existing codebase:
- `from work_journal.cli.fetch import _parse_date_window` (reuse — DO NOT duplicate)
- `from work_journal.sources.harvest import harvest_all` — `harvest_all(window, sources) -> dict[str, FetchResult]`
- `from work_journal.sources.registry import V1_SOURCE_NAMES, build_source`
- `from work_journal.config import Config, ConfigError, load_dotenv_if_present`
- `from work_journal.exceptions import AuthExpired, SummarizerUnavailable, PromptOutputInvalid, WorkJournalError`

CLI exit codes (from cli/__init__.py):
- 0 EXIT_OK
- 1 EXIT_GENERIC_ERROR
- 2 EXIT_AUTH_EXPIRED (raised, not returned — top-level routing in cli/__init__.py:157-164 handles it)
</interfaces>

<tasks>

<task type="auto" tdd="true">
  <name>Task 1: cli/dry_run.py — pipeline orchestration + stdout print</name>
  <read_first>
    - src/work_journal/cli/fetch.py (entire file — exact analog for subcommand shape, window parsing reuse, exit-code policy)
    - src/work_journal/sources/harvest.py (harvest_all signature)
    - src/work_journal/sources/registry.py (build_source + V1_SOURCE_NAMES)
    - src/work_journal/cli/__init__.py lines 18-21 (exit code constants)
  </read_first>
  <behavior>
    - `cmd_dry_run(run_id: str, *, date_str: str, tz_arg: str | None = None) -> int`
    - Parses `--date YYYY-MM-DD` via reused `_parse_date_window` from cli/fetch.py
    - Resolves tz: `--tz` arg (parsed to ZoneInfo, fail with exit 1 on invalid) > UTC fallback (cfg.local_tz not yet wired — Phase 4)
    - Loads Config; on ConfigError prints to stdout/stderr and returns 1 (mirror cli/fetch.py)
    - Builds all v1 sources via `build_source(name, cfg) for name in V1_SOURCE_NAMES`
    - Calls `harvest_all(window, sources_dict)` — failed sources are passed through (preserved behavior)
    - Calls `filter_harvest(harvest_results)` -> FilterReport
    - If `filter_report.is_empty_day`: skip Copilot, log `summarize.skipped` with `reason="empty_day"`, set validation_result=None
    - Else: `prompt_text, digest_text = build_prompt(filter_report)`; `stdout = run_copilot(prompt_text)`; `validation_result = validate_output(stdout, digest_text)`
    - On `SummarizerUnavailable` or `PromptOutputInvalid`: log error, print error message to stderr, return 1 (do NOT trigger notify-ladder — dry-run is calibration-only per CONTEXT)
    - `body = render_body(filter_report, validation_result)`
    - `print(f"## {date_str}\n\n{body}")` — emit a synthetic header for human readability of dry-run output (NOT calling journal/writer; this is just for stdout preview)
    - Returns 0 on success
    - AuthExpired propagates UP (cli/__init__.py top-level handles it)
  </behavior>
  <files>src/work_journal/cli/dry_run.py</files>
  <action>
Create `src/work_journal/cli/dry_run.py`:

```python
"""`work-journal dry-run --date YYYY-MM-DD` -- render-only journal preview (CLI-04).

Wires harvest -> Layer-1 filter -> (summarize | skip if empty) -> post-validate ->
render -> stdout. NEVER writes to the journal (Phase 4 owns persistence).

Empty-day short-circuit (FILT-05): when filter_report.is_empty_day, Copilot CLI
is NOT invoked. Verified via structured log event `summarize.skipped reason=empty_day`.

Exit codes:
  0  pipeline ok (kept_count==0 light-day path is still ok per ROADMAP SC1)
  1  config error / Copilot subprocess failed / output invalid / invalid --tz
  2  AuthExpired (raised; routed by cli/__init__.py top-level handler)

Per CONTEXT: dry-run errors print to stderr, exit non-zero, do NOT trigger the
notify ladder (this is a calibration command, not the daily run).
"""
from __future__ import annotations

import sys
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from work_journal.cli.fetch import _parse_date_window
from work_journal.config import Config, ConfigError, load_dotenv_if_present
from work_journal.exceptions import (
    AuthExpired,
    PromptOutputInvalid,
    SummarizerUnavailable,
    WorkJournalError,
)
from work_journal.filter.inclusion import filter_harvest
from work_journal.obs import get_logger
from work_journal.sources.harvest import harvest_all
from work_journal.sources.registry import V1_SOURCE_NAMES, build_source
from work_journal.summarize.copilot import run_copilot
from work_journal.summarize.post_validate import validate_output
from work_journal.summarize.prompt import build_prompt
from work_journal.summarize.render import render_body

log = get_logger(__name__)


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
        print(f"ERROR: config -- {e}", file=sys.stderr)
        return 1

    # Timezone resolution: --tz > UTC (cfg.local_tz wired in Phase 4).
    if tz_arg:
        try:
            local_tz = ZoneInfo(tz_arg)
        except (ZoneInfoNotFoundError, ValueError) as e:
            print(
                f"ERROR: invalid --tz {tz_arg!r} -- {e}. "
                f"Use an IANA name like 'America/Los_Angeles' or 'UTC'.",
                file=sys.stderr,
            )
            return 1
    else:
        local_tz = ZoneInfo("UTC")

    try:
        window = _parse_date_window(date_str, local_tz)
    except ValueError as e:
        print(f"ERROR: invalid --date {date_str!r} -- {e}", file=sys.stderr)
        return 1

    log.info(
        "dry_run.invoked",
        run_id=run_id,
        date=date_str,
        tz=str(local_tz),
        window_start=window[0].isoformat(),
        window_end=window[1].isoformat(),
    )

    # Build all v1 sources. Source construction errors -> exit 1.
    sources = {}
    for name in V1_SOURCE_NAMES:
        try:
            sources[name] = build_source(name, cfg)
        except WorkJournalError as e:
            print(f"ERROR: source build {name!r} -- {e}", file=sys.stderr)
            return 1

    # Harvest. Per Phase 2 contract, individual source failures are isolated
    # in the FetchResult (fetch_status="failed"); harvest_all itself does not raise.
    harvest_results = harvest_all(window, sources)

    # Layer-1 filter.
    filter_report = filter_harvest(harvest_results)

    # Empty-day short-circuit (FILT-05).
    if filter_report.is_empty_day:
        log.info("summarize.skipped", reason="empty_day", kept_total=0)
        body = render_body(filter_report, None)
        print(f"## {date_str}\n\n{body}")
        return 0

    # Layer-2: build prompt, invoke Copilot, post-validate.
    try:
        prompt_text, digest_text = build_prompt(filter_report)
        stdout = run_copilot(prompt_text)
        validation_result = validate_output(stdout, digest_text)
    except SummarizerUnavailable as e:
        log.error("dry_run.summarizer_unavailable", error=str(e))
        print(f"ERROR: summarizer unavailable -- {e}", file=sys.stderr)
        return 1
    except PromptOutputInvalid as e:
        log.error("dry_run.prompt_output_invalid", error=str(e))
        print(f"ERROR: copilot output invalid -- {e}", file=sys.stderr)
        return 1

    body = render_body(filter_report, validation_result)
    print(f"## {date_str}\n\n{body}")
    log.info(
        "dry_run.complete",
        bullets_kept=len(validation_result.bullets),
        bullets_dropped=sum(validation_result.dropped.values()),
    )
    return 0
```

(Note: AuthExpired is NOT caught — it propagates to `cli/__init__.py:157-164` which prints + returns EXIT_AUTH_EXPIRED. Critical: do NOT swallow it locally.)
  </action>
  <verify>
    <automated>python -c "from work_journal.cli.dry_run import cmd_dry_run; print(cmd_dry_run.__doc__ or 'ok')"</automated>
  </verify>
  <acceptance_criteria>
    - `grep -q 'def cmd_dry_run' src/work_journal/cli/dry_run.py`
    - `grep -q 'from work_journal.cli.fetch import _parse_date_window' src/work_journal/cli/dry_run.py`
    - `grep -q 'from work_journal.filter.inclusion import filter_harvest' src/work_journal/cli/dry_run.py`
    - `grep -q 'is_empty_day' src/work_journal/cli/dry_run.py`
    - `grep -q 'summarize.skipped' src/work_journal/cli/dry_run.py`
    - `grep -v '^#\|^\s*"""' src/work_journal/cli/dry_run.py | grep -c 'journal.writer\|journal_writer\|append_day' ` returns 0  # never writes journal
    - `grep -c 'except AuthExpired' src/work_journal/cli/dry_run.py` returns 0  # AuthExpired propagates
    - `python -c "from work_journal.cli.dry_run import cmd_dry_run"` exits 0 (imports cleanly)
  </acceptance_criteria>
  <done>cmd_dry_run module imports cleanly; pipeline composition wires Plans 01/02 modules; no journal write path present.</done>
</task>

<task type="auto">
  <name>Task 2: Register `dry-run` subcommand in cli/__init__.py</name>
  <read_first>
    - src/work_journal/cli/__init__.py (entire file — current parser + dispatch shape)
    - src/work_journal/cli/fetch.py (analog for argparse + dispatch)
  </read_first>
  <files>src/work_journal/cli/__init__.py</files>
  <action>
Edit `src/work_journal/cli/__init__.py`:

1. In `build_parser()` (after the existing `fetch` subparser registration ~line 99, before `return p`), add:

```python
    # `dry-run` is the calibration subcommand (CLI-04). Renders the day's
    # summary to stdout WITHOUT writing to the journal. Headless-safe.
    dr = sub.add_parser(
        "dry-run",
        help="Preview a day's summary on stdout (no journal write)",
    )
    dr.add_argument(
        "--date",
        required=True,
        help="YYYY-MM-DD -- the local-tz calendar day to preview",
    )
    dr.add_argument(
        "--tz",
        help=(
            "IANA timezone for --date (e.g. America/Los_Angeles). "
            "Falls back to UTC."
        ),
    )
```

2. In `main()` dispatch block (after the `if args.cmd == "fetch":` branch, before the `except AuthExpired:` block):

```python
        if args.cmd == "dry-run":
            from work_journal.cli.dry_run import cmd_dry_run

            return cmd_dry_run(
                run_id=run_id,
                date_str=args.date,
                tz_arg=args.tz,
            )
```

Do NOT add `dry-run` to `INTERACTIVE_SUBCOMMANDS` — it's headless-safe (suitable for Task Scheduler smoke).
  </action>
  <verify>
    <automated>python -m work_journal dry-run --help</automated>
  </verify>
  <acceptance_criteria>
    - `grep -q '"dry-run"' src/work_journal/cli/__init__.py`
    - `grep -q 'from work_journal.cli.dry_run import cmd_dry_run' src/work_journal/cli/__init__.py`
    - `grep -q 'cmd_dry_run' src/work_journal/cli/__init__.py`
    - `python -m work_journal --help 2>&1 | grep -q 'dry-run'`
    - `python -m work_journal dry-run --help 2>&1 | grep -q '\-\-date'`
    - `python -m work_journal dry-run --help 2>&1 | grep -q '\-\-tz'`
    - argparse rejects missing --date: `python -m work_journal dry-run 2>&1 | grep -qi 'required\|error'` (exit non-zero)
  </acceptance_criteria>
  <done>`dry-run` subcommand registered and dispatched; --help shows --date/--tz; missing --date errors.</done>
</task>

<task type="auto" tdd="true">
  <name>Task 3: Integration tests — CLI smoke + end-to-end with mocked Copilot</name>
  <read_first>
    - tests/sources/test_fetch_cli.py (entire file — exact analog for stub source + monkeypatch + main() invocation)
    - tests/conftest.py (tmp_state_dir fixture redirect)
    - tests/phase3/conftest.py (mock_copilot_subprocess fixture from Plan 01)
  </read_first>
  <files>tests/phase3/test_dry_run_cli.py, tests/phase3/test_e2e.py</files>
  <action>
Create `tests/phase3/test_dry_run_cli.py`:

```python
"""CLI integration: `work-journal dry-run` (CLI-04).

Mirrors tests/sources/test_fetch_cli.py — stub all v1 sources via
monkeypatching registry.build_source so the test is hermetic.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from datetime import timezone

import pytest

from work_journal.sources.base import FetchResult, FetchStats


@dataclass
class _StubSource:
    name: str
    result: FetchResult
    def fetch(self, window):
        return self.result


def _set_min_env(monkeypatch, tmp_path):
    # Mirror tests/sources/test_fetch_cli.py minimal env setup.
    monkeypatch.setenv("WJ_ADO_ORG", "https://dev.azure.com/example")
    monkeypatch.setenv("WJ_ADO_PROJECT", "Example")
    monkeypatch.setenv("WJ_ONEDRIVE_ROOT", str(tmp_path / "od"))
    (tmp_path / "od").mkdir(exist_ok=True)


def _empty_result(name: str) -> FetchResult:
    return FetchResult(
        items=[],
        stats=FetchStats(
            source_name=name, raw_count=0, kept_count=0,
            dropped_breakdown={}, fetch_status="ok", error=None,
        ),
    )


def test_dry_run_empty_day_prints_marker_and_skips_copilot(tmp_path, monkeypatch, capsys):
    """Empty-day path (FILT-05) prints '_(no substantive activity)_' and never invokes Copilot."""
    from work_journal.cli import main
    from work_journal.sources import registry as reg_mod

    _set_min_env(monkeypatch, tmp_path)
    monkeypatch.setattr(
        reg_mod, "build_source",
        lambda name, cfg: _StubSource(name=name, result=_empty_result(name)),
    )

    # Sentinel: if Copilot subprocess is invoked, fail.
    from work_journal.summarize import copilot as cp_mod
    def _no_copilot(*a, **kw):
        raise AssertionError("Copilot was invoked on an empty day -- FILT-05 violation")
    monkeypatch.setattr(cp_mod, "run_copilot", _no_copilot)

    rc = main(["dry-run", "--date", "2026-05-08"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "## 2026-05-08" in out
    assert "_(no substantive activity)_" in out


def test_dry_run_invalid_tz_exits_one(tmp_path, monkeypatch, capsys):
    from work_journal.cli import main
    _set_min_env(monkeypatch, tmp_path)
    rc = main(["dry-run", "--date", "2026-05-08", "--tz", "Not/AReal/Zone"])
    assert rc == 1
    err = capsys.readouterr().err
    assert "invalid --tz" in err.lower() or "tz" in err.lower()


def test_dry_run_invalid_date_exits_one(tmp_path, monkeypatch, capsys):
    from work_journal.cli import main
    _set_min_env(monkeypatch, tmp_path)
    rc = main(["dry-run", "--date", "not-a-date"])
    assert rc == 1


def test_dry_run_help_includes_date_and_tz(capsys):
    from work_journal.cli import main
    with pytest.raises(SystemExit) as excinfo:
        main(["dry-run", "--help"])
    assert excinfo.value.code == 0
    out = capsys.readouterr().out
    assert "--date" in out
    assert "--tz" in out


def test_dry_run_missing_date_argparse_error(capsys):
    from work_journal.cli import main
    with pytest.raises(SystemExit) as excinfo:
        main(["dry-run"])
    assert excinfo.value.code != 0
```

Create `tests/phase3/test_e2e.py`:

```python
"""End-to-end: harvest (stub) -> filter -> summarize (mocked Copilot) -> render -> stdout."""
from __future__ import annotations

import datetime as dt
import subprocess
from dataclasses import dataclass
from datetime import timezone

import pytest

from work_journal.sources.base import ActivityItem, FetchResult, FetchStats


@dataclass
class _StubSource:
    name: str
    result: FetchResult
    def fetch(self, window):
        return self.result


def _set_min_env(monkeypatch, tmp_path):
    monkeypatch.setenv("WJ_ADO_ORG", "https://dev.azure.com/example")
    monkeypatch.setenv("WJ_ADO_PROJECT", "Example")
    monkeypatch.setenv("WJ_ONEDRIVE_ROOT", str(tmp_path / "od"))
    (tmp_path / "od").mkdir(exist_ok=True)


def _make_pr_authored() -> ActivityItem:
    return ActivityItem(
        kind="pr_authored",
        source="ado",
        occurred_at=dt.datetime(2026, 5, 8, 12, 0, tzinfo=timezone.utc),
        payload={"pr_id": 12345, "title": "fix retry logic", "url": "https://x/12345"},
    )


def _result_with(items, name="ado"):
    return FetchResult(
        items=items,
        stats=FetchStats(
            source_name=name, raw_count=len(items), kept_count=len(items),
            dropped_breakdown={}, fetch_status="ok", error=None,
        ),
    )


def test_e2e_kept_bullet_renders_to_stdout(tmp_path, monkeypatch, capsys):
    """Full pipeline: PR-authored item -> rendered bullet with citation on stdout."""
    from work_journal.cli import main
    from work_journal.sources import registry as reg_mod
    from work_journal.summarize import copilot as cp_mod

    _set_min_env(monkeypatch, tmp_path)

    def _build(name, cfg):
        if name == "ado":
            return _StubSource(name="ado", result=_result_with([_make_pr_authored()], "ado"))
        return _StubSource(name=name, result=_result_with([], name))
    monkeypatch.setattr(reg_mod, "build_source", _build)

    # Mock Copilot to return a fenced JSON bullet citing PR 12345 (which IS in digest).
    canned = (
        "Some banner text\n"
        "```json\n"
        '{"prompt_version":"daily_v1","bullets":['
        '{"text":"Merged retry-logic fix","citation":"[PR 12345]","source_kind":"pr_authored"}'
        ']}\n'
        "```\n"
    )
    monkeypatch.setattr(cp_mod, "run_copilot", lambda prompt, **kw: canned)

    rc = main(["dry-run", "--date", "2026-05-08"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "## 2026-05-08" in out
    assert "Merged retry-logic fix [PR 12345]" in out
    assert "ADO:" in out  # status header


def test_e2e_hallucinated_citation_dropped(tmp_path, monkeypatch, capsys):
    """Bullet with citation not in digest is dropped by post-validator (D-11)."""
    from work_journal.cli import main
    from work_journal.sources import registry as reg_mod
    from work_journal.summarize import copilot as cp_mod

    _set_min_env(monkeypatch, tmp_path)
    def _build(name, cfg):
        if name == "ado":
            return _StubSource(name="ado", result=_result_with([_make_pr_authored()], "ado"))
        return _StubSource(name=name, result=_result_with([], name))
    monkeypatch.setattr(reg_mod, "build_source", _build)

    # PR 99999 is NOT in the digest (digest only has PR 12345).
    canned = (
        "```json\n"
        '{"prompt_version":"daily_v1","bullets":['
        '{"text":"hallucinated bullet","citation":"[PR 99999]","source_kind":"pr_authored"}'
        ']}\n'
        "```\n"
    )
    monkeypatch.setattr(cp_mod, "run_copilot", lambda prompt, **kw: canned)

    rc = main(["dry-run", "--date", "2026-05-08"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "hallucinated bullet" not in out
    # Non-empty filter_report but validation drops everything -> post-validation marker
    assert "no substantive activity" in out


def test_e2e_summarizer_failure_exits_one(tmp_path, monkeypatch, capsys):
    """SummarizerUnavailable -> exit 1, error to stderr, no notify ladder."""
    from work_journal.cli import main
    from work_journal.exceptions import SummarizerUnavailable
    from work_journal.sources import registry as reg_mod
    from work_journal.summarize import copilot as cp_mod

    _set_min_env(monkeypatch, tmp_path)
    def _build(name, cfg):
        if name == "ado":
            return _StubSource(name="ado", result=_result_with([_make_pr_authored()], "ado"))
        return _StubSource(name=name, result=_result_with([], name))
    monkeypatch.setattr(reg_mod, "build_source", _build)

    def _fail(*a, **kw):
        raise SummarizerUnavailable("copilot rc=127: not found")
    monkeypatch.setattr(cp_mod, "run_copilot", _fail)

    rc = main(["dry-run", "--date", "2026-05-08"])
    assert rc == 1
    err = capsys.readouterr().err
    assert "summarizer unavailable" in err.lower() or "copilot" in err.lower()
```
  </action>
  <verify>
    <automated>python -m pytest tests/phase3/test_dry_run_cli.py tests/phase3/test_e2e.py -x -q</automated>
  </verify>
  <acceptance_criteria>
    - `grep -c 'def test_' tests/phase3/test_dry_run_cli.py` >= 5
    - `grep -c 'def test_' tests/phase3/test_e2e.py` >= 3
    - `grep -q 'no substantive activity' tests/phase3/test_dry_run_cli.py`
    - `grep -q 'PR 99999' tests/phase3/test_e2e.py`  # hallucination test
    - `python -m pytest tests/phase3/test_dry_run_cli.py tests/phase3/test_e2e.py -x -q` exits 0 with all tests passing
    - Full Phase 3 suite green: `python -m pytest tests/phase3 -x -q` exits 0
    - Full project suite green: `python -m pytest -x -q` exits 0
  </acceptance_criteria>
  <done>CLI smoke tests + E2E tests pass; full project suite remains green; hallucinated-citation drop is verified end-to-end.</done>
</task>

<task type="checkpoint:human-verify" gate="blocking">
  <name>Task 4: Live Copilot CLI smoke (manual gate)</name>
  <what-built>
    `work-journal dry-run --date YYYY-MM-DD` end-to-end pipeline. Wave 0 + 1 + 2 + 3 plans complete; subprocess hardening, prompt contract, and citation post-validation all wired through to stdout.
  </what-built>
  <how-to-verify>
    Pick a recent workday with known non-empty ADO + sessions activity (e.g., yesterday). From the project root with the venv activated:

    1. Confirm Copilot CLI is reachable: `copilot --version` (must succeed; no auth prompts).
    2. Run the dry-run: `python -m work_journal dry-run --date 2026-05-09 --tz America/Los_Angeles` (substitute the actual recent date).
    3. Inspect stdout:
       - First line is `## 2026-05-09`.
       - Second line is the italic status header `_ADO: N→M substantive | Sessions: N→M substantive_`.
       - Bullets follow, each ending with `[PR <id>]`, `[WI <id>]`, or `[session: <project_path>]`.
       - NONE of the forbidden phrases appear: `collaborated`, `leveraged`, `facilitated`, `drove alignment`, `partnered with`, `stakeholder`, `unblocked`, `spearheaded`, `orchestrated`, `championed`, `evangelized`.
       - Exit code is 0 (`echo $?` on bash, `$LASTEXITCODE` in PowerShell).
    4. Confirm NO journal file was modified: `git status` shows no changes under the OneDrive journal path.
    5. Inspect the structured log file under `%LOCALAPPDATA%/work-journal/logs/` for events `dry_run.invoked`, `summarize.subprocess.start`, `summarize.subprocess.end`, `dry_run.complete`. Confirm no `dry_run.summarizer_unavailable` or `dry_run.prompt_output_invalid` errors.
    6. (Optional) Run against a known-quiet day (e.g., a holiday): expect output `_(no substantive activity)_` and log line `summarize.skipped reason=empty_day`.

    If any forbidden phrase appears OR a bullet lacks a citation, the prompt or post-validator needs revision — return diagnostic info in the resume signal.
  </how-to-verify>
  <resume-signal>Type "approved" if all checks pass, or paste the offending stdout/log lines.</resume-signal>
</task>

</tasks>

<threat_model>
## Trust Boundaries

| Boundary | Description |
|----------|-------------|
| User CLI input (`--date`, `--tz`) → cmd_dry_run | argparse + `date.fromisoformat` + `ZoneInfo` constructor reject malformed values; no shell-special interpolation. (T-02-06-01 mitigation pattern reused.) |
| Phase 2 sources → harvest_all → cmd_dry_run | Sources are fail-isolated by harvest_all (Phase 2 contract); failed sources flow through as FetchResult with `fetch_status="failed"`. |
| Plan 02 modules → stdout | Renderer output goes to stdout; no HTML interpretation; markdown is the consumer. |

## STRIDE Threat Register

| Threat ID | Category | Component | Disposition | Mitigation Plan |
|-----------|----------|-----------|-------------|-----------------|
| T-3-03-01 | Tampering | `--date` shell-special chars | mitigate | `date.fromisoformat(date_str)` raises ValueError on any non-ISO input; argv carries strings directly to function args (no shell interpolation). Reuses `_parse_date_window` from cli/fetch.py (already T-02-06-01 mitigated). |
| T-3-03-02 | Tampering | `--tz` arbitrary string | mitigate | `ZoneInfo(tz_arg)` constructor raises `ZoneInfoNotFoundError` for non-IANA names; caught and mapped to exit 1 with sanitized error message. |
| T-3-03-03 | Information Disclosure | dry_run logs leaking activity content | mitigate | Log lines emit only `date`, `tz`, `window_start/end`, `kept_total`, `bullets_kept` counts — never bullet text or citation strings. Mirrors `cli/fetch.py:19` T-02-06-03 pattern. |
| T-3-03-04 | DoS / data integrity | dry-run accidentally writing to journal | mitigate | Grep gate in acceptance_criteria: `grep -c 'journal.writer\|append_day' src/work_journal/cli/dry_run.py` returns 0. Renderer also returns body only (no `##` header — that header is added by dry_run for stdout preview only, never written). |
| T-3-03-05 | Spoofing | dry-run errors triggering notify ladder | accept | Per CONTEXT, dry-run is calibration-only; failures print to stderr + return 1; notify ladder is NOT invoked (Phase 4 owns notify routing). Module-level absence of `from work_journal.notify` import enforces this. |
| T-3-03-06 | Elevation of Privilege | AuthExpired bypass | mitigate | dry_run.py does NOT catch `AuthExpired` — it propagates to `cli/__init__.py:157-164` top-level handler which returns EXIT_AUTH_EXPIRED (2) and routes through `_safe_notify`. Verified by acceptance grep `except AuthExpired` count==0. |
</threat_model>

<verification>
- CLI registers + dispatches: `python -m work_journal dry-run --help` succeeds
- Empty-day path verified by FILT-05 sentinel test (Copilot raises if invoked)
- Hallucinated citation drop verified end-to-end (PR 99999 not rendered)
- No journal writes from dry_run: `grep -c 'journal.writer\|append_day' src/work_journal/cli/dry_run.py` == 0
- AuthExpired propagation: `grep -c 'except AuthExpired' src/work_journal/cli/dry_run.py` == 0
- No notify-ladder invocation: `grep -c 'from work_journal.notify\|notify_failure' src/work_journal/cli/dry_run.py` == 0
- Full suite green: `python -m pytest -x -q`
- Manual live smoke (Task 4) approved
</verification>

<success_criteria>
- CLI-04 satisfied: `work-journal dry-run --date YYYY-MM-DD` prints summary to stdout, never writes journal
- All 5 ROADMAP Phase 3 success criteria observable via the dry-run output:
  1. Markdown summary printed, no journal modified ✓ (Task 3 test_dry_run_empty_day, test_e2e_kept_bullet)
  2. Every bullet cites a source artifact ✓ (Task 3 test_e2e_hallucinated_citation_dropped)
  3. No forbidden phrases ✓ (Plan 02 prompt contract + manual smoke)
  4. Empty-day produces empty/near-empty entry without invoking Copilot ✓ (Task 3 test_dry_run_empty_day)
  5. Per-source status header with pre/post-filter counts ✓ (FilterReport.status_line in Plan 01, rendered in Plan 02)
- Manual live smoke captured pass/fail in resume signal
</success_criteria>

<output>
After completion, create `.planning/phases/03-filter-summarize/03-03-SUMMARY.md` recording:
- Final dry-run CLI surface (flags, exit codes)
- Live smoke result: date used, kept_count, bullets emitted, any forbidden-phrase incidents, any hallucinated-citation drops observed
- Calibration notes for Phase 4 (any thresholds in D-01 / D-19 that needed tuning based on real data)
</output>
