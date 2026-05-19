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
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest


# ---------- Group A: top-level surfacing via subprocess from arbitrary cwd ----------


@pytest.mark.parametrize(
    "subcmd",
    [
        ["bootstrap"],
        ["doctor"],
        ["run"],
        ["dry-run", "--date", "2026-05-18"],
        ["show"],
        ["fetch", "ado", "--date", "2026-05-18"],
    ],
)
def test_subcommand_surfaces_ConfigMissing_via_main(
    subcmd: list[str], tmp_path: Path
):
    """Group A: with no config.toml, each subcommand exits non-zero with stderr
    containing the class name "ConfigMissing" AND the remediation token
    "work-journal init". Run from an arbitrary cwd (tmp_path) to also verify
    SC #2 (cwd-independence).

    Uses subprocess so the test exercises the actual `python -m work_journal`
    entrypoint, including the top-level main() exception formatter.
    """
    appdata = tmp_path / "appdata_roaming"
    localappdata = tmp_path / "appdata_local"
    appdata.mkdir(parents=True, exist_ok=True)
    localappdata.mkdir(parents=True, exist_ok=True)
    # Note: do NOT create config.toml — that's the whole point: ConfigMissing.

    # Resolve the worktree's src/ directory so the subprocess imports THIS
    # worktree's code (not the main-repo editable install). conftest.py and
    # this test live under tests/cli/; the src dir is two `parent` hops up.
    worktree_src = Path(__file__).resolve().parent.parent.parent / "src"

    env = {
        # Inherit a minimal env; redirect APPDATA / LOCALAPPDATA so
        # platformdirs.user_config_dir resolves under tmp_path.
        "APPDATA": str(appdata),
        "LOCALAPPDATA": str(localappdata),
        "USERPROFILE": str(tmp_path),
        "HOME": str(tmp_path),
        "PATH": "",
        "SystemRoot": r"C:\Windows",
        "PYTHONIOENCODING": "utf-8",
        # Force import from the worktree's source tree so per-agent edits are
        # the code under test (otherwise the editable install in site-packages
        # points at the main repo).
        "PYTHONPATH": str(worktree_src),
    }

    result = subprocess.run(
        [sys.executable, "-m", "work_journal", *subcmd],
        cwd=str(tmp_path),  # NOT the repo root — verifies cwd-independence
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )
    assert result.returncode != 0, (
        f"expected non-zero exit; got {result.returncode} stdout={result.stdout!r}"
        f" stderr={result.stderr!r}"
    )
    # The new top-level formatter prints `ERROR: <ClassName>: <message>`. The
    # class name MUST surface so a human reading the terminal sees what kind
    # of failure happened — per D-02 and the plan's must-have truth list.
    assert "ConfigMissing" in result.stderr, (
        f"stderr must name ConfigMissing; got: {result.stderr!r}"
    )
    # The exception's __init__ message embeds the remediation pointer.
    assert "work-journal init" in result.stderr, (
        f"stderr must name the remediation `work-journal init`; got: {result.stderr!r}"
    )


# ---------- Group B: notify-ladder integration proof (SC #4) ----------


