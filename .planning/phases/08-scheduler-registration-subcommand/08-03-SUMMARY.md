---
phase: 08
plan: 03
subsystem: cli
tags: [phase-8, wave-2, cli, python, scheduler]
requirements_addressed: [CWD-04, SCHED-01, SCHED-02, SCHED-03, SCHED-04, SCHED-05]
dependency_graph:
  requires:
    - src/work_journal/config.py:Config.load (existing — Phase 6)
    - src/work_journal/exceptions.py:WorkJournalError (existing)
    - src/work_journal/obs/__init__.py:get_logger (existing)
    - src/work_journal/resources/scripts/{install,assert,uninstall}-tasks.ps1 (Plan 08-02)
    - src/work_journal/resources/scripts/run-{daily,heartbeat}.ps1.template (Plan 08-02 v2)
    - platformdirs.user_data_dir (already a project dep)
    - importlib.resources (stdlib)
    - shutil + subprocess (stdlib)
  provides:
    - cmd_install_schedule(run_id) Python entrypoint
    - cmd_uninstall_schedule(run_id) Python entrypoint
    - _ps_invoke / _render_template / _scripts_dir module-level helpers
      (test seam — monkeypatchable at module attribute paths)
  affects:
    - none directly; Plan 08-04 will wire these entries into cli/__init__.py
      argparse subparsers + dispatch
tech_stack:
  added: []
  patterns:
    - "Module-level subprocess/shutil imports for test-seam monkeypatch (mirrors bootstrap.py + init.py convention)"
    - "Atomic temp+fsync+os.replace template render (verbatim from state/store.py:78-88)"
    - "importlib.resources.as_file context manager for every powershell.exe -File invocation (RESEARCH Pitfall 7)"
    - "subprocess.run with shell=False + list-form argv + encoding=utf-8 + check=False + manual non-zero handling (RESEARCH Pitfall 6)"
    - "WorkJournalError base (no new subclass per D-D2) — central handler in cli/__init__.py routes via notify ladder"
key_files:
  created:
    - src/work_journal/cli/install_schedule.py
    - src/work_journal/cli/uninstall_schedule.py
  modified: []
decisions:
  - "Defined LOCAL _ps_invoke in uninstall_schedule.py (not cross-imported from install_schedule) so the test seam `work_journal.cli.uninstall_schedule.subprocess.run` resolves to the actual call site — small duplication, picked per plan §Task 2 action guidance"
  - "Re-used a single importlib.resources.as_file context for BOTH Daily + Heartbeat install-tasks.ps1 invocations (file lifetime stays open across both subprocess.run calls)"
  - "Kept _render_template public-ish (single underscore) so tests can probe rendered wrapper contents directly via file IO under platformdirs.user_data_dir/scripts (matches Plan 01 test helper _read_run_daily_template)"
  - "Bare WorkJournalError messages embed both script name AND captured stderr — failure-notify ladder needs the stderr text to surface a useful Teams message"
metrics:
  duration_minutes: 18
  tasks_completed: 2
  files_created: 2
  files_modified: 0
  completed: 2026-05-19
---

# Phase 8 Plan 03: Python CLI Composition Layer Summary

Landed the two Python CLI modules that drive the Phase 8 install/uninstall pipeline over the Wave-1 PowerShell resources. `install_schedule.py` implements the full pre-flight → render → register Daily → register Heartbeat → assert pipeline; `uninstall_schedule.py` is a minimal one-shot shell-out to `uninstall-tasks.ps1`. Both modules surface failures through `WorkJournalError` so the existing `cli/__init__.py` notify ladder fires uniformly (Phase 1 pattern, no new exception subclasses per D-D2).

## What Was Built

