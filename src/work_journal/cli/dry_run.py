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

    # Timezone resolution (Phase 4 / D-07): --tz arg wins; otherwise cfg.local_tz
    # (always populated by Config.from_env via tzlocal — Plan 01).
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
        local_tz = cfg.local_tz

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
        except ValueError as e:
            # build_source raises ValueError on unknown name (defense in depth).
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
        prompt_text, _digest_text, citation_set = build_prompt(filter_report)
        stdout = run_copilot(prompt_text)
        validation_result = validate_output(stdout, citation_set)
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
