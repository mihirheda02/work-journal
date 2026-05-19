---
phase: 07-init-wizard
plan: 04
subsystem: cli/init
tags: [validation, path, wizard, gap-closure, CR-01]
requirements_completed: [INIT-03]
gap_closure: true
dependency_graph:
  requires: [07-03]
  provides: ["is_absolute() guard on journal.output_dir input"]
  affects: ["_prompt_journal_output_dir", "INIT-03", "SC #1 durability", "SC #2"]
tech_stack:
  added: []
  patterns: ["minimal-surface gap-closure fix; guard before reuse"]
key_files:
  created:
    - .planning/phases/07-init-wizard/07-04-SUMMARY.md
  modified:
    - src/work_journal/cli/init.py
    - tests/cli/test_init_wizard.py
decisions: []
metrics:
  duration: "~5m"
  completed: "2026-05-19"
  tasks: 2
  files_changed: 2
---

# Phase 07 Plan 04: Relative Path Validation (CR-01 Gap-Closure) Summary

Gap-closure plan closing **CR-01 BLOCKER** only: `_prompt_journal_output_dir` now rejects relative paths (`relative/dir`, `./journal`) via `Path(expanded).expanduser().is_absolute()` between env-var expansion and the existence/create branch, restoring INIT-03 for the absolute-path input class and protecting SC #1 (init -> doctor green) durability against Task Scheduler CWD changes in Phase 8.

## Scope

This is a **single-fix gap-closure plan**. Only CR-01 was in scope. All other items from 07-REVIEW.md / 07-VERIFICATION.md remain intentionally out-of-scope:

- **WR-01..06** (warning-class verification items) — still out-of-scope.
- **IN-01..05** (info-class items) — still out-of-scope.
- **Manual Smoke Gate** items remain pending human verification (unchanged).

## Changes

### `src/work_journal/cli/init.py`

Inserted a new guard block inside `_prompt_journal_output_dir` after the `${VAR}` survival check (after the existing `continue` for unset env vars) and before the existence/create branch. New lines (12 insertions, no deletions):

```python
        resolved = Path(expanded).expanduser()
        # CR-01 / INIT-03: reject relative paths. .resolve() would silently
        # absolutize against CWD and defeat the validation, so do NOT call it
        # here. Task Scheduler runs from a different CWD than the wizard, so a
        # relative path written to TOML breaks the journal write silently.
        if not resolved.is_absolute():
            print(
                f"Path must be absolute (got '{raw}'). Use an absolute path "
                f"like C:\\Users\\<you>\\work-journal or "
                f"${{OneDriveCommercial}}\\work-journal.",
                file=sys.stderr,
            )
            continue
```

- Reuses the existing `resolved = Path(expanded).expanduser()` assignment (no double-compute).
- Does **NOT** call `.resolve()` (would absolutize against CWD, defeating the validation — explicitly forbidden by CR-01 rationale).
- Does **NOT** add a `validate=` kwarg to `questionary.text(...)` (WR-01 out-of-scope).
- Error message includes the literal raw value (`'{raw}'`) and the word `absolute`, satisfying behavior contract.
- All pre-existing branches preserved in original order: empty-check, `${` survival check, D-06 create-confirm branch, "Re-prompting" stderr line.

**Commit:** `ce37c7f`

### `tests/cli/test_init_wizard.py`

Added new test function `test_journal_output_dir_rejects_relative_path` (27 insertions, no deletions), placed adjacent to `test_journal_dir_missing_create_yes`.

- Drives `init_mod._prompt_journal_output_dir(current=None)` directly with `FakeQuestionary(["relative/dir", str(valid)])` where `valid = tmp_path / "journal"` is mkdir'd so the absolute path's existence check returns immediately (no confirm slot needed).
- Asserts `result == str(valid)` (proves loop iterated past the rejected relative input).
- Asserts `fake._idx == 2` (proves exactly one re-prompt occurred).
- Asserts `"absolute" in err.lower()` and `"relative/dir" in err` (proves guard error printed with raw input echoed).

**Commit:** `6a911df`

## Verification

- `pytest tests/cli/test_init_wizard.py::test_journal_output_dir_rejects_relative_path -xvs` -> **PASS**
- `pytest tests/cli/test_init_wizard.py -q` -> **21 passed** (was 20)
- `pytest tests/ -q` -> **358 passed** (was 357)
- `grep -n "is_absolute" src/work_journal/cli/init.py` -> guard present in `_prompt_journal_output_dir`
- `grep -nE "\.resolve\(" src/work_journal/cli/init.py` -> no new `.resolve()` inside the function

## Success Criteria

- [x] CR-01 BLOCKER closed: `_prompt_journal_output_dir` rejects relative paths.
- [x] INIT-03 unblocked for the absolute-path input class.
- [x] SC #2 ("wizard refuses to advance past invalid input") now holds for journal-output-dir.
- [x] SC #1 ("init -> doctor green") durability restored — no relative path can reach TOML.
- [x] Zero changes to 07-01/07-02/07-03 PLAN.md or SUMMARY.md files; WR-01..06 and IN-01..05 untouched.

## Deviations from Plan

None — plan executed exactly as written. Plan ordered implementation (Task 1) before test (Task 2); both committed atomically and full suite green after each.

## Manual Smoke Gate (Unchanged — Still-Pending Human Verifications)

These remain the user's responsibility, unaffected by this plan:

- Run the wizard interactively end-to-end on Windows; confirm prompts render correctly.
- Verify `${OneDriveCommercial}/work-journal` template resolves to the real OneDrive path on the user's machine.
- Verify `doctor` reports green after `init` completes.
- Verify the rendered TOML is readable back via `Config.load()`.

## Self-Check: PASSED

- `src/work_journal/cli/init.py` modified — commit `ce37c7f` found in `git log`.
- `tests/cli/test_init_wizard.py` modified — commit `6a911df` found in `git log`.
- `.planning/phases/07-init-wizard/07-04-SUMMARY.md` written and pending commit in this step.
