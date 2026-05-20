---
phase: 07-init-wizard
reviewed: 2026-05-19T00:00:00Z
depth: standard
review_round: 2 (gap-closure for plan 07-04)
files_reviewed: 2
files_reviewed_list:
  - src/work_journal/cli/init.py
  - tests/cli/test_init_wizard.py
findings:
  critical: 0
  warning: 6
  info: 5
  total: 11
status: issues_found
---

# Phase 7: Code Review Report (Round 2 — Gap Closure for Plan 07-04)

**Reviewed:** 2026-05-19T00:00:00Z
**Depth:** standard
**Files Reviewed:** 2
**Status:** issues_found (CR-01 resolved; prior WR/IN findings remain — intentionally out of scope for 07-04)

## Summary

Plan 07-04 closed the Round-1 BLOCKER (CR-01 — relative path written to `journal.output_dir` silently). The fix is correct, minimal, and adheres to the plan's hard constraint of NOT calling `Path.resolve()`. A focused regression test was added.

**Verdict on the gap closure:**

- **CR-01 RESOLVED.** The `is_absolute()` guard at `src/work_journal/cli/init.py:448` is placed correctly — after env-var expansion (line 433), after the unresolved-`${VAR}` check (line 435), after `expanduser()` (line 443), and before both the create-on-missing branch (line 459) and the success return (line 457). The `continue` re-enters the `while True` loop properly. The comment at lines 444–447 documents the no-`.resolve()` invariant for future maintainers. Verified by `grep`: no `.resolve()` call exists anywhere in `_prompt_journal_output_dir`.
- **Regression test is meaningful.** `test_journal_output_dir_rejects_relative_path` (tests/cli/test_init_wizard.py:298-322) drives the helper directly with `FakeQuestionary(["relative/dir", str(valid)])`, asserts (a) the absolute second answer is returned, (b) exactly 2 prompts were consumed (`_idx == 2` — proves the guard fired, not just that validation passed), (c) the stderr message contains "absolute" and (d) echoes the rejected raw input. Removing the guard would fail at least three of the four assertions.
- **No new issues introduced.** The patch added one branch with one print + continue; the surrounding loop semantics, return values, and `os.path.expandvars` flow are unchanged.

**Prior findings status (Round 1):** All WR-01..06 and IN-01..05 from the initial review remain valid and are explicitly out of scope for 07-04 (the plan scope was CR-01 only). They are restated below for tracking continuity. Files outside this review's scope (registry, doctor, CLI dispatcher, template) were not re-read; findings against them carry forward unchanged.

## Critical Issues

None. CR-01 from Round 1 is resolved.

## Warnings (carry-forward from Round 1 — out of scope for 07-04)

### WR-01: `_prompt_journal_output_dir` lacks `validate=` kwarg; empty-input rejection is post-hoc only

**File:** `src/work_journal/cli/init.py:424-455`
**Issue:** Unchanged from Round 1. Every other prompt helper passes `validate=_validate` to `questionary.text(...)`. This one does not, relying on a post-return `if not raw` loop and the new `is_absolute()` post-hoc check. Functionally correct, but inconsistent with the rest of the module and bypasses questionary's in-line validation UX (the user sees the error after submission rather than inline). The new `is_absolute()` guard adds a third post-hoc rejection branch, increasing the inconsistency.
**Fix:** Lift the empty/whitespace, var-unset, and absolute-path checks into a single `validate` callable. Keep the create-on-missing dialogue post-validation (it requires a follow-up `questionary.confirm`).

### WR-02: `_write_config_atomic` catches bare `Exception` from `Config.load` then re-raises — masks specific config errors in logs

**File:** `src/work_journal/cli/init.py:184-195`
**Issue:** Unchanged from Round 1. `except Exception:` is too broad; failure mode telemetry is lost.
**Fix:** Narrow to `(ConfigInvalid, MissingEnvVar, ValidationError)` and add a `log.error("init.final_gate_failed", ...)` line before unlink/re-raise.

### WR-03: `_cleanup_stale_tmps` glob pattern can match unintended files

**File:** `src/work_journal/cli/init.py:154-161`
**Issue:** Unchanged from Round 1. `f"{target.name}.tmp.*"` matches any sibling with the prefix `config.toml.tmp.` (e.g., a user backup `config.toml.tmp.backup-2026-05-18` is silently deleted).
**Fix:** Constrain the suffix to PID-shaped tokens via `re.compile(rf"^{re.escape(target.name)}\.tmp\.\d+$")` and iterate with `parent.iterdir()`.

### WR-04: `_run_wizard` runs mkdir + stale-cleanup BEFORE the no-clobber check

