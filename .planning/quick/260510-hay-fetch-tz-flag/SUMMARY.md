---
quick_id: 260510-hay
slug: fetch-tz-flag
status: complete
created: 2026-05-10
completed: 2026-05-10
---

# SUMMARY: fetch-tz-flag

## Outcome

`work-journal fetch <source> --date <YYYY-MM-DD> --tz <IANA>` now builds the day-window in the requested timezone instead of falling back to UTC. Live smoke confirmed: PDT shift moves `window.start_utc` from `2026-05-08T00:00:00Z` to `2026-05-08T07:00:00Z`. Bridge until Phase 4 surfaces `cfg.local_tz` properly.

## Changes

### `src/work_journal/cli/__init__.py`
Added `--tz <IANA>` argument to `fetch` subparser. Wired through to `cmd_fetch(tz_arg=args.tz)`.

### `src/work_journal/cli/fetch.py`
- Imported `ZoneInfoNotFoundError`
- Added `tz_arg: str | None = None` parameter to `cmd_fetch`
- Resolution order for `--date` window timezone: `--tz > cfg.local_tz > UTC`
- Invalid IANA name → non-zero exit with helpful error message (no source build attempted)
- `--tz` silently ignored when `--start/--end` are supplied (those carry their own offsets)

### `tests/sources/test_fetch_cli.py`
3 new tests:
- `test_fetch_tz_flag_builds_local_day_window` — `--tz America/Los_Angeles` + `--date 2026-05-08` → start_utc=07:00Z
- `test_fetch_tz_flag_invalid_iana_returns_nonzero` — bogus IANA exits 1 *before* `build_source` is called
- `test_fetch_tz_flag_ignored_with_explicit_start_end` — `--start/--end` window passes through unchanged when `--tz` is also supplied

## Test Results

| Suite | Before | After |
|---|---|---|
| `tests/sources/test_fetch_cli.py` | 7 | 10 |
| `tests/test_cli.py` (parser tests) | 13 | 13 |
| Full `tests/` | 165 | 168 |

## Live Smoke

```
work-journal fetch copilot --date 2026-05-07 --tz America/Los_Angeles --json
  window.start_utc: 2026-05-07T07:00:00+00:00   (was 2026-05-07T00:00:00+00:00)
  window.end_utc:   2026-05-08T07:00:00+00:00
  kept_count: 3
```

## Out of Scope (Phase 4 will own)

- `cfg.local_tz` Config field — `--tz` precedes it but does not replace it; Config schema unchanged.
- Daily orchestrator's per-day window math — Phase 4's STATE-04 work handles end-to-end local-tz partitioning across the full pipeline.
- DST boundary handling — `ZoneInfo` does this correctly out of the box; explicit DST tests deferred to Phase 4 (matches ROADMAP Phase 4 SC4 scope).

## Commits

- `d939f40` — docs(quick): plan fetch --tz flag
- `00ca983` — feat(cli/fetch): add --tz flag for local-day --date queries
