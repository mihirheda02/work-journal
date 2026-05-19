---
phase: 08
plan: 04
subsystem: cli-wiring-and-cleanup
tags: [phase-8, wave-3, wiring, cleanup, pester]
requirements: [CWD-04, SCHED-01, SCHED-02, SCHED-03, SCHED-04, SCHED-05]
requirements_addressed: [CWD-04, SCHED-01, SCHED-02, SCHED-03, SCHED-04, SCHED-05]
dependency-graph:
  requires:
    - "08-01 (Wave 0 RED tests scaffold; assertion targets + conftest fixtures)"
    - "08-02 (packaged PS resources: install-tasks.ps1, uninstall-tasks.ps1, assert-tasks.ps1, run-*.ps1.template rewrites)"
    - "08-03 (cli/install_schedule.cmd_install_schedule + cli/uninstall_schedule.cmd_uninstall_schedule)"
  provides:
    - "End-to-end CLI dispatch for `work-journal install-schedule` and `work-journal uninstall-schedule`"
    - "Updated test_resources.py token contract reflecting D-B3 ({{WORK_JOURNAL_EXE}} replaces {{REPO_ROOT}})"
    - "scripts/tests/install-tasks.Tests.ps1 Pester smoke for the packaged installer contract"
    - "Retargeted scripts/tests/Wrappers.Tests.ps1 + Uninstall.Tests.ps1 (packaged-template / packaged-script targets)"
  affects:
    - "scripts/ directory: 2 v1 PS files deleted (install.ps1, uninstall.ps1)"
tech-stack:
  added: []
  patterns:
    - "lazy-imported argparse dispatch (cli/__init__.py existing pattern)"
    - "Pester static-text contract assertions on packaged PS resources"
key-files:
  created:
    - "scripts/tests/install-tasks.Tests.ps1"
  modified:
    - "src/work_journal/cli/__init__.py"
    - "tests/test_resources.py"
    - "tests/conftest.py"
    - "scripts/tests/Wrappers.Tests.ps1"
    - "scripts/tests/Uninstall.Tests.ps1"
  deleted:
    - "scripts/install.ps1"
    - "scripts/uninstall.ps1"
decisions:
  - "Retarget scripts/tests/Uninstall.Tests.ps1 at the packaged uninstall-tasks.ps1 rather than deleting it — the D-11/D-12 destructive-operation regression guards remain valuable and now also cover the SCHED-04 'nothing to remove' contract."
  - "Harden tests/conftest.py auto_pipx_env fixture (Rule 1 bug fix): wrap monkeypatch.setattr in try/except so dotted module-attribute paths whose target module doesn't import the attribute (e.g. uninstall_schedule has no shutil) do not raise ImportError. The Plan-01 fixture treated module-non-existence with continue but couldn't handle attribute-non-existence on a module that exists."
metrics:
  duration: "~14 minutes"
  tasks_completed: 2
  files_created: 1
  files_modified: 5
  files_deleted: 2
  tests_passing: 384
  completed: 2026-05-19
---

# Phase 8 Plan 4: CLI Wiring + v1 Cleanup Summary

Wires Plan 03's install_schedule + uninstall_schedule modules into the argparse composition root, updates Wave-2 token-rewrite test assertions, adds a Pester smoke for the packaged installer, and deletes the superseded v1 PowerShell installers — completing the Phase 8 user-facing surface (subject to manual smoke on Mihir's laptop per 08-VALIDATION.md).

## What Was Built

### 1. CLI dispatch wiring (`src/work_journal/cli/__init__.py`)

- Inserted two `sub.add_parser(...)` calls between the `init` and `heartbeat` subparsers:
  - `install-schedule` — "Register Daily + Heartbeat Windows Scheduled Tasks under \\WorkJournal\\"
  - `uninstall-schedule` — "Remove Daily + Heartbeat Scheduled Tasks (idempotent; no state touched)"
- Both subparsers are flag-free per CONTEXT (no `--dry-run` yet; D-A3 always uses `-Force` so no `--force`).
- Inserted two lazy-import dispatch branches in `main()` immediately before the `heartbeat` branch:
  - `from work_journal.cli.install_schedule import cmd_install_schedule; return cmd_install_schedule(run_id=run_id)`
  - `from work_journal.cli.uninstall_schedule import cmd_uninstall_schedule; return cmd_uninstall_schedule(run_id=run_id)`
