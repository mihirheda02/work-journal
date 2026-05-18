---
phase: 01-foundation
plan: 01
subsystem: scaffold
tags: [python, scaffold, packaging]
requires: []
provides:
  - work_journal package importable
  - WorkJournalError + 4 leaf exception classes
  - Config dataclass + from_env
  - load_dotenv_if_present (stdlib .env parser)
  - tests/conftest.py fixtures (tmp_state_dir, frozen_clock, fake_onedrive)
  - 7 collected pytest stub modules
  - work-journal console script entry point (DEPLOY-01)
affects: []
tech_stack:
  added:
    - msal==1.36.0
    - msal-extensions==1.3.1
    - httpx==0.28.1
    - tenacity==9.1.4
    - structlog==25.5.0
    - platformdirs==4.9.6
    - pydantic>=2.0,<3.0
    - python-dateutil>=2.9
    - pytest>=8.0 (dev)
    - respx>=0.21 (dev)
    - pytest-cov>=5.0 (dev)
    - freezegun>=1.5 (dev)
    - ruff>=0.6 (dev)
  patterns:
    - hatchling build backend with src layout
    - pyproject.toml console_scripts entry point
    - frozen @dataclass for immutable config
key_files:
  created:
    - pyproject.toml
    - .gitignore
    - .env.example
    - README.md
    - uv.lock
    - src/work_journal/__init__.py
    - src/work_journal/exceptions.py
    - src/work_journal/config.py
    - tests/__init__.py
    - tests/conftest.py
    - tests/test_auth.py
    - tests/test_journal.py
    - tests/test_state.py
    - tests/test_notify.py
    - tests/test_cli.py
    - tests/test_logging.py
    - tests/test_timewindow.py
  modified: []