**File:** `src/work_journal/cli/init.py:626-641`
**Issue:** Unchanged from Round 1. The no-clobber early-return at line 635 is reached only after the parent has been created and stale tmps swept. Wastes work and creates a tiny race window where a sibling process's tmp is collected even when this invocation will exit 0.
**Fix:** Move the `target.exists() and not reconfigure` check above the mkdir/cleanup pair.

### WR-05: `_load_current_for_reconfigure` does not translate `tomllib.TOMLDecodeError`

**File:** `src/work_journal/cli/init.py:551-623`
**Issue:** Unchanged from Round 1. If `Config.load()` raises `TOMLDecodeError`, it surfaces as "UNEXPECTED ERROR" through the generic CLI handler rather than the typed `ConfigInvalid` branch the docstring promises.
**Fix:** Wrap `Config.load()` and translate to `ConfigInvalid` with the underlying message preserved via `raise ... from e`.

### WR-06: `build_source` constructs all three Source instances even though only one is returned

**File:** `src/work_journal/sources/registry.py:100-105` (not in this round's scope)
**Issue:** Unchanged from Round 1. Carry-forward only; this file was not re-read.
**Fix:** Use an `if name == ...: return ...` ladder.

## Info (carry-forward from Round 1 — out of scope for 07-04)

### IN-01: `_safe_notify` swallows exceptions from notify itself without logging

**File:** `src/work_journal/cli/__init__.py:280-293` (not in this round's scope)
**Issue:** Unchanged from Round 1.
**Fix:** Add `log.warning("notify.ladder_failed", error=str(e))` in the outer except.

### IN-02: `test_bad_timezone_reprompts` does not actually exercise the re-prompt path

**File:** `tests/cli/test_init_wizard.py:250-296`
**Issue:** Unchanged from Round 1. The test acknowledges in its own docstring that `FakeQuestionary` bypasses `validate=`, so the "re-prompts" half of the test name is unverified. Note that the new `test_journal_output_dir_rejects_relative_path` does NOT have this problem — it bypasses validation by design (the journal-dir guard is post-hoc), and the `_idx == 2` assertion proves the loop iterated.
**Fix:** Add an integration test using a `FakeQuestionary` whose `text()` runs the captured `validate=` callable and re-prompts on non-True returns.

### IN-03: `_prompt_sessions_path` accepts `~/...` via expanduser but writes raw to TOML

**File:** `src/work_journal/cli/init.py:379-396`
**Issue:** Unchanged from Round 1.
**Fix:** Either expand at wizard time or confirm `Config.load` expands `~`; lock with a round-trip test.

### IN-04: `default.toml.template` uses `~/.claude/projects` — platform-dependent at load time

**File:** `src/work_journal/resources/config/default.toml.template:22, 28` (not in this round's scope)
**Issue:** Unchanged from Round 1.
**Fix:** Either pre-expand at template-render time or add a parity test loading the template with env vars mocked.

### IN-05: `INTERACTIVE_SUBCOMMANDS` includes `init` even for `init --write-default`

**File:** `src/work_journal/cli/__init__.py:23, 188-191` (not in this round's scope)
**Issue:** Unchanged from Round 1.
**Fix:** Treat `init --write-default` as non-interactive when computing the logging mode.

## Notes on the Gap Closure Patch

1. **`.resolve()` discipline verified.** `grep` confirms `_prompt_journal_output_dir` calls `expanduser()` only — never `resolve()`. This matters because `Path("relative/dir").resolve()` on Windows returns an absolute path rooted in CWD, which would silently turn `is_absolute()` checks into no-ops and reintroduce the original bug under a different mask.
2. **Error message style.** The guard message at lines 449–454 uses Windows-style backslashes in its example (`C:\\Users\\<you>\\work-journal`). This is consistent with the project's Windows-primary stance per `CLAUDE.md` and the `${OneDriveCommercial}` alternative covers the env-var route. No change needed.
3. **Test isolation.** `test_journal_output_dir_rejects_relative_path` uses only `tmp_path` and `monkeypatch` — no global config-path or OneDrive fixtures — so it is correctly scoped to the helper and will not be flaky against parallel test runs.
4. **Coverage of the env-var-resolves-to-relative case.** If `${SOMEVAR}` expanded to a relative string, the guard catches it (the `is_absolute()` check runs on `resolved`, not `raw`). Not tested explicitly, but the existing code path handles it correctly.

---

_Reviewed: 2026-05-19T00:00:00Z_
_Reviewer: Claude (gsd-code-reviewer)_
_Depth: standard (gap-closure round 2)_
