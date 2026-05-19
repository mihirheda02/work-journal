"""v1-signal probe surface for the v1->v2 migration (MIG-01, MIG-04).

Pure data collection: no writes, no config emission, no `os.environ` mutation.
Returns a frozen `MigrationSources` dataclass that Plans 03 + 04 consume to
decide whether to render `config.toml` from inferred values or no-op.

See `.planning/phases/09-v1-v2-migration-teammate-onboarding-docs/09-RESEARCH.md`
sections "Migration Detection Algorithm" and "Probe order (v1 signals)" for
the authoritative seven-probe table this module implements.

Security envelope (RESEARCH §Security / T-09-02..T-09-04):

* All `subprocess.run` calls use list-form argv (never `shell=True`), explicit
  `timeout=10`, `check=False`, and are wrapped in try/except for
  `subprocess.TimeoutExpired` + `OSError` so a missing binary or hung CLI
  degrades to a missing field rather than raising.
* `.env` parsing is allow-listed to the three v1 keys
  (`WORK_JOURNAL_ADO_ORG/PROJECT/USER_EMAIL`), key shape is regex-validated,
  and parsed values live in a local dict (never `os.environ.update`).
* `platformdirs.user_data_dir` is accessed via the module attribute (not
  `from platformdirs import user_data_dir`) so the test-fixture monkeypatch
  on `platformdirs.user_data_dir` takes effect (see
  `tests/conftest.py::tmp_state_dir`).

Plan 02 Task 1 ships the package skeleton + `MigrationSources` dataclass +
module-level constants/flags. Probe functions land in Task 2.
"""
from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import platformdirs

from work_journal.obs.logging import get_logger

# -- module-level flag --------------------------------------------------------
# Plan 02 only DEFINES this. Plan 04's `emit.migrate_v1_if_needed` flips it
# True on first call to guarantee exactly-once semantics per process:
#   * RESEARCH §Risks "log-line cardinality" -- without the guard, every
#     `Config.load()` invocation in the same process would emit a duplicate
#     `migrate.completed` log line, breaking the MIG-05 "exactly one summary
#     log line per run" contract.
#   * RESEARCH §Risks "Same-process Config.load() re-entry" -- tests and
#     long-running entry points may call `Config.load()` multiple times; the
#     guard ensures the migration probe + write happens at most once.
_MIGRATION_ATTEMPTED: bool = False

# -- subprocess timeouts (T-09-04 mitigation) ---------------------------------
_AZ_PROBE_TIMEOUT_SEC = 10
_PS_PROBE_TIMEOUT_SEC = 10

# -- .env parser security envelope (T-09-03 mitigation) -----------------------
# Allow-list of keys the `.env` parser is permitted to surface. Anything else
# in the file (including PATH, secrets, JSON blobs) is silently dropped.
_DOTENV_KEYS = frozenset({
    "WORK_JOURNAL_ADO_ORG",
    "WORK_JOURNAL_ADO_PROJECT",
    "WORK_JOURNAL_ADO_USER_EMAIL",
})

# Strict key-shape gate: uppercase ASCII identifier on the LHS of `=`.
# Lines that fail this regex are skipped entirely (no warning, no raise).
_DOTENV_LINE_RE = re.compile(r"^([A-Z_][A-Z0-9_]*)=(.*)$")

log = get_logger(__name__)

# -- source tag string constants ---------------------------------------------
# Used both here (to tag which probes fired) and by Plan 04's emit module
# (for the `inferred_from` field in the `migrate.completed` log line per
# RESEARCH §"Migration log-line example").
SRC_V1_ENVVAR = "WORK_JOURNAL_ADO_ORG"
SRC_AZ = "az_account_show"
SRC_TASK = "task_scheduler:Daily"
SRC_ONEDRIVE = "OneDriveCommercial"
SRC_CLAUDE_FS = "fs:~/.claude/projects"
SRC_COPILOT_FS = "fs:~/.copilot/session-state"
SRC_DOTENV = "dotenv"
SRC_STATE = "fs:state.json"


@dataclass(frozen=True)
class MigrationSources:
    """Result of `probe_v1_signals()` -- one field per v1 signal probe.

    A `None` (or empty `sources`) field means the probe did not find that
    signal on this machine; Plan 04 routes missing required fields to the
    `init` wizard rather than failing.
    """

    has_state_json: bool = False
    """True iff `%LOCALAPPDATA%/work-journal/state.json` (flat OR doubled
    pre-Phase-5 layout) exists on disk. Probe #1 per RESEARCH table."""

    ado_org: str | None = None
    """`WORK_JOURNAL_ADO_ORG` env var (preferred) OR `.env` value."""

    ado_project: str | None = None
    """`.env` `WORK_JOURNAL_ADO_PROJECT` value -- no env-var equivalent in v1."""

    ado_user_email: str | None = None
    """Preferred: `az account show --query user.name -o tsv`. Fallback:
    `.env` `WORK_JOURNAL_ADO_USER_EMAIL` (RESEARCH §"Inference & missing-field
    fallback" specifies az is preferred when both are available)."""

    onedrive_root: str | None = None
    """`OneDriveCommercial` Windows env var. Plan 03 uses to derive the
    `journal.output_dir` template default."""

    schedule_daily_time: str | None = None
    """HH:MM extracted from a registered `\\WorkJournal\\Daily` task's
    `Triggers[0].StartBoundary`. `None` means the probe failed or no v1
    task is registered -- Plan 03 falls back to the schema default."""

    claude_sessions_path: Path | None = None
    """`~/.claude/projects` when that directory exists; else `None`."""

    copilot_sessions_path: Path | None = None
    """`~/.copilot/session-state` when that directory exists; else `None`."""

    sources: frozenset[str] = field(default_factory=frozenset)
    """Tags identifying which probes actually fired. Drives the
    `inferred_from` field in the MIG-05 `migrate.completed` log line."""

    def any(self) -> bool:
        """True iff *any* v1 signal was detected -- the MIG-04 routing gate.

        When False, Plan 04 emits `migrate.no_v1_signals` and routes the user
        to `work-journal init` instead of writing a partial config.
        """
        return (
            self.has_state_json
            or self.ado_org is not None
            or self.ado_project is not None
            or self.ado_user_email is not None
            or self.onedrive_root is not None
            or self.schedule_daily_time is not None
            or self.claude_sessions_path is not None
            or self.copilot_sessions_path is not None
        )
