---
type: quick
slug: fix-journal-chronological-insert-today-g
created: 2026-05-18
status: complete
---

# SUMMARY — Fix two catch-up bugs surfaced by real-world UAT

**Status:** COMPLETE — both bugs fixed, 275/275 tests passing, two atomic commits.

## Bugs fixed

Both surfaced after Phase 5 shipped, when Mihir ran `install.ps1` end-to-end on Friday 5/15 and the Daily task fired wake-from-sleep on Monday 5/18 (after a weekend with laptop closed).

### Bug 1 — journal entries out of chronological order

**Symptom:** `<OneDrive>/work-journal/2026/05.md` reads `5/9 → 5/10 → ... → 5/15 → 5/8 → 5/16 → 5/18`.

**Root cause:** the wake-from-sleep catch-up on Friday 5/15 5:30pm Pacific (the manual right-click → Run) had `last_successful_run_utc = 2026-05-07T20:51:52Z`. `clamp_to_max_days` returned `[5/9T00:30Z, 5/16T00:30Z]` (7 UTC days). `partition_by_local_day` binned `5/9T00:30Z` as **5/8 17:30 PDT** — an extra boundary day appended out-of-order before the documented 7-day cap.

**Fix (commit `586e9dc`):** `_splice` in `src/work_journal/journal/writer.py` now parses existing top-level `## YYYY-MM-DD` headers and inserts before the first one whose date exceeds the new day (or appends if newest). Layout preserved (single blank line between sections, one trailing newline). JOUR-05 idempotency contract unchanged.

The cap-7-vs-8 question is **intentionally not addressed**. Mihir's actual concern was order, not cap size; the chronological-insert fix makes the cap concern moot — even if the catch-up window emits a boundary day, it slots into the right position.

### Bug 2 — current day pre-written by wake-from-sleep run, then locked

**Symptom:** Mon 5/18 9:30am Pacific wake-from-sleep wrote today's entry with `bullets_kept=0` (Mihir hadn't done work yet). Tonight's scheduled 5:30pm fire would have `idempotent_skip`-ped (5/18 heading already in file) → today's real work never captured.

**Root cause:** `_compute_window` always included today's partial-day chunk in the partition, regardless of how early in the day the run fired.

**Fix (commit `180351a`):** new `DAILY_WRITE_CUTOFF = time(17, 30)` (matches `install.ps1`'s `-Daily -At 5:30PM` trigger). `_compute_window` truncates `end_utc` to start-of-today-local when `now_local.time() < DAILY_WRITE_CUTOFF`. At/after the cutoff (5:30pm scheduled fire), today is included as normal. First-ever-run (D-09) path is intentionally unaffected so bootstrap previews still work.

Injection seam: `cutoff_time` threaded as parameter through `_compute_window` and `run_catchup`, default `DAILY_WRITE_CUTOFF`. Phase 4 SC tests opt out with `_NO_CUTOFF = time(0, 0)` since they exercise specific pre-5:30pm times that pre-date this policy.

## Commits

| Hash | What |
|------|------|
| `586e9dc` | fix(quick/260518-dwi): chronological splice in journal writer |
| `180351a` | fix(quick/260518-dwi): DAILY_WRITE_CUTOFF today-gate in catch-up window |

## Test deltas

| Suite | Before | After | Notes |
|-------|--------|-------|-------|
| `tests/test_journal.py` | 13 | 18 | +5: append-newest, insert-oldest-at-start, insert-middle-in-order, empty-file, out-of-order-repeat-idempotent |
| `tests/test_orchestrator.py` | 10 | 15 | +5: before-cutoff truncates today, at/after-cutoff includes today, exact-boundary inclusive, first-ever-run unchanged, degenerate-same-day clamp. Existing tests opt out of the gate via `_NO_CUTOFF` sentinel. |
| **Full suite** | **265** | **275** | All green. |

## Mihir's existing journal — one-time manual fix

The chronological-splice fix is forward-only — it does NOT rewrite Mihir's existing `<OneDrive>/work-journal/2026/05.md`. The 5/8 entry currently sits between 5/15 and 5/16. To restore order, manually cut lines `67–72` (the `## 2026-05-08` block, by header position in the file) and paste them before line `2` (above `## 2026-05-09`). Do this with the OneDrive client paused if possible, or expect a brief sync hiccup. The tool itself will NOT auto-fix this — the OneDrive file is your journal, not the tool's to rewrite.

## Out-of-scope, mentioned but not fixed

- **`notes_to_self_chat_id: null` in state.json.** Bootstrap was never run after install (install.ps1's D-02 routing only triggers bootstrap when doctor reports the token cache is missing the chatId; doctor apparently reports healthy because `last_successful_run_utc` is set, even though chatId is null). This is a separate bug in either `doctor`'s check logic or `bootstrap`'s persistence. Quick-task scoped fix candidate.
- **`install.ps1`'s `-Daily -At 5:30PM` trigger uses Task Scheduler-local time (correct, no fix needed).** Documented for clarity since `DAILY_WRITE_CUTOFF` and the trigger MUST stay aligned — if either changes, the other must too.

## Verification

- Full pytest suite: 275/275 ✓
- Manual orchestrator flow (this session): not re-run on Mihir's laptop. Next 5:30pm Daily fire will be the in-prod proof.
- Forward-looking: next wake-from-sleep catch-up before 5:30pm will skip today; next scheduled 5:30pm fire will write today as normal.