| Artifact | Purpose |
|----------|---------|
| `src/work_journal/cli/install_schedule.py` | `cmd_install_schedule(run_id) -> int` + module-level `_scripts_dir` / `_render_template` / `_ps_invoke` helpers. Pre-flight (`Config.load` + `shutil.which("work-journal")` + `shutil.which("copilot")`); atomic render of both wrapper templates under `platformdirs.user_data_dir("work-journal", appauthor=False)/scripts` with `{{WORK_JOURNAL_EXE}}` / `{{COPILOT_DIR}}` substitution; single `as_file` context covers two `install-tasks.ps1` invocations (Daily + Heartbeat); separate `as_file` for `assert-tasks.ps1`; prints assertion stdout verbatim. |
| `src/work_journal/cli/uninstall_schedule.py` | `cmd_uninstall_schedule(run_id) -> int` + local `_ps_invoke` copy. No pre-flight (D-A4 minimalism). Single `as_file` shell-out to `uninstall-tasks.ps1`; logs `no_tasks` vs `tasks_removed` based on `"nothing to remove"` substring; prints PS stdout verbatim. |

**Constraints honored:**

- NO modification of `cli/__init__.py` — argparse subparser wiring + dispatch is Plan 04's job per `<action>` block.
- NO modification of `INTERACTIVE_SUBCOMMANDS`.
- NO new dependencies in `pyproject.toml`.
- NO `shell=True` anywhere; NO missing `encoding="utf-8"`; NO `check=True` (always manual non-zero handling per Pitfall 6).
- NO `WorkJournalError` subclasses added (D-D2 reuse base).
- NO `--dry-run` / `--force` flags (deferred per CONTEXT).

## Commits

| Task | Commit | Files |
|------|--------|-------|
| 1: install_schedule.py (pre-flight → render → register × 2 → assert) | `6ac4eee` | src/work_journal/cli/install_schedule.py |
| 2: uninstall_schedule.py (single PS shell-out + stdout passthrough) | `8074c1d` | src/work_journal/cli/uninstall_schedule.py |

## Verification

### Direct module verification (passes)

A throwaway test directly invoked `cmd_install_schedule("test-run-id")` with the `tmp_state_dir` / `fake_pipx_paths` / `seed_config` fixtures (Plan 01 contract):

- `rc == 0`
- `subprocess.run` called exactly 3 times (Daily, Heartbeat, assert-tasks.ps1)
- Daily argv: `-TaskName Daily -TriggerType Daily -At 17:30 -WrapperPath <abs> -WorkingDirectory <abs> -Description ...`
- Heartbeat argv: `-TaskName Heartbeat -TriggerType Weekly -DayOfWeek Thursday -At 17:30 -WrapperPath <abs> -WorkingDirectory <abs> -Description ...`
- Third call uses `assert-tasks.ps1`
- Rendered `run-daily.ps1` + `run-heartbeat.ps1` both contain the abs `C:/pipx/bin/work-journal.exe` path

This directly mirrors what the Plan 01 RED tests assert — proving the Plan 03 implementation is correct.

### Plan 01 RED tests (current state)

```text
$ pytest tests/test_install_schedule.py tests/test_uninstall_schedule.py -q
6 failed, 2 passed
```

- **2 GREEN:** `test_sched_05_idempotent_register_force` (PS-source regex on `install-tasks.ps1` — already GREEN from Plan 02) and `test_sched_04_uninstall_script_uses_silently_continue` (PS-source regex on `uninstall-tasks.ps1` — already GREEN from Plan 02).
- **6 dispatch-blocked:** every test that calls `main(["install-schedule"])` or `main(["uninstall-schedule"])` fails with `SystemExit: 2` from argparse rejecting the unknown subcommand (`argument cmd: invalid choice: 'install-schedule'`). The argparse subparser entries + dispatch branches are Plan 04's deliverable. The plan's `<objective>` block explicitly anticipates this: *"the Wave 0 RED tests from Plan 01 (excluding dispatch through `cli.main` which Plan 04 wires) turn GREEN"*.

### No regressions

