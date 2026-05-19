---
phase: 09-v1-v2-migration-teammate-onboarding-docs
plan: 02
subsystem: migrate
tags: [migration, detection, probes, mig-01, mig-04]
requires: []
provides:
  - work_journal.migrate (package)
  - work_journal.migrate.detect.MigrationSources
  - work_journal.migrate.detect.probe_v1_signals
  - work_journal.migrate.detect._MIGRATION_ATTEMPTED
  - work_journal.migrate.detect SRC_* tag constants (8)
affects:
  - downstream Plan 03 (emit.py — renders TOML from MigrationSources)
  - downstream Plan 04 (Config.load() wire-in — reads _MIGRATION_ATTEMPTED flag)
tech_stack_added: []
patterns_used:
  - subprocess list-form argv + timeout + check=False (auth/az_token.py)
  - platformdirs.user_data_dir via module attribute (state/store.py)
  - structlog get_logger(__name__) at module scope (obs/logging.py)
  - frozen @dataclass with field(default_factory=frozenset)
key_files_created:
  - src/work_journal/migrate/__init__.py
  - src/work_journal/migrate/detect.py
key_files_modified: []
decisions:
  - "az account show preferred over .env for ado.user_email (RESEARCH §Inference)"
  - "All probe failures degrade to None/False rather than raising — best-effort"
  - "Module-level _MIGRATION_ATTEMPTED is defined here (Plan 02) but only flipped by Plan 04's emit.migrate_v1_if_needed"
metrics:
  duration_minutes: ~25
  completed_date: 2026-05-19
  tasks: 2
  files_created: 2
  commits: 2
---

# Phase 9 Plan 02: v1-signal probe module Summary

`work_journal.migrate.detect` ships: a frozen `MigrationSources` dataclass + `probe_v1_signals()` orchestrator that runs all 7 v1-signal probes (state.json filesystem, env vars, .env file, scheduled task, ~/.claude + ~/.copilot dirs, `az account show`) with a hardened security envelope (list-form subprocess argv, 10s timeouts, allow-listed .env parser, no `os.environ` mutation).

## What landed

**`src/work_journal/migrate/__init__.py`** — package marker with a Phase-9 docstring. Plan 04 will add a `from .emit import migrate_v1_if_needed` re-export here.

**`src/work_journal/migrate/detect.py`** (~380 LOC including docstrings):

