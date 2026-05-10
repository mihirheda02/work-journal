---
quick_id: 260510-hay
slug: fetch-tz-flag
status: in-progress
created: 2026-05-10
---

# Plan: fetch-tz-flag

Add `--tz <IANA>` flag to `work-journal fetch <source>` so users can build the `--date` window in a specific timezone without typing ISO offsets.

## Why

`fetch.py:111` falls back to UTC when `cfg.local_tz` is absent (Phase 4 owns Config schema). PST/PDT users running `--date 2026-05-08` get a UTC window that misses 7-8 hours of their local day. Workaround today is `--start "...-07:00" --end "...-07:00"` which is verbose. `--tz` is the surgical debug-friendly bridge until Phase 4 lands proper Config support.

## Scope

- `src/work_journal/cli/fetch.py`: add `--tz <IANA>` argument; precedence `--tz > cfg.local_tz > UTC`. Invalid IANA name → non-zero exit with clear message. `--tz` ignored when `--start/--end` are used (those carry their own offsets).
- `tests/sources/test_fetch_cli.py`: 3 new tests — happy path, invalid IANA, ignored when --start/--end.

## Out of scope

- Config schema changes (`cfg.local_tz` lands in Phase 4)
- Daily pipeline (Phase 4 orchestrator)
- DST/edge-of-window handling beyond ZoneInfo's correctness

## Acceptance

- `work-journal fetch ado --date 2026-05-08 --tz America/Los_Angeles --json` reports `window.start_utc: "2026-05-08T07:00:00+00:00"` (PDT offset)
- `--tz Foo/Bar` exits non-zero with sensible error
- Existing 20 fetch CLI tests + 3 new tests all pass
- Full suite still 165/165 (now 168/168)
