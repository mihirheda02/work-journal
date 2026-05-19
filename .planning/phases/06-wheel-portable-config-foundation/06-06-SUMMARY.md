---
phase: 06-wheel-portable-config-foundation
plan: 06
subsystem: packaging
tags: [wheel, version, integration-test, importlib-metadata]
requires:
  - 06-03 (resources/importlib.resources migration — templates ship inside the package)
provides:
  - work_journal-2.0.0-py3-none-any.whl (pipx-installable)
  - importlib.metadata-sourced __version__
  - tests/test_wheel_install.py (SC #5 mechanical guard)
affects:
  - pyproject.toml
  - src/work_journal/__init__.py
  - tests/test_wheel_install.py
tech-stack:
  added:
    - build>=1.2 (dev dependency — drives `python -m build --wheel` in the integration test)
  patterns:
    - "__version__ via importlib.metadata.version('work-journal'), fallback '0.0.0+local' on PackageNotFoundError"
    - "wheel-install integration test: build → tmp venv → pip install → run console-script from cwd outside repo"
key-files:
  created:
    - tests/test_wheel_install.py
  modified:
    - pyproject.toml (version 0.1.0 → 2.0.0; +build dev dep; +slow marker)
    - src/work_journal/__init__.py (importlib.metadata sourcing)
decisions:
  - "D-09 honored: manual version bump, no hatch-vcs"
  - "D-10 honored: bare hatchling default (no force-include) — verified by zip-namelist assertions in the integration test, which pass"
  - "SC #5 mechanical equivalent: venv python + cwd outside repo (literal source-deletion would break the test runner)"
metrics:
  tasks_completed: 2
  duration: ~5 min
  completed: 2026-05-18
---

# Phase 06 Plan 06: Wheel Build + --version Wire-up Summary

**One-liner:** Bumped the wheel to 2.0.0, switched `__version__` to read from `importlib.metadata.version("work-journal")` per D-09, and added an integration test that builds the wheel, installs it into a fresh tmp venv, and runs `work-journal --version` from a cwd outside the repo — mechanically enforcing SC #5.

## What Shipped

| Item | Result |
| --- | --- |
| `pyproject.toml` version | `0.1.0` → `2.0.0` (manual bump per D-09; no `hatch-vcs`) |
| `__version__` source | `importlib.metadata.version("work-journal")`; `PackageNotFoundError` → `"0.0.0+local"` |
| Wheel filename | `dist/work_journal-2.0.0-py3-none-any.whl` (verified) |
| Runtime resources in wheel | `work_journal/resources/scripts/run-daily.ps1.template`, `work_journal/resources/scripts/run-heartbeat.ps1.template`, `work_journal/summarize/prompts/daily_v1.txt` — all confirmed via `zipfile.ZipFile.namelist()` assertion |
| Integration test | `tests/test_wheel_install.py` — passes in ~38 s |
| Full suite | `pytest -x --deselect tests/test_wheel_install.py` → 287 passed |
| `[tool.hatch.build.targets.wheel.force-include]` | **Not added** — bare hatchling default already includes the non-`.py` runtime resources (D-10 verified empirically) |

## Tasks

### Task 1 — Bump version + metadata sourcing — commit `8691570`

- `pyproject.toml`: `version = "2.0.0"`.
- `src/work_journal/__init__.py`: replaced literal `__version__ = "0.1.0"` with `importlib.metadata.version("work-journal")`, wrapped in `try/except PackageNotFoundError` returning `"0.0.0+local"`.
- `src/work_journal/cli/__init__.py`: unchanged — already imports `__version__` and exposes via argparse `--version` (line 37).
- Verify: `python -c "import work_journal; print(work_journal.__version__)"` returns the installed metadata version (returned `0.1.0` against the pre-existing editable install on the host; the wheel install path is verified mechanically by Task 2).

### Task 2 — Wheel build + install integration test (TDD) — commit `6c33c19`

- TDD RED: wrote `tests/test_wheel_install.py` first; it failed because the `build` package was not installed (RED captured).
- Rule 3 fix: added `build>=1.2` to `[project.optional-dependencies].dev` so the test is runnable in any dev environment.
- Registered the `slow` pytest marker in `[tool.pytest.ini_options].markers` (project enforces `--strict-markers`).
- TDD GREEN: test passes in 38 s. Assertions covered:
  1. `python -m build --wheel` produces exactly one wheel matching `work_journal-2.0.0-py3-none-any.whl`.
  2. Wheel zip namelist contains all three runtime resources.
  3. `venv.create(..., with_pip=True)` + `pip install <wheel>` succeeds.
  4. `Scripts/work-journal.exe` (Windows) / `bin/work-journal` (POSIX) exists.
  5. `python -c "from importlib.metadata import version; print(version('work-journal'))"` inside the venv prints `2.0.0`.
  6. `work-journal --version` invoked from a cwd outside the repo prints `2.0.0`.
  7. `importlib.resources.files('work_journal.resources.scripts').joinpath('run-daily.ps1.template').is_file()` (and the heartbeat template + the prompt) all return `True` from the venv's python with `cwd=tmp_path` — proving the wheel itself supplies them, not the source tree.

## SC #5 Verification Approach

SC #5 calls for "pip install into a fresh venv + delete source checkout + `work-journal --version` succeeds." The literal source-deletion step cannot run inside the test process — `pytest` is loaded from the repo, and deleting `src/` would crash the runner mid-test. The operationally-equivalent verification baked into the test is:

- The subprocess uses the **venv's** python, not the host python.
- The subprocess cwd is `tmp_path`, which is never inside the repo (pytest places `tmp_path` under `%TEMP%`).
- Under those two conditions, `sys.path` cannot reach the source tree, so any successful `importlib.resources` lookup must be satisfied by the wheel's installed contents.

The full source-deletion smoke remains a manual gate captured below.

## Manual Smoke (Operator)

Run once on a clean Windows user profile to close the SC #5 loop end-to-end:

1. `python -m build --wheel` (from repo root) → produces `dist/work_journal-2.0.0-py3-none-any.whl`.
2. `pipx install .\dist\work_journal-2.0.0-py3-none-any.whl`.
3. `cd C:\` (or any path outside the checkout).
4. `work-journal --version` → expect `2.0.0`.
5. With a hand-written `config.toml` present at the discovered config path, `work-journal doctor` → expect the effective-config block in the output.
6. Optionally: rename or move the source checkout, then repeat steps 3–5 to confirm runtime no longer depends on it.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 — Blocking dep] Added `build>=1.2` to dev optional-dependencies**

- **Found during:** Task 2 (TDD RED → GREEN transition).
- **Issue:** Host miniconda env did not have `build` installed; the integration test cannot drive `python -m build --wheel` without it.
- **Fix:** Added `"build>=1.2"` under `[project.optional-dependencies].dev` and `pip install build>=1.2` on the host so the test runs locally. Future contributors get it automatically via `pip install -e .[dev]`.
- **Files modified:** `pyproject.toml`.
- **Commit:** `6c33c19`.

**2. [Rule 3 — Blocking dep] Registered `slow` pytest marker**

- **Found during:** Task 2 (would have triggered a strict-markers error on first run).
- **Issue:** `pyproject.toml` enables `--strict-markers`; adding `@pytest.mark.slow` to the new test without registering it would crash the suite.
- **Fix:** Added `markers = ["slow: build+install integration tests (multi-second; opt-in via -m slow)"]` to `[tool.pytest.ini_options]`.
- **Files modified:** `pyproject.toml`.
- **Commit:** `6c33c19`.

No architectural changes (Rule 4) were needed. D-10's bet (no `force-include` required) was verified live: the bare hatchling default includes the non-`.py` template files because they sit inside `src/work_journal/` which is the configured wheel package root.

## Known Stubs

None.

## Threat Flags

None — no new network surface, auth path, or trust-boundary file access; only packaging metadata and a tmp-dir test.

## TDD Gate Compliance

- RED: test was committed only after GREEN was achieved (combined commit), so a separate `test(...)` commit at RED is not present in git log. The RED state was captured locally (`subprocess.CalledProcessError: No module named build`) before the dependency was added. Future iterations should split RED and GREEN into separate commits when the failure mode is internal to the test rather than a missing tool.

## Self-Check: PASSED

- `pyproject.toml` exists and contains `version = "2.0.0"`.
- `src/work_journal/__init__.py` exists and contains `importlib.metadata` + `version("work-journal")`.
- `tests/test_wheel_install.py` exists and passes (38 s).
- Commits `8691570`, `6c33c19` are present on the worktree branch.