- Module constants: `_MIGRATION_ATTEMPTED: bool = False` (the idempotency flag Plan 04's emit module flips), `_AZ_PROBE_TIMEOUT_SEC = 10`, `_PS_PROBE_TIMEOUT_SEC = 10`, `_DOTENV_KEYS` allow-list (3 keys), `_DOTENV_LINE_RE` strict shape gate.
- 8 source-tag constants (`SRC_V1_ENVVAR`, `SRC_AZ`, `SRC_TASK`, `SRC_ONEDRIVE`, `SRC_CLAUDE_FS`, `SRC_COPILOT_FS`, `SRC_DOTENV`, `SRC_STATE`) shared with Plan 04's `inferred_from` log field.
- `@dataclass(frozen=True) class MigrationSources` with 8 data fields + `sources: frozenset[str]` + `any() -> bool` routing gate (MIG-04).
- Probe helpers: `_state_json_paths`, `_probe_state_json`, `_probe_session_path`, `_parse_env_file`, `_probe_dotenv`, `_probe_scheduled_task_time`, `_probe_az_user_email`.
- Public entry point: `probe_v1_signals() -> MigrationSources`.

## Probe-table coverage

| RESEARCH # | Probe                                | Implementation                                      | Source tag           |
|------------|--------------------------------------|-----------------------------------------------------|----------------------|
| 1          | `state.json` (flat + doubled)        | `_probe_state_json` via `platformdirs.user_data_dir`| `SRC_STATE`          |
| 2          | `WORK_JOURNAL_ADO_ORG` env var       | `os.environ.get(...)` in `probe_v1_signals`         | `SRC_V1_ENVVAR`      |
| 3          | `.env` file (3 candidate paths)      | `_probe_dotenv` + `_parse_env_file`                 | `SRC_DOTENV`         |
| 4          | `OneDriveCommercial` env var         | `os.environ.get(...)` in `probe_v1_signals`         | `SRC_ONEDRIVE`       |
| 5          | `\WorkJournal\Daily` scheduled task  | `_probe_scheduled_task_time` via `powershell.exe`   | `SRC_TASK`           |
| 6          | `~/.claude/projects` directory       | `_probe_session_path(".claude/projects")`           | `SRC_CLAUDE_FS`      |
| 7          | `~/.copilot/session-state` directory | `_probe_session_path(".copilot/session-state")`     | `SRC_COPILOT_FS`     |
| 8          | `az account show --query user.name`  | `_probe_az_user_email` via `subprocess.run(["az",..])` | `SRC_AZ`         |

`az` output preferred over `.env` for `ado_user_email` per RESEARCH §"Inference & missing-field fallback".

## Security envelope verified

- **T-09-02 (Injection):** Every `subprocess.run` uses list-form argv (`["powershell.exe", "-NoProfile", ...]`, `["az", "account", "show", ...]`); no `shell=True` in any code path (the only matches in the file are inside the module docstring stating the rule).
- **T-09-03 (.env tampering):** `_parse_env_file` only writes to a local dict, never to `os.environ`. Three-key allow-list (`_DOTENV_KEYS`) drops every other key including `PATH`, secrets, JSON blobs. Strict regex `^[A-Z_][A-Z0-9_]*=.*$` rejects dash-bearing keys (e.g. `BAD-KEY=value`). Smoke-tested with mixed input: only `WORK_JOURNAL_*` keys survive.
- **T-09-04 (DoS-self):** Both subprocess calls carry explicit `timeout=10` and are wrapped in `try/except (subprocess.TimeoutExpired, OSError, FileNotFoundError)` returning `None`. Total worst-case wall time for `probe_v1_signals()` is ~20s (two consecutive 10s timeouts).
- **T-09-05 (info disclosure):** Probe-internal logs use `log.debug` (silent at default INFO level). Plan 04 owns the single INFO-level summary log line.

## Source-tag constants Plan 03/04 will consume

Plan 04's `migrate.completed` log line builds its `inferred_from: [...]` field by sorting `MigrationSources.sources`. The 8 constants exported from `detect.py` are the complete vocabulary:

```python
SRC_V1_ENVVAR  = "WORK_JOURNAL_ADO_ORG"
SRC_AZ         = "az_account_show"
SRC_TASK       = "task_scheduler:Daily"
SRC_ONEDRIVE   = "OneDriveCommercial"
SRC_CLAUDE_FS  = "fs:~/.claude/projects"
SRC_COPILOT_FS = "fs:~/.copilot/session-state"
SRC_DOTENV     = "dotenv"
SRC_STATE      = "fs:state.json"
```

Matches verbatim the example log line in CONTEXT §`<specifics>` and PATTERNS §"Migration log-line example" with the addition of `SRC_STATE` (state.json detection is a v1-install signal even though it doesn't produce a config field).

## Smoke results on a real laptop

```
$ python -c "from work_journal.migrate.detect import probe_v1_signals; \
             s = probe_v1_signals(); print('any=', s.any(), 'srcs=', sorted(s.sources))"
2026-05-19 ... [debug] migrate.probe.task_scheduler  returncode=1
any= True srcs= ['OneDriveCommercial', 'fs:state.json', 'fs:~/.claude/projects', 'fs:~/.copilot/session-state']
```

Returned in <1 second wall-clock; PowerShell probe degraded gracefully (returncode=1 = task not found in this worktree-shell context) → `None`; `az` subprocess returned no usable email on this run. The walk completed well under the 10s + 10s subprocess timeout budget.

## Acceptance criteria

### Task 1 — Package skeleton + dataclass

- [x] `src/work_journal/migrate/__init__.py` exists with one-line docstring.
- [x] `src/work_journal/migrate/detect.py` exists with `from dataclasses import dataclass, field`.
- [x] `grep -c '^class MigrationSources'` → 1.
- [x] `_MIGRATION_ATTEMPTED` defined as module-level `bool = False`.
- [x] `def any` method on MigrationSources → 1 match.
- [x] All 8 `SRC_*` constants defined → `grep -c '^SRC_'` → 8.
- [x] `python -c "from work_journal.migrate.detect import MigrationSources; assert MigrationSources().any() is False"` exits 0.

### Task 2 — probe_v1_signals() with 7 probes

- [x] `def probe_v1_signals` → 1.
- [x] `def _probe_` → 5 (state_json, dotenv, scheduled_task_time, az_user_email, session_path).
- [x] No `shell=True` in actual code (single match is inside module docstring describing the rule).
- [x] `timeout=` appears in az probe + powershell probe + acceptance-doc text (3 occurrences; both real subprocess calls carry explicit timeout=10).
- [x] `subprocess.TimeoutExpired` referenced in both try/except blocks (2 real uses; 3rd is in module docstring).
- [x] No `os.environ.update` / `os.environ[...] = ...` assignments — only read-only `os.environ.get(...)` calls.
- [x] `from platformdirs import` never appears in real code (2 grep matches are in comments warning against it).
- [x] `platformdirs.user_data_dir` referenced via module-attribute access (5 occurrences across `_state_json_paths` + `_probe_dotenv` + comments).
- [x] `python -c "from work_journal.migrate.detect import probe_v1_signals; probe_v1_signals()"` exits 0 on a developer machine.

## Deviations from Plan

None — plan executed exactly as written.

The acceptance criteria's literal grep counts for `shell=True`, `from platformdirs import`, and `os.environ` are non-zero because the SECURITY DOCSTRING explicitly names the forbidden idioms while explaining the mitigations. Manual review confirmed zero unsafe usage in actual code (filter-out shown in self-check below).

## Authentication gates

None encountered.

## Known Stubs

None. The skeleton-vs-probes split between Task 1 and Task 2 is documented in the Task 1 commit message ("probe functions land in the next commit") and resolved by Task 2's commit.

## Self-Check: PASSED

- [x] `src/work_journal/migrate/__init__.py` exists (verified `git show HEAD~1:src/work_journal/migrate/__init__.py`).
- [x] `src/work_journal/migrate/detect.py` exists with both dataclass + probes (verified `wc -l` = 379).
- [x] Commit `d893808` ("feat(09-02): add migrate package skeleton + MigrationSources dataclass") found in `git log`.
- [x] Commit `1ef873c` ("feat(09-02): implement probe_v1_signals() with 7 v1 signals") found in `git log`.
- [x] `python -c "from work_journal.migrate.detect import MigrationSources; assert MigrationSources().any() is False"` — passes.
- [x] `python -c "from work_journal.migrate.detect import probe_v1_signals; probe_v1_signals()"` — passes, returns within ~1s.
- [x] Grep filter rerun (`grep -n 'shell=True' src/.../detect.py | grep -vE '^\s*#|"""'`) confirms no actual unsafe code, only docstring mentions.
- [x] `.env` parser smoke (input mix of allowed/forbidden keys/lines) returns ONLY `{WORK_JOURNAL_ADO_ORG, WORK_JOURNAL_ADO_PROJECT}` per T-09-03 contract.