@pytest.mark.parametrize("subcmd", [["doctor"], ["run"]])
def test_config_missing_invokes_notify_ladder(
    subcmd: list[str],
    tmp_state_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    """Group B: mechanical proof that ConfigMissing routes through
    `notify.notify_failure` — i.e. the failure-notify ladder is invoked.

    This is the SC #4 proof: a config failure must NOT be a bare stderr print
    that bypasses the ladder. By monkeypatching `notify_failure` we confirm
    the top-level handler in cli/__init__.py:231-235 calls _safe_notify which
    invokes the ladder. tmp_state_dir already monkeypatches user_config_dir
    so there is no config.toml on disk.
    """
    from work_journal import cli
    from work_journal.exceptions import WorkJournalError

    called: dict[str, object] = {}

    def fake_notify_failure(error, *, run_id, state, **kwargs):
        called["error"] = error
        called["run_id"] = run_id
        called["state"] = state
        # Notify ladder returns the highest-rung name reached or None;
        # callers don't depend on the value here, but mimic the signature.
        return "fake"

    # _safe_notify imports `from work_journal import notify` at call time
    # (deferred so import-time failures don't break --version). Patch the
    # function on the notify module itself so the late lookup finds the stub.
    monkeypatch.setattr("work_journal.notify.notify_failure", fake_notify_failure)

    rc = cli.main(list(subcmd))

    assert rc == cli.EXIT_GENERIC_ERROR == 1
    assert "error" in called, "notify_failure was not invoked"
    assert isinstance(called["error"], WorkJournalError), (
        f"notify_failure called with non-WorkJournalError: {type(called['error'])}"
    )
    # ConfigMissing inherits WorkJournalError; assert the concrete class.
    from work_journal.exceptions import ConfigMissing
    assert isinstance(called["error"], ConfigMissing), (
        f"expected ConfigMissing, got {type(called['error']).__name__}"
    )
    assert isinstance(called["run_id"], str) and called["run_id"], (
        f"run_id must be a non-empty string; got {called['run_id']!r}"
    )


# ---------- Group C: smoke — --help works from arbitrary cwd ----------


def test_module_help_works_from_arbitrary_cwd(tmp_path: Path):
    """Group C: `python -m work_journal --help` exits 0 from a non-repo cwd
    (short-circuits before Config.load is called). Verifies SC #2 for the
    minimum surface — the entrypoint itself is cwd-independent.
    """
    worktree_src = Path(__file__).resolve().parent.parent.parent / "src"
    env = {
        "APPDATA": str(tmp_path / "appdata_roaming"),
        "LOCALAPPDATA": str(tmp_path / "appdata_local"),
        "USERPROFILE": str(tmp_path),
        "HOME": str(tmp_path),
        "PATH": "",
        "SystemRoot": r"C:\Windows",
        "PYTHONIOENCODING": "utf-8",
        "PYTHONPATH": str(worktree_src),
    }
    Path(env["APPDATA"]).mkdir(parents=True, exist_ok=True)
    Path(env["LOCALAPPDATA"]).mkdir(parents=True, exist_ok=True)

    result = subprocess.run(
        [sys.executable, "-m", "work_journal", "--help"],
        cwd=str(tmp_path),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )
    assert result.returncode == 0, (
        f"--help should exit 0; got {result.returncode}; stderr={result.stderr!r}"
    )
    assert "work-journal" in result.stdout.lower()


# ---------- Source-level grep gates (cheap regression guards) ----------


def test_no_subcommand_locally_catches_config_exceptions():
    """Regression guard: no CLI subcommand file may locally catch
    ConfigMissing / ConfigInvalid / MissingEnvVar / ConfigError.

    The BLOCKER from D-02 is exactly this pattern: a local `except ConfigError`
    block swallows the exception and bypasses the failure-notify ladder. After
    the rewire, only the top-level main() handler is allowed to catch these.
    """
    cli_dir = Path(__file__).resolve().parent.parent.parent / "src" / "work_journal" / "cli"
    offenders: list[str] = []
    for py in cli_dir.glob("*.py"):
        if py.name == "__init__.py":
            continue
        src = py.read_text(encoding="utf-8")
        for ln, line in enumerate(src.splitlines(), start=1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            # Look for any `except` statement that names one of the four
            # forbidden classes anywhere in the matched line.
            if "except" in stripped and any(
                cls in stripped
                for cls in ("ConfigMissing", "ConfigInvalid", "MissingEnvVar", "ConfigError")
            ):
                offenders.append(f"{py.name}:{ln}: {line!r}")
    assert not offenders, "CLI subcommands must not locally catch config exceptions: " + "; ".join(offenders)


def test_no_subcommand_imports_load_dotenv_or_from_env():
    """Regression guard: no CLI subcommand file may import or reference the
    deleted symbols `load_dotenv_if_present` or `Config.from_env`."""
    cli_dir = Path(__file__).resolve().parent.parent.parent / "src" / "work_journal" / "cli"
    offenders: list[str] = []
    for py in cli_dir.glob("*.py"):
        src = py.read_text(encoding="utf-8")
        if "load_dotenv_if_present" in src or "from_env" in src:
            offenders.append(py.name)
    assert not offenders, f"deleted symbols still referenced in: {offenders}"


def test_doctor_does_not_print_FAIL_config():
    """Regression guard: the old doctor.py:90-95 swallow-block printed
    `FAIL: config — ...` and returned 1, bypassing the notify ladder.
    After the rewire, that string must be gone."""
    doctor_py = (
        Path(__file__).resolve().parent.parent.parent
        / "src" / "work_journal" / "cli" / "doctor.py"
    )
    src = doctor_py.read_text(encoding="utf-8")
    assert "FAIL: config" not in src, (
        "doctor.py still contains the failure-notify-ladder bypass print"
    )


def test_init_formatter_includes_class_name():
    """cli/__init__.py top-level WorkJournalError branch must include the
    `type(e).__name__` literal in its stderr print so the class name surfaces
    to the human reading the terminal (D-02)."""
    init_py = (
        Path(__file__).resolve().parent.parent.parent
        / "src" / "work_journal" / "cli" / "__init__.py"
    )
    src = init_py.read_text(encoding="utf-8")
    assert "type(e).__name__" in src, (
        "cli/__init__.py main() must format exceptions with type(e).__name__"
    )
