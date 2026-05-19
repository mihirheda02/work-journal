---
phase: 07-init-wizard
plan: 04
type: execute
wave: 4
depends_on: [07-03]
files_modified:
  - src/work_journal/cli/init.py
  - tests/cli/test_init_wizard.py
autonomous: true
gap_closure: true
requirements: [INIT-03]
requirements_addressed: [INIT-03]
tags: [validation, path, wizard, gap-closure]

must_haves:
  truths:
    - "Wizard refuses to advance past a relative path entered at the journal output directory prompt (SC #2)"
    - "After fix, `os.path.expandvars('relative/dir')` flowing into `_prompt_journal_output_dir` re-prompts instead of being written to TOML (CR-01 reproducer closed)"
    - "INIT-03 — each input validated — now holds for `journal.output_dir` in the absolute-path sense, restoring durability of doctor-green across Task Scheduler CWD changes (SC #1)"
  artifacts:
    - path: "src/work_journal/cli/init.py"
      provides: "is_absolute() guard inside `_prompt_journal_output_dir` between env-var expansion and existence/create branch"
      contains: "is_absolute()"
    - path: "tests/cli/test_init_wizard.py"
      provides: "Regression test `test_journal_output_dir_rejects_relative_path`"
      contains: "test_journal_output_dir_rejects_relative_path"
  key_links:
    - from: "src/work_journal/cli/init.py::_prompt_journal_output_dir"
      to: "Path(expanded).expanduser().is_absolute()"
      via: "guard between `expanded = os.path.expandvars(raw)` block and existence-check branch"
      pattern: "is_absolute\\(\\)"
    - from: "tests/cli/test_init_wizard.py::test_journal_output_dir_rejects_relative_path"
      to: "init_mod._prompt_journal_output_dir"
      via: "FakeQuestionary scripted with [relative_input, absolute_input, ...] proving re-prompt occurs"
      pattern: "_prompt_journal_output_dir"
---

<objective>
Close CR-01 BLOCKER from 07-VERIFICATION.md: `_prompt_journal_output_dir` accepts a relative path (e.g. `relative/dir`, `./journal`) without `is_absolute()` validation. The relative string is written verbatim to TOML; `Config.load()` final-gate does not reject it (pydantic only enforces `min_length=1`). At first Task Scheduler invocation in Phase 8, CWD differs from wizard CWD and the journal write breaks silently.

Purpose: Restore INIT-03 ("each input validated before proceeding") for the absolute-path class of input, and protect SC #1 ("init -> doctor green") from silently degrading at first scheduled run.

Output: One guard line in `_prompt_journal_output_dir` plus one regression test. Minimal-surface fix; no refactor of existing prompts or validators.
</objective>

<execution_context>
@$HOME/.claude/get-shit-done/workflows/execute-plan.md
@$HOME/.claude/get-shit-done/templates/summary.md
</execution_context>

<context>
@.planning/STATE.md
@.planning/ROADMAP.md
@.planning/phases/07-init-wizard/07-VERIFICATION.md
@.planning/phases/07-init-wizard/07-REVIEW.md
@.planning/phases/07-init-wizard/07-CONTEXT.md

<interfaces>
<!-- Key code under modification — executor uses these directly, no exploration needed. -->

Current `_prompt_journal_output_dir` in src/work_journal/cli/init.py (lines 415-459):

```python
def _prompt_journal_output_dir(current: str | None = None) -> str:
    default = current or "${OneDriveCommercial}/work-journal"
    while True:
        raw: str = questionary.text(
            _label("Journal output directory (literal ${VAR} template OK)", current),
            default=default,
        ).unsafe_ask()
        raw = raw.strip()
        if not raw:
            print("Required.", file=sys.stderr)
            continue
        expanded = os.path.expandvars(raw)
        if "${" in expanded:
            m = re.search(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}", expanded)
            var_name = m.group(1) if m else "?"
            print(
                f"Env var {var_name} is not set; either define it or enter an absolute path.",
                file=sys.stderr,
            )
            continue
        resolved = Path(expanded).expanduser()
        if resolved.exists():
            return raw
        # D-06: offer to create the missing path.
        create = questionary.confirm(...).unsafe_ask()
        ...
```

