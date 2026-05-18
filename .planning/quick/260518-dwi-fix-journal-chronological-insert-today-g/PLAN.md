---
type: quick
slug: fix-journal-chronological-insert-today-g
created: 2026-05-18
status: in-progress
---

# Quick Task: Fix two catch-up bugs surfaced by real-world UAT

Both bugs surfaced after Phase 5 ship when Mihir ran `install.ps1` and let the Daily task fire across a weekend.

## Bug 1 — journal entries out of chronological order

`<OneDrive>/work-journal/2026/05.md` reads `5/9 → 5/10 → ... → 5/15 → 5/8 → 5/16 → 5/17 → 5/18`. The 5/8 entry was appended out of order on 2026-05-15 17:30 PDT (Mihir's manual right-click → Run). Root cause: `clamp_to_max_days` is UTC-day-wide, but `partition_by_local_day` bins by local-tz day — a UTC window starting at 5/9T00:30Z (= 5/8T17:30 PDT) emits an extra boundary day (5/8) before the documented 7-day cap. Mihir doesn't care about cap being 7 vs 8; he cares the file stays in chronological order.

**Fix:** modify `_splice` in `src/work_journal/journal/writer.py` to insert new sections in chronological order by parsing existing `## YYYY-MM-DD` headers and finding the first whose date > new day; insert before it (or append if newest). Preserve atomicity + idempotency.

## Bug 2 — current day pre-written by wake-from-sleep run, then locked

Mihir opened laptop Mon 5/18 9:30am Pacific; Task Scheduler fired the missed Friday 5:30pm task; orchestrator wrote 5/16, 5/17, AND 5/18; 5/18 has `bullets_kept=0` because no work done yet. Tonight's scheduled 5:30pm run will hit `append_day`'s idempotent_skip (heading exists) → today's real work never gets captured.

**Fix:** in `src/work_journal/orchestrator.py::_compute_window`, gate today's inclusion on time-of-day cutoff. Constant `DAILY_WRITE_CUTOFF = time(17, 30)`. If `now_local.time() < DAILY_WRITE_CUTOFF`, truncate `end_utc` to start-of-today-local (in UTC) so today is excluded from partition. At/after cutoff: include today as normal.

## Tasks

1. **Bug 1 fix + tests** — modify `_splice` (or add helper) in `journal/writer.py`; add `test_splice_inserts_chronologically` cases (mid, start, end, empty) in `tests/test_journal.py`. Atomic commit.
2. **Bug 2 fix + tests** — add `DAILY_WRITE_CUTOFF` constant + truncate logic in `orchestrator._compute_window`; add 2 tests (before/at-or-after cutoff) in `tests/test_orchestrator.py`. Atomic commit.
3. **Full pytest green** — `265+/265+` passing. Then SUMMARY.md.

## Constraints

- Master branch, no worktrees
- Match existing style (terse docstrings, no emoji, ref D-XX)
- Don't auto-fix the existing out-of-order 5/8 in Mihir's OneDrive journal — recommend manual reorder in SUMMARY
- Mention but don't fix: `notes_to_self_chat_id` null in state.json (separate bootstrap bug)
