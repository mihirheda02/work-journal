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


# ----------------------------------------------------------------------------
# Filesystem probes
# ----------------------------------------------------------------------------

def _state_json_paths() -> list[Path]:
    """Return both candidate `state.json` locations to probe.

    Flat (post-Phase-5):   `<LOCALAPPDATA>/work-journal/state.json`
    Doubled (pre-Phase-5): `<LOCALAPPDATA>/work-journal/work-journal/state.json`

    `state/store.py::_migrate_legacy_doubled_path` already handles moving the
    doubled file at state-load time. Here we ONLY detect; MIG-03 forbids
    mutating state.json from the migration path.
    """
    # Module-attribute access -- DO NOT switch to `from platformdirs import ...`.
    # The `tests/conftest.py::tmp_state_dir` fixture monkeypatches
    # `platformdirs.user_data_dir` and requires the attribute lookup to land
    # at call time. See PATTERNS §"platformdirs module-attribute access."
    base = Path(platformdirs.user_data_dir("work-journal", appauthor=False))
    return [base / "state.json", base / "work-journal" / "state.json"]


def _probe_state_json() -> bool:
    """RESEARCH probe #1: presence of v1 state.json at either layout."""
    return any(p.is_file() for p in _state_json_paths())


def _probe_session_path(rel: str) -> Path | None:
    """RESEARCH probes #6, #7: `~/<rel>` directory presence check.

    Returns the resolved Path iff the directory exists; else `None`. A symlink
    target is NOT followed beyond `is_dir()` (T-09-06 accepted: single-user
    tool, OS-user owns home dir).
    """
    p = Path.home() / rel
    return p if p.is_dir() else None


# ----------------------------------------------------------------------------
# .env parser (T-09-03 mitigation envelope)
# ----------------------------------------------------------------------------

def _parse_env_file(path: Path) -> dict[str, str]:
    """Best-effort parse of a `.env` file into a local dict.

    Returns ONLY the three keys in `_DOTENV_KEYS`; everything else (including
    malformed lines, comments, blanks, lower-case keys, dash-bearing keys) is
    silently dropped. Surrounding single/double quotes on the value are
    stripped. Never mutates `os.environ`.

    Returns `{}` on any `OSError` (file unreadable, permission denied, etc.) --
    migration is best-effort and never blocks on a hostile/missing file.

    WR-06: emits ``migrate.probe.dotenv`` at debug level on every call so
    teammates (and Mihir) puzzling over "why didn't migration pick up my
    WORK_JOURNAL_ADO_PROJECT?" get a verifiable signal. Default INFO-level
    production logs see nothing extra; verbose debugging surfaces the
    answer (file unreadable, key not in allow-list, key shape rejected).
    """
    result: dict[str, str] = {}
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        # WR-06: surface the failure mode rather than silently returning {}.
        log.debug(
            "migrate.probe.dotenv.unreadable",
            path=str(path),
            error=str(e),
        )
        return result
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        m = _DOTENV_LINE_RE.match(line)
        if m is None:
            continue
        key, value = m.group(1), m.group(2)
        if key not in _DOTENV_KEYS:
            continue
        # Strip surrounding matching quotes if present (common .env idiom).
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
            value = value[1:-1]
        result[key] = value
    # WR-06: emit the parsed-keys summary so debug logs let a forensic read
    # confirm exactly what the probe extracted from this file (success or empty).
    log.debug(
        "migrate.probe.dotenv",
        path=str(path),
        keys_found=sorted(result.keys()),
    )
    return result


def _probe_dotenv() -> dict[str, str]:
    """RESEARCH probe #3: walk candidate `.env` paths; first hit wins.

    Default order (WR-03 — secure-by-default):
      1. `<LOCALAPPDATA>/work-journal/.env`        -- formal v1 install

    Opt-in cwd-walk (gated by env var ``WORK_JOURNAL_MIGRATE_DOTENV_FROM_CWD=1``)
    prepends the dev-install candidates so Mihir's one-shot cutover from his
    repo still works:
      0. `<cwd>/.env`            -- dev-install case
      0b. `<cwd>/../.env`        -- when cwd is `src/`

    WR-03 rationale: the allow-listed keys (ado.org, ado.project,
    ado.user_email) are exactly the values that steer where the tool sends
    queries. A teammate running migration from a directory with an
    unrelated project `.env` could be silently steered at an
    attacker-controlled ADO org. Teammates installing fresh do not need
    cwd-walk; Mihir's dev-install case is gated behind the env-var opt-in.
    """
    candidates: list[Path] = []
    if os.environ.get("WORK_JOURNAL_MIGRATE_DOTENV_FROM_CWD") == "1":
        # Dev-install opt-in (Mihir's one-shot cutover from his repo root).
        candidates.append(Path.cwd() / ".env")
    candidates.append(
        Path(platformdirs.user_data_dir("work-journal", appauthor=False)) / ".env"
    )
    if os.environ.get("WORK_JOURNAL_MIGRATE_DOTENV_FROM_CWD") == "1":
        candidates.append(Path.cwd().parent / ".env")
    for candidate in candidates:
        if candidate.is_file():
            return _parse_env_file(candidate)
    return {}