- `INTERACTIVE_SUBCOMMANDS` left untouched per RESEARCH Open Q 3 — both new commands are scriptable.
- WorkJournalError routing inherits the existing top-level handler (lines 262-270) — no error-handling changes.

### 2. Test contract update (`tests/test_resources.py`)

- Swapped `assert "{{REPO_ROOT}}" in text` → `assert "{{WORK_JOURNAL_EXE}}" in text` in both
  `test_ps_template_loads_via_importlib_resources` and `test_ps_templates_cwd_independent`.
- Added regression guard `assert "{{REPO_ROOT}}" not in text` in both tests (Phase 8 D-B3 token must stay gone).
- Retained the `{{COPILOT_DIR}}` assertion (token unchanged).

### 3. Pester smoke for the packaged installer (`scripts/tests/install-tasks.Tests.ps1`, NEW)

5 `It` blocks per PATTERNS §"scripts/tests/install-tasks.Tests.ps1":
1. Required named parameters (TaskName, TriggerType, At, WrapperPath, WorkingDirectory, Description) — D-A2 named-param shape.
2. `Register-ScheduledTask` + `-Force` (SCHED-05 idempotency).
3. `-WakeToRun` + `-StartWhenAvailable` (SCHED-02 wake-from-sleep).
4. `-LogonType Interactive` (SCHED-02 user-context contract).
5. `\WorkJournal\` task path (SCHED-01).

Manual-only (08-VALIDATION.md "Manual-Only Verifications") — documented at top of file. Not run in CI.

### 4. Retargeted Pester smokes (existing files)

- `scripts/tests/Wrappers.Tests.ps1`: target switched from `$PSScriptRoot\..\run-*.ps1.template` (v1 rendered output, now deleted) to `$PSScriptRoot\..\..\src\work_journal\resources\scripts\run-*.ps1.template` (packaged templates). Assertions swapped to the D-B3 invocation form `& '{{WORK_JOURNAL_EXE}}' run|heartbeat`, with explicit regression guards on both legacy `{{REPO_ROOT}}` and `python -m work_journal`. BurntToast / rc==3 / state.json assertions for the heartbeat template preserved verbatim.
- `scripts/tests/Uninstall.Tests.ps1`: retargeted at the packaged `uninstall-tasks.ps1` (the v1 `scripts/uninstall.ps1` is deleted). All D-11/D-12 destructive-operation regression guards preserved; added a positive assertion that "nothing to remove" is in the script (SCHED-04 safe-when-absent contract).

### 5. Deletions (per D-D4 + planner-recommended hygiene)

- `scripts/install.ps1` — D-D4, superseded by `work-journal install-schedule` + packaged `install-tasks.ps1`.
- `scripts/uninstall.ps1` — D-D4, superseded by `work-journal uninstall-schedule` + packaged `uninstall-tasks.ps1`.
- `scripts/run-daily.ps1` and `scripts/run-heartbeat.ps1` — already absent before Plan 04 began (Phase 8 renders to `%LOCALAPPDATA%`, not the repo).

## Verification

- `pytest -x -q` → **384 passed, 1 warning** (warning is the pre-existing structlog `format_exc_info` advisory; not introduced by this plan).
- Targeted run before commit: `pytest tests/test_cli.py tests/test_resources.py tests/test_install_schedule.py tests/test_uninstall_schedule.py tests/test_resources_packaging.py -x -q` → 48 passed.
- `git status` after both commits: clean (only `.claude/` untracked, which is the worktree-agent harness folder).
- 2 v1 PS files deleted (verifiable via `git log --diff-filter=D --name-only`).
- 1 new Pester file created.
- 5 files modified.

### Wave 0 → GREEN matrix (this plan)

| Wave 0 RED test | Status after Plan 04 |
|------------------|---------------------|
| install-schedule subparser registered | GREEN (subparser added) |
| uninstall-schedule subparser registered | GREEN (subparser added) |
| `main(["install-schedule"])` reaches `cmd_install_schedule` | GREEN (dispatch wired) |
| `main(["uninstall-schedule"])` reaches `cmd_uninstall_schedule` | GREEN (dispatch wired) |
| test_resources.py token assertions for `{{WORK_JOURNAL_EXE}}` | GREEN |
| test_resources.py regression guard `{{REPO_ROOT}} not in text` | GREEN |
| Plan 03 install_schedule + uninstall_schedule unit tests | GREEN |
| Plan 02 packaged-resource read tests (`test_resources_packaging.py`) | GREEN |

All 8 Wave 0 RED tests now GREEN.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 — Bug] Hardened `tests/conftest.py::auto_pipx_env` fixture**
- **Found during:** Task 1 (running `pytest tests/test_install_schedule.py -x -q`).
- **Issue:** The Plan-01 fixture iterates `("work_journal.cli.install_schedule.shutil", "work_journal.cli.uninstall_schedule.shutil")` and calls `monkeypatch.setattr(f"{module_path}.which", fake_which, raising=False)`. The pre-import gate only checks that the parent module exists — but `uninstall_schedule.py` (Plan 03) intentionally does NOT import `shutil` (it has no shell-out to non-PS binaries). `monkeypatch.setattr` with a dotted path attempts to *import* the target as a module before falling back to attribute lookup; for `work_journal.cli.uninstall_schedule.shutil`, that import fails with `ImportError: No module named 'work_journal.cli.uninstall_schedule.shutil'; 'work_journal.cli.uninstall_schedule' is not a package`, and `raising=False` does not suppress this — it only suppresses the missing-final-attribute path. Result: every test using `auto_pipx_env` errored during fixture setup.
- **Fix:** Wrapped the `monkeypatch.setattr` call in `try / except ImportError: continue`, paralleling the upstream `import_module` guard. Tests that target install_schedule (which DOES import shutil) get the override; tests that hit uninstall_schedule see no shutil at all and don't need the override.
- **Files modified:** `tests/conftest.py`
- **Commit:** included in `feat(08-04): wire install-schedule + uninstall-schedule subcommands` (4b480b4).

### Auth Gates

None. No interactive auth was required for this plan.

### Other Notes

- The plan suggested either deleting `scripts/tests/Uninstall.Tests.ps1` or retargeting it. Retargeting was chosen: the D-11/D-12 destructive-operation regression guards (no Remove-Item against state.json / OneDrive / logs / no Uninstall-Module / no `az logout`) remain valuable even after the v1 wrapper deletion, and now also enforce the SCHED-04 "nothing to remove" contract on the packaged uninstall-tasks.ps1.

## Commits

- `4b480b4` — feat(08-04): wire install-schedule + uninstall-schedule subcommands
- `91fb05a` — chore(08-04): delete v1 PS installer + retarget Pester smokes to packaged scripts

## Manual-Only Verifications Still Pending

Per 08-VALIDATION.md "Manual-Only Verifications" (gated to `/gsd-verify-work` on Mihir's laptop):

- `Invoke-Pester scripts/tests/install-tasks.Tests.ps1` — 5 contract Its pass.
- `Invoke-Pester scripts/tests/Wrappers.Tests.ps1` — D-B3 token-rewrite assertions pass against packaged templates.
- `Invoke-Pester scripts/tests/Uninstall.Tests.ps1` — retargeted safety contract passes against packaged uninstall-tasks.ps1.
- `work-journal install-schedule` on the laptop registers both `\WorkJournal\Daily` and `\WorkJournal\Heartbeat`; `taskschd.msc` shows them.
- `work-journal uninstall-schedule` removes both tasks idempotently (and again on the second invocation reports "nothing to remove").

All 6 REQ-IDs (CWD-04, SCHED-01..05) now have GREEN unit-test coverage; only the on-laptop manual smokes remain.

## Self-Check: PASSED

Verified files exist:
- FOUND: src/work_journal/cli/__init__.py (modified — both subparsers + dispatch present)
- FOUND: tests/test_resources.py (modified — {{WORK_JOURNAL_EXE}} assertions present)
- FOUND: tests/conftest.py (modified — try/except wrap around monkeypatch.setattr)
- FOUND: scripts/tests/install-tasks.Tests.ps1 (created — 5 It blocks)
- FOUND: scripts/tests/Wrappers.Tests.ps1 (modified — packaged-template target, D-B3 assertions)
- FOUND: scripts/tests/Uninstall.Tests.ps1 (modified — retargeted at uninstall-tasks.ps1)
- MISSING (as expected, deleted): scripts/install.ps1
- MISSING (as expected, deleted): scripts/uninstall.ps1

Verified commits exist:
- FOUND: 4b480b4 (feat(08-04): wire install-schedule + uninstall-schedule subcommands)
- FOUND: 91fb05a (chore(08-04): delete v1 PS installer + retarget Pester smokes to packaged scripts)

Full pytest suite: 384 passed, 1 warning (pre-existing).
