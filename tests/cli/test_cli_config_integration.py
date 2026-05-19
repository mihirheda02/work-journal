"""Phase 6 Plan 04 — CLI config-rewire integration tests.

Audit-pass results (D-11 grep sweep against `src/work_journal/` 2026-05-18):

Pre-remediation findings (Plan 06-02 deleted Config.from_env / ConfigError /
load_dotenv_if_present; Plan 06-04 owns the CLI rewire that consumes Config.load()):

  - src/work_journal/cli/bootstrap.py
      line 16: `from work_journal.config import Config, load_dotenv_if_present`
      line 28: `env = load_dotenv_if_present()`
      line 29: `cfg = Config.from_env(env=env)`
      line 32/56: `cfg.ado_org` — must become `cfg.ado.org` under new pydantic schema
  - src/work_journal/cli/doctor.py
      line 21:    `from work_journal.config import Config, ConfigError, load_dotenv_if_present`
      lines 90-95: try: env=load_dotenv_if_present(); cfg=Config.from_env(env=env) except ConfigError as e: print(f"FAIL: config — {e}"); return 1
      ^^ THIS BLOCK IS THE FAILURE-NOTIFY LADDER BYPASS (D-02 + SC #4 forbid). MUST BE REMOVED.
  - src/work_journal/cli/run.py
      line 28:    `from work_journal.config import Config, ConfigError, load_dotenv_if_present`
      lines 38-46: env=load_dotenv_if_present(); try: cfg=Config.from_env(env=env) except ConfigError...
  - src/work_journal/cli/dry_run.py
      line 23:    `from work_journal.config import Config, ConfigError, load_dotenv_if_present`
      lines 47-52: same try/except pattern
  - src/work_journal/cli/show.py
      line 21:    `from work_journal.config import Config, ConfigError, load_dotenv_if_present`
      lines 31-36: same pattern
  - src/work_journal/cli/fetch.py
      line 27:    `from work_journal.config import Config, ConfigError, load_dotenv_if_present`
      lines 102-107: same pattern
  - src/work_journal/cli/heartbeat.py
      No Config usage today — no change needed beyond audit-trail note.
  - src/work_journal/sources/registry.py
      line 30: `AdoSource(org=cfg.ado_org)` — must become `AdoSource(org=cfg.ado.org)`

CWD-independence audit (D-11) against `src/work_journal/` (production code only):
  - `grep -rn "os\\.getcwd\\|Path\\.cwd()" src/work_journal/` → 0 matches  (PASS)
  - `grep -rn 'Path("\\./' src/work_journal/`                  → 0 matches  (PASS)
  - `grep -rn "Path(__file__)\\.parent" src/work_journal/`     → 0 matches  (PASS — D-08 / Plan 06-03 already removed the prompt-loader's `Path(__file__).parent` site)

Routing model (inspection of src/work_journal/cli/__init__.py:219-258):
  Config exceptions propagate to cli/__init__.py:231-235; no subcommand catches them locally.
  The `except WorkJournalError as e:` branch at lines 231-235 calls `_safe_notify(e, run_id)`
  which delegates to `work_journal.notify.notify_failure(...)`. Because ConfigMissing,
  ConfigInvalid, and MissingEnvVar inherit WorkJournalError (Plan 06-01), they will be
  routed through this existing handler — the rewire's correctness depends on NOT adding
  local try/except wrappers in the subcommand bodies.

The actual integration tests follow in Task 2.
"""
from __future__ import annotations