# ----------------------------------------------------------------------------
# Subprocess probes (T-09-02 + T-09-04 mitigation envelope)
# ----------------------------------------------------------------------------

def _probe_scheduled_task_time() -> str | None:
    """RESEARCH probe #5: query Windows Task Scheduler for `\\WorkJournal\\Daily`
    trigger start time.

    Returns `"HH:MM"` extracted from the ISO 8601 `StartBoundary` (e.g.
    `"2026-05-19T17:30:00"` -> `"17:30"`) or `None` if the task doesn't exist
    / PowerShell is missing / the call times out / parsing fails.

    Uses `-NoProfile -NonInteractive` to avoid loading the user's PS profile
    (faster, deterministic). `-ErrorAction SilentlyContinue` makes the
    `Get-ScheduledTask` swallow "task not found" so we read an empty stdout
    instead of a non-zero return code.
    """
    try:
        proc = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "(Get-ScheduledTask -TaskPath '\\WorkJournal\\' -TaskName Daily "
                "-ErrorAction SilentlyContinue).Triggers[0].StartBoundary",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=_PS_PROBE_TIMEOUT_SEC,
            check=False,
        )
    except (subprocess.TimeoutExpired, OSError, FileNotFoundError):
        return None
    log.debug("migrate.probe.task_scheduler", returncode=proc.returncode)
    stripped = (proc.stdout or "").strip()
    if not stripped:
        return None
    m = re.match(r"^\d{4}-\d{2}-\d{2}T(\d{2}:\d{2})", stripped)
    return m.group(1) if m else None


def _probe_az_user_email() -> str | None:
    """RESEARCH probe #4: `az account show --query user.name -o tsv`.

    Preferred source for `ado.user_email` per RESEARCH §"Inference & missing-
    field fallback" -- `az` is already a Phase 9 prerequisite, and it returns
    the signed-in user's tenant email which is exactly what `ado.user_email`
    needs. The `.env` value is only used as a fallback.

    Returns the stripped stdout when the call succeeds; `None` on any
    failure (binary missing, not signed in, timeout, empty output).
    """
    try:
        proc = subprocess.run(
            ["az", "account", "show", "--query", "user.name", "-o", "tsv"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=_AZ_PROBE_TIMEOUT_SEC,
            check=False,
        )
    except (subprocess.TimeoutExpired, OSError, FileNotFoundError):
        return None
    log.debug("migrate.probe.az_account_show", returncode=proc.returncode)
    if proc.returncode != 0:
        return None
    value = (proc.stdout or "").strip()
    return value or None


# ----------------------------------------------------------------------------
# Public orchestrator
# ----------------------------------------------------------------------------

def probe_v1_signals() -> MigrationSources:
    """Run all 7 v1-signal probes and return a frozen `MigrationSources`.

    Probe order (RESEARCH table):
      1. `state.json` filesystem (flat or doubled)
      2. `WORK_JOURNAL_ADO_ORG` env var
      3. `.env` file (cwd, %LOCALAPPDATA%/work-journal/, cwd parent)
      4. `OneDriveCommercial` env var
      5. `\\WorkJournal\\Daily` scheduled task
      6. `~/.claude/projects` directory
      7. `~/.copilot/session-state` directory
      8. `az account show` (preferred ado.user_email source)

    Every probe is independent and tolerant: any single failure degrades to a
    `None`/`False` field rather than blocking the others. The full 7-probe
    walk completes in ~10s worst case (two 10s subprocess timeouts).
    """
    sources: set[str] = set()

    has_state_json = _probe_state_json()
    if has_state_json:
        sources.add(SRC_STATE)

    env_org = os.environ.get("WORK_JOURNAL_ADO_ORG") or None
    if env_org:
        sources.add(SRC_V1_ENVVAR)

    onedrive = os.environ.get("OneDriveCommercial") or None
    if onedrive:
        sources.add(SRC_ONEDRIVE)

    dotenv_vals = _probe_dotenv()
    if dotenv_vals:
        sources.add(SRC_DOTENV)
    ado_org = env_org or dotenv_vals.get("WORK_JOURNAL_ADO_ORG") or None
    ado_project = dotenv_vals.get("WORK_JOURNAL_ADO_PROJECT") or None
    ado_user_email_from_env = dotenv_vals.get("WORK_JOURNAL_ADO_USER_EMAIL") or None

    sched = _probe_scheduled_task_time()
    if sched:
        sources.add(SRC_TASK)

    claude_path = _probe_session_path(".claude/projects")
    if claude_path:
        sources.add(SRC_CLAUDE_FS)
    copilot_path = _probe_session_path(".copilot/session-state")
    if copilot_path:
        sources.add(SRC_COPILOT_FS)

    az_email = _probe_az_user_email()
    if az_email:
        sources.add(SRC_AZ)

    # az preferred over .env per RESEARCH §"Inference & missing-field fallback":
    # the signed-in tenant email is more authoritative than a hand-written .env.
    return MigrationSources(
        has_state_json=has_state_json,
        ado_org=ado_org,
        ado_project=ado_project,
        ado_user_email=az_email or ado_user_email_from_env,
        onedrive_root=onedrive,
        schedule_daily_time=sched,
        claude_sessions_path=claude_path,
        copilot_sessions_path=copilot_path,
        sources=frozenset(sources),
    )