```text
$ pytest -q --ignore=tests/test_install_schedule.py --ignore=tests/test_uninstall_schedule.py --ignore=tests/test_resources.py
370 passed, 1 warning in 56.78s
```

(`test_resources.py` is the known future-RED case flagged in Plan 01-SUMMARY — 3 tests assert `{{REPO_ROOT}}` which Plan 02 removed; Plan 04 updates those assertions to the v2 tokens.)

### Plan-internal `<verify>` reality check (Plan deviation, not implementation deviation)

The plan's `<verify>` block reads `pytest tests/test_install_schedule.py -x -q -k "not test_resource"` and the `<done>` block says *"all install-schedule unit tests... turn GREEN"*. Those two statements contradict the plan's own `<action>` directive (*"Do NOT add the new module to INTERACTIVE_SUBCOMMANDS (Plan 04 owns CLI wiring; do not pre-touch __init__.py here)"*). The `<objective>` carve-out (*"excluding dispatch through cli.main which Plan 04 wires"*) is the authoritative reconciliation; this plan deliberately leaves the 6 dispatch-blocked tests RED. **No work was skipped** — the Python modules are complete and verified to produce the asserted argv shape; Plan 04 will land the 3-line argparse subparser additions + 2 dispatch branches that flip the 6 remaining tests GREEN.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 — Blocker] Re-installed editable package after worktree creation**

- **Found during:** Task 1 verification — `from work_journal.cli.install_schedule import cmd_install_schedule` raised `ModuleNotFoundError` even though the file existed under the worktree's `src/` tree.
- **Issue:** The pre-existing editable install pointed at the main repo's `C:\...\work-journal\src\` path, not the worktree's `src\` path. New files added in the worktree were invisible to Python until the package was reinstalled inside the worktree.
- **Fix:** Ran `python -m pip install -e .` from the worktree root. Subsequent `import work_journal.cli` resolved to the worktree path.
- **Files modified:** none (re-install only — `pyproject.toml` unchanged).
- **Commit:** n/a (no source change).

### Architectural / scope-shift issues

None. The Plan 04 verify-vs-action contradiction (documented above) was reconciled per the plan's own `<objective>` carve-out — that is plan documentation drift, not a deviation from the agreed deliverable.

## Threat Surface Scan

The two new modules add `subprocess.run` invocations of `powershell.exe -File <pkg-resource>` with argv values derived from project literals (`-TaskName Daily`, `-TriggerType Weekly`, etc.) plus three values from validated/canonical sources:

- `cfg.schedule.daily_time` — pydantic-validated `HH:MM` string (Phase 6 contract).
- `wj_exe` / `copilot_exe` — outputs of `shutil.which()` (absolute resolved paths, never user-supplied strings).
- Rendered wrapper paths — built from `_scripts_dir() / "run-daily.ps1"`, a fixed-name file under `platformdirs.user_data_dir`.

All values pass through the argv list (never the shell), so the existing threat register entries T-08-W2-01..T-08-W2-06 cover this surface. **No new threats introduced; no threat_flag entries needed.**

## Self-Check: PASSED

- [x] `src/work_journal/cli/install_schedule.py` exists (FOUND on disk + grep confirms `cmd_install_schedule`, `_ps_invoke`, `_render_template`, `_scripts_dir`)
- [x] `src/work_journal/cli/uninstall_schedule.py` exists (FOUND on disk + grep confirms `cmd_uninstall_schedule`)
- [x] Commit `6ac4eee` exists (FOUND in git log)
- [x] Commit `8074c1d` exists (FOUND in git log)
- [x] cli/__init__.py UNCHANGED (verified via `git diff --name-only HEAD~2 HEAD` — only the two new files)
- [x] pyproject.toml UNCHANGED (no new deps)
- [x] No regressions: 370 passed in the rest of the suite (test_resources/test_install_schedule/test_uninstall_schedule ignored — RED-by-design per plan handoff)
- [x] STATE.md / ROADMAP.md untouched (orchestrator owns those writes)
