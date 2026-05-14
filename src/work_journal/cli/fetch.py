"""`work-journal fetch <source>` debug subcommand.

Per .planning/phases/02-sources/02-CONTEXT.md Pivot 2026-05-08, `<source>`
accepts ado | claude | copilot only. M365 sources are v2-deferred.

Window computation: `--date YYYY-MM-DD` shorthand uses local-tz day partition
(falls back to UTC when `cfg.local_tz` is absent — Phase 2 Config doesn't yet
carry it; Phase 4 orchestrator will). `--start ISO --end ISO` overrides for
ad-hoc queries; both must be tz-aware.

Exit codes:
  0  fetch_status='ok' (even if kept_count=0 — light day is valid per
     ROADMAP Success Criterion 1)
  1  fetch_status='failed' OR config error OR invalid window
  2  AuthExpired (handled by cli/__init__.py top-level routing)

The cli.invoked log line carries source name + window timestamps only — no
raw payload contents are logged (T-02-06-03 mitigation).
"""
from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from work_journal.config import Config, ConfigError, load_dotenv_if_present
from work_journal.obs import get_logger
from work_journal.sources.base import ActivityItem, FetchResult
from work_journal.sources.registry import V1_SOURCE_NAMES, build_source

log = get_logger(__name__)


def _parse_date_window(date_str: str, local_tz: ZoneInfo) -> tuple[datetime, datetime]:
    """`YYYY-MM-DD` -> (start_utc, end_utc) covering that local-tz calendar day.

    `date.fromisoformat` rejects shell-special chars and any non-ISO input
    (T-02-06-01 mitigation).
    """
    d = date.fromisoformat(date_str)
    start_local = datetime.combine(d, time.min, tzinfo=local_tz)
    end_local = start_local + timedelta(days=1)
    return (start_local.astimezone(timezone.utc), end_local.astimezone(timezone.utc))


def _parse_iso_window(start: str, end: str) -> tuple[datetime, datetime]:
    """`ISO 8601` pair -> (start_utc, end_utc). Both ends must be tz-aware (T-02-06-02)."""
    s = datetime.fromisoformat(start)
    e = datetime.fromisoformat(end)
    if s.tzinfo is None or e.tzinfo is None:
        raise ValueError(
            "--start and --end must include timezone "
            "(e.g. '2026-05-08T00:00:00+00:00')"
        )
    return (s.astimezone(timezone.utc), e.astimezone(timezone.utc))


def _to_jsonable(obj: Any) -> Any:
    """Recursively convert dataclasses/datetimes/ActivityItems to JSON-safe primitives.

    Recursion depth is bounded by the FetchResult contract: payload dicts cap
    at LIST_CAP entries each (T-02-06-04 — accepted, no untrusted depth).
    """
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, ActivityItem):
        return {
            "kind": obj.kind,
            "source": obj.source,
            "occurred_at": obj.occurred_at.isoformat(),
            "payload": _to_jsonable(obj.payload),
        }
    if is_dataclass(obj) and not isinstance(obj, type):
        return _to_jsonable(asdict(obj))
    if isinstance(obj, dict):
        return {k: _to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_to_jsonable(v) for v in obj]
    return obj


