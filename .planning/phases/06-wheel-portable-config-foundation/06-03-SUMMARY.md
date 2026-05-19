---
phase: 06-wheel-portable-config-foundation
plan: 03
subsystem: packaging/resources
tags: [importlib.resources, packaging, wheel, prompt-loader, ps-templates]
requires:
  - work_journal package layout (pre-existing)
provides:
  - work_journal.resources package (new)
  - work_journal.resources.scripts package containing PS wrapper templates
  - work_journal.summarize.prompts package marker
  - importlib.resources-based loader for the daily Copilot prompt
affects:
  - src/work_journal/summarize/prompt.py (loader migration)
  - scripts/ (old PS templates removed)
tech_stack:
  added: [importlib.resources (stdlib)]
  patterns: [resource-via-importlib, package-marker docstring, parametrized pytest, monkeypatch.chdir for cwd-independence]
key_files:
  created:
    - src/work_journal/resources/__init__.py
    - src/work_journal/resources/scripts/__init__.py
    - src/work_journal/resources/scripts/run-daily.ps1.template
    - src/work_journal/resources/scripts/run-heartbeat.ps1.template
    - src/work_journal/summarize/prompts/__init__.py
    - tests/test_resources.py
  modified:
    - src/work_journal/summarize/prompt.py
  removed:
    - scripts/run-daily.ps1.template
    - scripts/run-heartbeat.ps1.template
decisions:
  - D-07 implemented: PS wrapper templates live under src/work_journal/resources/scripts/
  - D-08 implemented: prompt loader uses importlib.resources.files(...).joinpath(...).read_text(...)
  - D-01 spirit honored: cutover-clean removal of old scripts/run-*.ps1.template
metrics:
  duration: ~12m
  completed: 2026-05-18
  tasks_completed: 2
  tests_added: 6
  full_suite_pass: 281/281
---

# Phase 6 Plan 03: Resources & importlib.resources Loader — Summary

Relocated PowerShell wrapper templates into the `work_journal.resources.scripts` package, added the `work_journal.summarize.prompts` package marker, and migrated the Copilot daily-prompt loader off `Path(__file__).parent` onto `importlib.resources`. Foundation for SC #5 (pipx-installed wheel runs without a source checkout) is now in place.

## What Shipped

- `src/work_journal/resources/__init__.py` + `src/work_journal/resources/scripts/__init__.py` — package markers for the new resources tree.
- `src/work_journal/resources/scripts/run-daily.ps1.template` and `run-heartbeat.ps1.template` — byte-for-byte relocations of the prior `scripts/` templates (verified via `diff` before deletion).
- `src/work_journal/summarize/prompts/__init__.py` — disambiguates `importlib.resources.files("work_journal.summarize.prompts")` lookups (removes namespace-package ambiguity).
- `src/work_journal/summarize/prompt.py` — `_PROMPT_PATH` constant and `Path(__file__).parent` lookup replaced with `importlib.resources.files("work_journal.summarize.prompts").joinpath("daily_v1.txt").read_text(encoding="utf-8")`. Stale `from pathlib import Path` import removed.
- `tests/test_resources.py` — 6 tests covering (a) `_load_template()` content, (b) cwd-independence via `monkeypatch.chdir(tmp_path)`, (c) source-level grep gate that `Path(__file__).parent` is gone from `prompt.py`, (d) parametrized PS-template load via `importlib.resources` for both daily and heartbeat templates, (e) PS-template cwd-independence.
- `scripts/run-daily.ps1.template` and `scripts/run-heartbeat.ps1.template` — deleted (cutover-clean per D-01 spirit; install.ps1 v1 is superseded by Phase 8).

## Commits

| Task | Commit | Description |
|------|--------|-------------|
| 1 | `33e85ae` | feat(06-03): relocate PS templates into work_journal.resources.scripts |
| 2 (RED) | `311c1ec` | test(06-03): add failing test for importlib.resources prompt/PS template loading |
| 2 (GREEN) | `c50f26b` | feat(06-03): migrate prompt loader to importlib.resources (D-08) |