INSERTION POINT: between the `if "${" in expanded: ... continue` block and `resolved = Path(expanded).expanduser()`. The new guard MUST use `Path(expanded).expanduser().is_absolute()` and MUST NOT call `.resolve()` (resolve() silently absolutizes a relative path against CWD, defeating the validation).

FakeQuestionary test harness (tests/cli/test_init_wizard.py:54-87) — pops one scripted answer per text/select/confirm call. Use it directly; monkeypatch `init_mod.questionary` with a FakeQuestionary scripted with [relative_string, absolute_string] for the text prompt; assert `_prompt_journal_output_dir(current=None)` returns the absolute_string (proving the relative one was rejected and the loop re-prompted).
</interfaces>
</context>

<tasks>

<task type="auto" tdd="true">
  <name>Task 1: Add is_absolute() guard in `_prompt_journal_output_dir`</name>
  <files>src/work_journal/cli/init.py</files>
  <read_first>
    - src/work_journal/cli/init.py (lines 1-50 for imports; lines 415-459 for the function being modified)
    - .planning/phases/07-init-wizard/07-VERIFICATION.md (gaps[0].missing list — the literal fix prescription)
    - .planning/phases/07-init-wizard/07-REVIEW.md (CR-01 BLOCKER section for full rationale and "do not use .resolve()" note)
  </read_first>
  <behavior>
    - Given `raw = "relative/dir"` -> `expanded = "relative/dir"` -> `Path(expanded).expanduser().is_absolute()` is False -> function prints absolute-path error to stderr and continues the loop (does NOT return, does NOT reach the existence/create branch)
    - Given `raw = "./journal"` -> same behavior (re-prompt)
    - Given `raw = "C:/Users/me/work-journal"` (or `/home/me/work-journal` on POSIX) -> existing behavior unchanged (proceeds to existence check)
    - Given `raw = "${OneDriveCommercial}/work-journal"` with the env var set to an absolute path -> existing behavior unchanged (proceeds to existence check)
    - Given `raw = "${UNSET_VAR}/work-journal"` -> unchanged: the `${` survival check fires first with the existing env-var message
    - Error message string MUST contain the substring "absolute" and the raw value the user typed, so the user can see what was rejected
  </behavior>
  <action>
    In `src/work_journal/cli/init.py`, modify `_prompt_journal_output_dir` (currently lines 415-459).

    Insert a new guard block AFTER the existing `if "${" in expanded: ... continue` block (currently ending at line 442) and BEFORE the line `resolved = Path(expanded).expanduser()` (currently line 443). The new block:

    1. Computes `_candidate = Path(expanded).expanduser()`
    2. If `not _candidate.is_absolute()`, prints to stderr a message of the form: `f"Path must be absolute (got '{raw}'). Use an absolute path like C:\\Users\\<you>\\work-journal or ${{OneDriveCommercial}}\\work-journal."` and `continue`s the loop.
    3. Reuse `_candidate` for the existing `resolved = ...` assignment OR rename appropriately — either is acceptable; do NOT compute `Path(expanded).expanduser()` twice in the same iteration.

    Hard constraints:
    - MUST NOT call `Path(...).resolve()` anywhere in this function — resolve() absolutizes against CWD and defeats the validation (per CR-01 BLOCKER rationale).
    - MUST NOT relax existing validation (the `${` survival check, the `not raw` empty check, the D-06 create-confirm branch all stay intact and in the same order).
    - MUST NOT add `validate=` kwarg to the `questionary.text(...)` call — that is WR-01 territory and explicitly out-of-scope per 07-VERIFICATION.md (Gaps Summary, last paragraph).
    - The guard error message MUST include the literal raw string the user typed (not the expanded form) so the user can correlate against their input. The word "absolute" MUST appear in the message.

    Per INIT-03 (D-XX traceability not applicable — this is a verification-gap fix, not a new decision). Closes CR-01 from 07-REVIEW.md.
  </action>
  <verify>
    <automated>cd C:/Users/mihirheda/source/repos/work-journal &amp;&amp; python -m pytest tests/cli/test_init_wizard.py -k "journal_output_dir or relative_path" -x -q</automated>
  </verify>
  <acceptance_criteria>
    - `grep -n "is_absolute" src/work_journal/cli/init.py` returns at least one hit inside the `_prompt_journal_output_dir` function body
    - `grep -n "\.resolve(" src/work_journal/cli/init.py` shows ZERO new occurrences inside `_prompt_journal_output_dir` (function spans roughly lines 415-470 after edit)
    - `grep -nE "validate\s*=" src/work_journal/cli/init.py` line count inside `_prompt_journal_output_dir` is unchanged from before this task (no new `validate=` kwarg)
    - The full `_prompt_journal_output_dir` function still contains: the `raw.strip()` + empty-check, the `${` survival check with `var_name` extraction, the `D-06` create-confirm branch, and the "Re-prompting for journal output directory." stderr line
    - `python -c "from work_journal.cli import init as i; print(i._prompt_journal_output_dir.__name__)"` succeeds (module still importable, no syntax errors)
    - Existing passing tests in `tests/cli/test_init_wizard.py` continue to pass (no regression in happy-path or reconfigure paths that use `${OneDriveCommercial}/work-journal` template)
  </acceptance_criteria>
  <done>
    `_prompt_journal_output_dir` rejects relative paths with a clear stderr message and re-prompts; full Phase 7 test suite + new regression test pass; no `.resolve()` slipped in; no `validate=` kwarg added.
  </done>