def cmd_fetch(
    run_id: str,
    *,
    source_name: str,
    date_str: str | None,
    start: str | None,
    end: str | None,
    tz_arg: str | None = None,
    as_json: bool,
) -> int:
    # Defense in depth: argparse `choices=` already constrains source_name,
    # but cmd_fetch may be invoked programmatically (tests, future callers).
    if source_name not in V1_SOURCE_NAMES:
        print(
            f"ERROR: unknown source {source_name!r}; v1 supports {V1_SOURCE_NAMES}. "
            f"M365 sources (outlook/calendar/teams) are deferred to v2."
        )
        return 1

    env = load_dotenv_if_present()
    try:
        cfg = Config.from_env(env=env)
    except ConfigError as e:
        print(f"ERROR: config -- {e}")
        return 1

    # Window: --date takes precedence; else --start/--end pair; else today's local day.
    # Timezone resolution for --date: --tz > cfg.local_tz (Phase 4) > UTC fallback.
    # --tz is ignored when --start/--end are used (those carry their own tz).
    if tz_arg:
        try:
            local_tz = ZoneInfo(tz_arg)
        except (ZoneInfoNotFoundError, ValueError) as e:
            print(
                f"ERROR: invalid --tz {tz_arg!r} -- {e}. "
                f"Use an IANA name like 'America/Los_Angeles' or 'UTC'."
            )
            return 1
    else:
        # Phase 4 Plan 01: cfg.local_tz is now a ZoneInfo (resolved at Config.from_env
        # via tzlocal). Tolerate the legacy contract (None or str) defensively until
        # Plan 02 cleans up callers.
        cfg_tz = getattr(cfg, "local_tz", None)
        if isinstance(cfg_tz, ZoneInfo):
            local_tz = cfg_tz
        elif isinstance(cfg_tz, str) and cfg_tz:
            local_tz = ZoneInfo(cfg_tz)
        else:
            local_tz = ZoneInfo("UTC")
    try:
        if date_str:
            window = _parse_date_window(date_str, local_tz)
        elif start and end:
            window = _parse_iso_window(start, end)
        elif start or end:
            raise ValueError("--start and --end must be provided together")
        else:
            today = datetime.now(local_tz).date().isoformat()
            window = _parse_date_window(today, local_tz)
    except ValueError as e:
        print(f"ERROR: invalid window -- {e}")
        return 1

    try:
        source = build_source(source_name, cfg)
    except ValueError as e:
        print(f"ERROR: {e}")
        return 1

    log.info(
        "fetch.invoked",
        source=source_name,
        window_start=window[0].isoformat(),
        window_end=window[1].isoformat(),
        run_id=run_id,
    )
    result: FetchResult = source.fetch(window)

    if as_json:
        print(json.dumps({
            "run_id": run_id,
            "source": source_name,
            "window": {
                "start_utc": window[0].isoformat(),
                "end_utc": window[1].isoformat(),
            },
            "stats": _to_jsonable(result.stats),
            "items": [_to_jsonable(i) for i in result.items],
        }, indent=2))
    else:
        print(f"\nwork-journal fetch {source_name} (run {run_id})")
        print(f"  window: {window[0].isoformat()} .. {window[1].isoformat()}")
        print(f"  status: {result.stats.fetch_status}")
        print(
            f"  raw={result.stats.raw_count}  kept={result.stats.kept_count}  "
            f"dropped={dict(result.stats.dropped_breakdown)}"
        )
        if result.stats.error:
            print(f"  error: {result.stats.error}")
        print()
        for i, item in enumerate(result.items, start=1):
            print(f"  [{i}] {item.kind} @ {item.occurred_at.isoformat()}")
            p = item.payload
            if item.kind == "pr_authored":
                print(f"      PR #{p.get('pr_id')} -- {p.get('pr_title','')}")
            elif item.kind == "pr_review":
                print(
                    f"      PR #{p.get('pr_id')} review (vote={p.get('vote')}) "
                    f"-- {p.get('pr_title','')}  [{len(p.get('threads', []))} threads]"
                )
            elif item.kind == "work_item":
                print(f"      WI #{p.get('work_item_id')} -- {p.get('title','')}")
            elif item.kind == "coding_session":
                print(
                    f"      [{p.get('tool')}] {p.get('project_path','')}  "
                    f"prompts={p.get('prompt_count')}  "
                    f"files={len(p.get('files_modified', []))}  "
                    f"cmds={len(p.get('commands_run', []))}"
                )

    # Exit 0 on 'ok' even with zero items (light day is legitimate per ROADMAP SC1).
    return 0 if result.stats.fetch_status == "ok" else 1
