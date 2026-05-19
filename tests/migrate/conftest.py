"""Shared fixtures for tests/migrate/ — v1→v2 migration scaffolding.

Re-uses root `tests/conftest.py` via pytest auto-discovery (no explicit
`pytest_plugins` declaration needed — pytest walks up the directory tree
and loads the root conftest automatically). The fixtures below are
migrate-specific and layer on top of `tmp_state_dir` / `fake_onedrive` /
`seed_config` from the root conftest.

Monkeypatch seams documented per Plan 09-01 (Wave 0 test scaffolding) so
Plans 02-04 land production code into an already-populated test surface.
Each seam uses `raising=False` so collection succeeds before the target
`work_journal.migrate.*` module exists.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import platformdirs
import pytest


@pytest.fixture
def fake_v1_state_json(tmp_state_dir: Path) -> Path:
    """Write a minimal valid v1 `state.json` at the platformdirs.user_data_dir
    location so MIG-01 signal detection finds a v1-install marker.

    Returns the path to the written state.json.
    """
    data_dir = Path(platformdirs.user_data_dir("work-journal", appauthor=False))
    data_dir.mkdir(parents=True, exist_ok=True)
    state_path = data_dir / "state.json"
    state_path.write_text(
        json.dumps({"schema_version": 1, "last_successful_run_utc": None, "sources": {}}),
        encoding="utf-8",
    )
    return state_path


@pytest.fixture
def fake_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Redirect `Path.home()` to tmp_path and pre-create `.claude/projects` +
    `.copilot/session-state` so filesystem probes 6+7 fire enabled=true by
    default. Individual tests can `shutil.rmtree` to exercise the disabled path.
    """
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    (tmp_path / ".claude" / "projects").mkdir(parents=True, exist_ok=True)
    (tmp_path / ".copilot" / "session-state").mkdir(parents=True, exist_ok=True)
    return tmp_path


@pytest.fixture
def fake_subprocess(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[list[str]]]:
    """Install a dispatcher at `work_journal.migrate.detect.subprocess.run`
    that returns canned `CompletedProcess` results for the two shell-outs the
    migration probes perform:

    * `az account show ...` → returns `foo@microsoft.com\\n` on stdout.
    * `powershell.exe ... Get-ScheduledTask ...` → returns an ISO StartBoundary.

    Returns the call-log dict so tests can assert which probes ran:
        {"calls": [argv_list_1, argv_list_2, ...]}

    Per Wave 0 contract this monkeypatch uses `raising=False` so collection
    succeeds before the `work_journal.migrate.detect` module exists. When the
    module ships in Plan 02, the dispatcher takes effect automatically.
    """
    call_log: dict[str, list[list[str]]] = {"calls": []}

    def dispatcher(argv: list[str], *args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        call_log["calls"].append(list(argv))
        first = (argv[0] if argv else "").lower().replace("\\", "/")
        joined = " ".join(str(a) for a in argv).lower()
        # `az account show` (or anything `az ... account ...`).
        if first.endswith("az") or first.endswith("az.exe") or first.endswith("az.cmd"):
            if "account" in joined:
                return subprocess.CompletedProcess(
                    args=argv, returncode=0, stdout="foo@microsoft.com\n", stderr=""
                )
        # `powershell.exe -Command "(Get-ScheduledTask ...).Triggers[0].StartBoundary"`.
        if first.endswith("powershell.exe") or first.endswith("powershell"):
            if "get-scheduledtask" in joined:
                return subprocess.CompletedProcess(
                    args=argv, returncode=0, stdout="2026-05-19T17:30:00\n", stderr=""
                )
        # Default — non-zero so probes treat as "signal not present".
        return subprocess.CompletedProcess(args=argv, returncode=1, stdout="", stderr="")

    monkeypatch.setattr(
        "work_journal.migrate.detect.subprocess.run", dispatcher, raising=False
    )
    return call_log


@pytest.fixture(autouse=True)
def reset_migration_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    """Reset the module-level `_MIGRATION_ATTEMPTED` guard between tests.

    Autouse so every test in this directory starts with a clean flag.
    `raising=False` lets this work in Wave 0 before the module exists
    (no-op) and locks test isolation once Plan 02 ships the module.
    """
    monkeypatch.setattr(
        "work_journal.migrate.detect._MIGRATION_ATTEMPTED", False, raising=False
    )


@pytest.fixture
def fake_v1_env_ado_org(monkeypatch: pytest.MonkeyPatch) -> str:
    """Set the only v1 env var (`WORK_JOURNAL_ADO_ORG`) so migration's
    `ado.org` inference succeeds. Returns the org value.
    """
    monkeypatch.setenv("WORK_JOURNAL_ADO_ORG", "msazure")
    return "msazure"