</task>

<task type="auto" tdd="true">
  <name>Task 2: Add regression test `test_journal_output_dir_rejects_relative_path`</name>
  <files>tests/cli/test_init_wizard.py</files>
  <read_first>
    - tests/cli/test_init_wizard.py (lines 1-135 for harness/imports/FakeQuestionary; grep within file for any existing `_prompt_journal_output_dir` direct-call tests to mirror their style)
    - src/work_journal/cli/init.py (lines 415-470, post-Task-1 state — the function under test)
    - .planning/phases/07-init-wizard/07-VERIFICATION.md (gaps[0].missing[1] — the literal test prescription)
  </read_first>
  <behavior>
    - Test directly calls `init_mod._prompt_journal_output_dir(current=None)` with `init_mod.questionary` monkeypatched to a `FakeQuestionary` scripted with `["relative/dir", "<absolute_tmp_path>"]` for the two text prompts.
    - The absolute tmp_path is created via the `tmp_path` pytest fixture and exists on disk, so the second iteration reaches the existence check and returns immediately (no create-confirm slot needed).
    - The test asserts the function returns the absolute string (proving the loop iterated past the rejected relative input).
    - The test asserts stderr/capsys output contains the substring "absolute" (proving the guard error was printed) AND contains the literal string `relative/dir` (proving the raw value was echoed back).
    - The test asserts the FakeQuestionary consumed exactly 2 text answers (not 1, not 3) — proving exactly one re-prompt happened.
  </behavior>
  <action>
    Add a new test function `test_journal_output_dir_rejects_relative_path` to `tests/cli/test_init_wizard.py`. Place it adjacent to the other direct-call `_prompt_journal_output_dir` tests if any exist; otherwise place it after `test_bad_timezone_reprompts` (around line 296) or in the validators section, wherever fits the existing file organization.

    Test body:
    1. Use `tmp_path: Path` and `monkeypatch: pytest.MonkeyPatch` and `capsys` pytest fixtures.
    2. Build an absolute path `valid = tmp_path / "journal"` and `valid.mkdir()` so the existence branch returns without entering the D-06 create-confirm.
    3. Construct `fake = FakeQuestionary(["relative/dir", str(valid)])` — two text answers, no confirm slots.
    4. `monkeypatch.setattr(init_mod, "questionary", fake)`.
    5. Call `result = init_mod._prompt_journal_output_dir(current=None)`.
    6. Assert `result == str(valid)` — proves the absolute path won and the relative one was rejected.
    7. Assert `fake._idx == 2` — proves exactly two text prompts were consumed (one rejected, one accepted).
    8. Capture `err = capsys.readouterr().err`; assert `"absolute" in err.lower()` AND `"relative/dir" in err`.

    Do NOT modify `_happy_answers` or any existing test. Do NOT add a second relative-path variant (`./journal`, `..`, etc.) in this test — keep it focused on the single canonical reproducer cited in 07-VERIFICATION.md. Additional input-class coverage is explicitly out-of-scope.

    Imports needed are already present at the top of `tests/cli/test_init_wizard.py` (FakeQuestionary, init_mod, pytest, Path) — verify by reading the file's import section first.
  </action>
  <verify>
    <automated>cd C:/Users/mihirheda/source/repos/work-journal &amp;&amp; python -m pytest tests/cli/test_init_wizard.py::test_journal_output_dir_rejects_relative_path -xvs</automated>
  </verify>
  <acceptance_criteria>
    - `grep -n "def test_journal_output_dir_rejects_relative_path" tests/cli/test_init_wizard.py` returns exactly one match
    - The test passes: `pytest tests/cli/test_init_wizard.py::test_journal_output_dir_rejects_relative_path` exit code 0
    - The full Phase 7 test file passes: `pytest tests/cli/test_init_wizard.py -q` exit code 0 with test count incremented by exactly 1 (20 -> 21 if 07-VERIFICATION's count is current)
    - The full repo test suite passes: `pytest tests/ -q` exit code 0
    - To prove the test is meaningful: temporarily revert Task 1 (remove the is_absolute guard), re-run only this test, and confirm it FAILS. Then restore Task 1 and confirm it passes again. (This is a one-shot proof-of-bite — do not commit the reverted state.)
  </acceptance_criteria>
  <done>
    New regression test exists, passes against Task-1-fixed code, and demonstrably fails against pre-Task-1 code (proving it would have caught CR-01). All other Phase 7 + repo tests still green.
  </done>
</task>

</tasks>

<verification>
- `pytest tests/cli/test_init_wizard.py -q` -> all green, test count = prior + 1
- `pytest tests/ -q` -> all green (357+1 = 358 expected, modulo any other unrelated additions)
- `grep -n "is_absolute" src/work_journal/cli/init.py` shows the new guard inside `_prompt_journal_output_dir`
- `grep -nE "\.resolve\(" src/work_journal/cli/init.py` shows no new occurrences inside `_prompt_journal_output_dir`
- Manual mental walkthrough: enter `relative/dir` at the wizard's journal-output-dir prompt -> stderr shows "Path must be absolute (got 'relative/dir')..." -> prompt re-appears with same default. (Not automated here — covered by the regression test's capsys + `_idx == 2` assertions.)
</verification>

<success_criteria>
- CR-01 BLOCKER from 07-REVIEW.md closed: `_prompt_journal_output_dir` rejects relative paths.
- INIT-03 unblocked in 07-VERIFICATION.md (the BLOCKED status flips to SATISFIED on re-verification).
- SC #2 ("wizard refuses to advance past invalid input") now holds for the journal-output-dir input class.
- SC #1 ("init -> doctor green") durability restored — no relative path can be written to TOML, so Task Scheduler CWD changes in Phase 8 cannot break the journal write silently via this route.
- Zero changes to: 07-01/07-02/07-03 PLAN.md or SUMMARY.md files; the WR-01..06 warnings; the IN-01..05 info items; the 3 human-verification items (Manual Smoke Gate remains a human responsibility).
</success_criteria>

<output>
After completion, create `.planning/phases/07-init-wizard/07-04-SUMMARY.md` per the standard SUMMARY template. The summary MUST:
- State that this is a gap-closure plan closing CR-01 only
- List the exact lines changed in `src/work_journal/cli/init.py`
- Name the new test function added
- Confirm that WR-01..06 and IN-01..05 remain intentionally out-of-scope
- Re-state the Manual Smoke Gate items as still-pending human verifications (unchanged by this plan)
</output>
