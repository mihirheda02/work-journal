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

from pathlib import Path

import pytest


# ---------- Group A: top-level surfacing — each subcommand emits class name ----------


@pytest.mark.parametrize(
    "argv",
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
    argv: list[str],
    tmp_state_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    """Group A: with no config.toml under the monkeypatched user_config_dir,
    each subcommand exits non-zero with stderr containing the class name
    "ConfigMissing" AND the remediation token "work-journal init" — proving
    the top-level main() formatter surfaces the exception class (D-02).

    Run from `tmp_path` cwd (not the repo root) to also exercise SC #2
    (cwd-independence — no subcommand may depend on cwd).
    """
    from work_journal import cli

    # Stub _safe_notify so the test doesn't try real Teams/OneDrive network I/O
    # on the WorkJournalError path. The ladder-invocation proof lives in
    # test_config_missing_invokes_notify_ladder (Group B).
    monkeypatch.setattr("work_journal.cli._safe_notify", lambda e, r: None)

    # Verify cwd-independence: change into tmp_path before invoking main().
    monkeypatch.chdir(tmp_state_dir)

    rc = cli.main(list(argv))

    assert rc == cli.EXIT_GENERIC_ERROR == 1, f"expected exit 1; got {rc}"
    captured = capsys.readouterr()
    # D-02 / Plan 06-04: the top-level WorkJournalError formatter must include
    # the exception class name. ConfigMissing inherits WorkJournalError.
    assert "ConfigMissing" in captured.err, (
        f"stderr must name ConfigMissing; got: {captured.err!r}"
    )
    # The exception's __init__ message embeds the `work-journal init` remediation.
    assert "work-journal init" in captured.err, (
        f"stderr must name remediation `work-journal init`; got: {captured.err!r}"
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


def test_module_help_works_from_arbitrary_cwd(
    tmp_state_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    """Group C: `work-journal --help` exits 0 from a non-repo cwd
    (short-circuits before Config.load is called). Verifies SC #2 for the
    minimum surface — the entrypoint itself is cwd-independent.
    """
    from work_journal import cli

    monkeypatch.chdir(tmp_state_dir)
    with pytest.raises(SystemExit) as exc:
        cli.main(["--help"])
    assert exc.value.code == 0
    captured = capsys.readouterr()
    assert "work-journal" in captured.out.lower()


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