## Verification

- `python -c "import importlib.resources; assert importlib.resources.files('work_journal.resources.scripts').joinpath('run-daily.ps1.template').is_file(); assert importlib.resources.files('work_journal.resources.scripts').joinpath('run-heartbeat.ps1.template').is_file(); assert importlib.resources.files('work_journal.summarize.prompts').joinpath('daily_v1.txt').is_file()"` — passes.
- `pytest tests/test_resources.py -x -v` — 6 passed.
- `pytest -x` (full suite) — **281 passed**. No regressions.
- `grep -rn "Path(__file__).parent" src/work_journal/ | grep -v test` — empty. (The remaining `__file__` usage in `obs/logging.py` is log-dir resolution, not runtime-resource loading; out of scope per plan.)
- Byte-for-byte equivalence of relocated PS templates verified via `diff` against originals before deletion (both `DAILY-MATCH` and `HEARTBEAT-MATCH`).

## Deviations from Plan

**1. [Rule 1 - Bug] Test grep gate tripped on docstring containing the forbidden token literally**
- **Found during:** Task 2 GREEN attempt #1
- **Issue:** The new `_load_template` docstring originally read "replaces the prior `` `Path(__file__).parent / "prompts"` `` lookup", embedding the exact substring the source-level grep gate forbids. The test strips `#` comments but not docstrings, so the gate failed even though the runtime code was correct.
- **Fix:** Rephrased the docstring to "replaces the prior Path-based lookup (`__file__`-relative join into the `prompts/` directory)" so it conveys the migration without including the forbidden literal substring. The plan's stated acceptance criteria (`grep -n "Path(__file__).parent" src/work_journal/summarize/prompt.py | grep -v '^#'` returns empty) is now satisfied.
- **Files modified:** `src/work_journal/summarize/prompt.py`
- **Commit:** rolled into `c50f26b`

No other deviations.

## Notes for Downstream Phases

- **Phase 8 (install-schedule)** consumes the new loader API: `importlib.resources.files("work_journal.resources.scripts").joinpath("run-daily.ps1.template").read_text(encoding="utf-8")` returns the template ready for `{{REPO_ROOT}}` / `{{COPILOT_DIR}}` substitution. The same shape works for `run-heartbeat.ps1.template`.
- **Wheel-packaging verification (D-10)** was not run in this plan — the `python -m build` + `unzip -l dist/*.whl | grep -E '(daily_v1.txt|\.ps1\.template)'` check belongs to the wheel-build plan (06-01 or 06-05 depending on phase split). All three resource files live under `src/work_journal/` (a package source), so hatchling should pick them up by default per pyproject.toml `[tool.hatch.build.targets.wheel] packages = ["src/work_journal"]`. If the smoke test in that plan shows them missing from the wheel, add the explicit `force-include` block documented in `06-PATTERNS.md` lines 444-449.
- **Editable-install gotcha:** the worktree's `work_journal` was resolving to the main-repo path (not the worktree) until the test run set `PYTHONPATH="$(pwd)/src"`. This is a worktree-execution artifact only; the wheel + pipx flow is unaffected.

## Self-Check: PASSED

- File `src/work_journal/resources/__init__.py` — FOUND
- File `src/work_journal/resources/scripts/__init__.py` — FOUND
- File `src/work_journal/resources/scripts/run-daily.ps1.template` — FOUND
- File `src/work_journal/resources/scripts/run-heartbeat.ps1.template` — FOUND
- File `src/work_journal/summarize/prompts/__init__.py` — FOUND
- File `tests/test_resources.py` — FOUND
- File `scripts/run-daily.ps1.template` — MISSING (intentional; cutover-clean per D-01)
- File `scripts/run-heartbeat.ps1.template` — MISSING (intentional; cutover-clean per D-01)
- Commit `33e85ae` — FOUND
- Commit `311c1ec` — FOUND
- Commit `c50f26b` — FOUND