decisions:
  - No python-dotenv dep — config.load_dotenv_if_present implements minimal stdlib parser (RESEARCH Open Question #1)
  - hatchling build backend (modern, no setup.py)
  - src/ layout (prevents accidental imports of in-repo source during test runs)
  - uv.lock committed for reproducible installs across machines
metrics:
  duration: ~6 min
  completed: 2026-05-08
  tasks: 3
  files_created: 17
requirements:
  - DEPLOY-01
---

# Phase 01 Plan 01: Project Scaffold Summary

Stood up the installable Python package skeleton: locked-version `pyproject.toml` with the `work-journal` console script entry, importable `work_journal/` source tree under `src/`, exception class hierarchy used by every downstream subsystem, stdlib config loader, shared pytest fixtures, and 7 collected-but-empty test modules — one per Phase 1 subsystem — that downstream plans will populate.

## What Was Built

### Packaging (Task 1-01-01 — commit `f9342bd`)
- `pyproject.toml` with exact-pinned runtime deps (msal 1.36.0, msal-extensions 1.3.1, httpx 0.28.1, tenacity 9.1.4, structlog 25.5.0, platformdirs 4.9.6) plus floor-pinned `pydantic>=2.0,<3.0` and `python-dateutil>=2.9`. Dev extras: pytest, respx, pytest-cov, freezegun, ruff.
- `[project.scripts] work-journal = "work_journal.cli:main"` registers the console entry point. `cli.main` does not yet exist — that is intentional and per-plan: DEPLOY-01 only requires the registration; Plan 06 wires the function.
- Hatchling build backend with `[tool.hatch.build.targets.wheel] packages = ["src/work_journal"]`.
- `[tool.pytest.ini_options]`: `testpaths=["tests"]`, `pythonpath=["src"]`, `addopts="-ra --strict-markers"`.
- `[tool.ruff]`: line-length 100, target py312, lint select E/F/I/B/UP.
- `.gitignore`: standard Python ignores + `.env`, `.coverage`, `htmlcov/`.
- `.env.example`: three keys (`WORK_JOURNAL_TENANT_ID`, `WORK_JOURNAL_CLIENT_ID`, `WORK_JOURNAL_ADO_ORG`) — no values.
- `uv.lock`: committed for reproducibility (`uv sync --extra dev` produced it).
- `README.md`: minimal placeholder so hatchling build can succeed (it requires the readme file referenced in pyproject).

### Package + exceptions (Task 1-01-02 — commit `e35aaf7`)
- `src/work_journal/__init__.py`: package marker, `__version__ = "0.1.0"`.
- `src/work_journal/exceptions.py` defines:
  - `WorkJournalError(Exception)` — base
  - `AuthExpired` — MSAL silent refresh failed → run `work-journal bootstrap`
  - `StateSchemaMismatch` — state.json schema_version drift → delete + rebootstrap (no silent migration per D-03)
  - `OneDriveOffline` — `%OneDriveCommercial%` unset or path inaccessible
  - `SummarizerUnavailable` — Copilot CLI subprocess failure (declared here for stable import path; consumed in Phase 3)

  Downstream import path: `from work_journal.exceptions import AuthExpired, StateSchemaMismatch, OneDriveOffline, SummarizerUnavailable, WorkJournalError`.

### Config + tests scaffold (Task 1-01-03 — commit `530ac9b`)
- `src/work_journal/config.py`:
  - `Config` — frozen `@dataclass` with `tenant_id`, `client_id`, `ado_org`.
  - `Config.from_env(env: dict[str,str] | None = None) -> Config` — defaults to `os.environ`; raises `ConfigError` (subclass of `WorkJournalError`) listing all missing keys in one message. Accepting an injected `env` dict is the test seam — no monkeypatching of `os.environ` required.
  - `load_dotenv_if_present(path: Path | None = None) -> dict[str,str]` — stdlib parser; reads `.env` from CWD if it exists; supports `KEY=value`, `#` comments, blank lines, single/double-quoted values; never mutates `os.environ`; returns merged dict where `os.environ` wins on conflicts.
- `tests/conftest.py` fixtures (signatures stable for downstream consumers):
  - `tmp_state_dir(tmp_path, monkeypatch) -> Path` — creates `tmp_path/appdata` + `tmp_path/logs`, monkeypatches `platformdirs.user_data_dir` and `platformdirs.user_log_dir` to return them.
  - `frozen_clock() -> Callable[[], datetime]` — returns a lambda that always yields `2026-05-07T17:30:00+00:00`. Pass into any module that accepts a `clock=` injectable.
  - `fake_onedrive(tmp_path, monkeypatch) -> Path` — creates `tmp_path/OneDrive_Commercial`, sets `OneDriveCommercial` env var.
- 7 stub test modules — each contains exactly one `test_placeholder_*()` returning `assert True` so pytest collects them. Downstream plans replace bodies:
  - `tests/test_auth.py` ← Plan 02
  - `tests/test_journal.py` ← Plan 03
  - `tests/test_state.py`, `tests/test_timewindow.py` ← Plan 04
  - `tests/test_notify.py` ← Plan 05
  - `tests/test_cli.py` ← Plan 06
  - `tests/test_logging.py` ← Plan 07

## Key Decisions

- **No `python-dotenv` dependency.** Per RESEARCH Open Question #1, config loading uses a 15-line stdlib parser in `config.py`. Reasoning: one less transitive dep, behavior is trivial to read, no runtime mutation of `os.environ` (fixture-friendly).
- **`hatchling` build backend.** Modern, zero-config for src layouts; recommended in Python 2026 packaging guides.
- **`src/` layout.** Prevents accidental import of un-installed source during pytest collection — pytest's `pythonpath=["src"]` opt-in is explicit.
- **`uv.lock` committed.** Single-developer project, but reproducible installs are still cheap insurance and `uv sync` will respect the lock automatically.
- **Empty `cli.main` is OK.** The entry-point string in `[project.scripts]` registers without import-time validation; Plan 06 supplies the function. DEPLOY-01 ("console script declared and pip-install-e succeeds") is satisfied.
- **`uv` over `pip`.** `uv sync --extra dev` resolved + installed all 30 deps in one shot. `pyproject.toml` is pip-compatible if `uv` ever drops out.

## Verification

All `<verify>` blocks ran clean:

| Task | Command | Result |
|------|---------|--------|
| 1 | `uv sync --extra dev` | Installed 30 packages incl. `work-journal==0.1.0` editably |
| 2 | `python -c "from work_journal import __version__"` | prints `0.1.0` |
| 2 | `python -c "from work_journal.exceptions import …; assert issubclass(AuthExpired, WorkJournalError)"` | OK |
| 3 | `python -c "from work_journal.config import Config, ConfigError, load_dotenv_if_present"` | OK |
| 3 | `uv run pytest -q` | `7 passed in 0.08s` |

Plan-level success criteria (all met):
- Project installs via `uv pip install -e .[dev]` — confirmed.
- Console script entry registered (DEPLOY-01).
- Five exception classes defined and importable.
- `tmp_state_dir`, `frozen_clock`, `fake_onedrive` fixtures present.
- All 7 stub test files collected and passing.

## Deviations from Plan

None — plan executed exactly as written. The only minor addition was creating `README.md` (one line referenced by `pyproject.toml [project] readme = "README.md"`). Without the file, `hatchling` build fails. The plan's frontmatter `files_modified` did not list it, but it is a hard prerequisite of the pyproject contract — adding it is Rule 3 (auto-fix blocking issue): the build cannot succeed without it. Documenting here for traceability.

`uv.lock` was generated by `uv sync` and committed for install reproducibility — also not enumerated in plan frontmatter but standard practice for `uv`-managed projects.

## Auth Gates

None — purely local scaffolding work.

## Known Stubs

The 7 `test_placeholder_*` tests exist *by design* — they are collection markers consumed by downstream plans (02-07) which will replace each `assert True` body with real subsystem tests. Documented in plan as `tests/test_*.py — populated by Plan NN` docstrings.

`src/work_journal/cli` does not yet exist; the `work-journal` console script will not run until Plan 06 lands. This is in line with DEPLOY-01 which only requires the entry-point declaration.

## Threat Flags

None. The two threats in the plan's `<threat_model>` (T-1-07 .env disclosure, T-1-08 dep tampering) are mitigated as planned: `.env` is in `.gitignore`, `.env.example` ships zero secrets, runtime deps are exact-pinned with `==` in `pyproject.toml` and locked in `uv.lock`.

## Self-Check: PASSED

Verified post-write:

- `pyproject.toml` — FOUND
- `.gitignore` — FOUND
- `.env.example` — FOUND
- `README.md` — FOUND
- `uv.lock` — FOUND
- `src/work_journal/__init__.py` — FOUND
- `src/work_journal/exceptions.py` — FOUND
- `src/work_journal/config.py` — FOUND
- `tests/__init__.py` — FOUND
- `tests/conftest.py` — FOUND
- `tests/test_auth.py`, `test_journal.py`, `test_state.py`, `test_notify.py`, `test_cli.py`, `test_logging.py`, `test_timewindow.py` — all FOUND
- Commit `f9342bd` (task 1) — FOUND in git log
- Commit `e35aaf7` (task 2) — FOUND in git log
- Commit `530ac9b` (task 3) — FOUND in git log
