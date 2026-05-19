"""Integration test: build the wheel, install into a tmp venv, verify resources + --version.

Satisfies SC #5 of Phase 6 (Wheel Portable Config Foundation): the built wheel must be
pipx-installable and runnable from a deleted source checkout. The literal "delete source
checkout" step cannot be performed inside the active repo without breaking the test runner
itself; the operationally-equivalent verification used here is:

  1. Build the wheel via `python -m build --wheel` into a tmp dir.
  2. Inspect the wheel's zip namelist to assert the runtime templates and prompt are present
     (run-daily.ps1.template, run-heartbeat.ps1.template, daily_v1.txt).
  3. Create a fresh venv and `pip install` the wheel into it.
  4. Invoke the installed console-script and a `python -c` snippet from a cwd OUTSIDE the
     repo, using the venv's python (not the host python). Source-tree imports cannot
     satisfy `importlib.resources` lookups under those conditions — the assertions on
     `importlib.resources.files(...).joinpath(...).is_file()` therefore prove the wheel
     itself supplies the resources.

The full "rm -rf source checkout" smoke is captured as a manual step in 06-06-SUMMARY.md.

Marked `slow` because build+install is multi-second.
"""
from __future__ import annotations

import glob
import os
import subprocess
import sys
import venv
import zipfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent

REQUIRED_WHEEL_ENTRIES = (
    "work_journal/resources/scripts/run-daily.ps1.template",
    "work_journal/resources/scripts/run-heartbeat.ps1.template",
    "work_journal/summarize/prompts/daily_v1.txt",
)


def _venv_python(venv_dir: Path) -> Path:
    if os.name == "nt":
        return venv_dir / "Scripts" / "python.exe"
    return venv_dir / "bin" / "python"


def _venv_console_script(venv_dir: Path, name: str) -> Path:
    if os.name == "nt":
        return venv_dir / "Scripts" / f"{name}.exe"
    return venv_dir / "bin" / name


@pytest.mark.slow
def test_wheel_builds_installs_and_runs_from_external_cwd(tmp_path: Path) -> None:
    # 1. Build the wheel into tmp_path/dist (uses host python; `build` must be installed).
    dist = tmp_path / "dist"
    dist.mkdir()
    subprocess.run(
        [sys.executable, "-m", "build", "--wheel", "--outdir", str(dist)],
        check=True,
        cwd=str(REPO_ROOT),
    )

    # 2. Exactly one wheel should land in dist.
    wheels = sorted(glob.glob(str(dist / "work_journal-*-py3-none-any.whl")))
    assert len(wheels) == 1, f"expected exactly one built wheel, found: {wheels}"
    wheel_path = Path(wheels[0])
    assert "work_journal-2.0.0-py3-none-any.whl" in wheel_path.name, (
        f"expected wheel name to contain version 2.0.0, got {wheel_path.name}"
    )

    # 3. Built wheel must contain runtime templates + prompt.
    with zipfile.ZipFile(wheel_path) as zf:
        names = zf.namelist()
    for required in REQUIRED_WHEEL_ENTRIES:
        assert required in names, (
            f"wheel missing required runtime resource: {required}\n"
            f"namelist sample: {names[:30]}"
        )

    # 4. Create fresh venv and install the wheel into it.
    venv_dir = tmp_path / "venv"
    venv.create(venv_dir, with_pip=True)
    venv_python = _venv_python(venv_dir)
    assert venv_python.exists(), f"venv python missing at {venv_python}"

    subprocess.run(
        [str(venv_python), "-m", "pip", "install", str(wheel_path)],
        check=True,
    )

    # 5. Console-script must exist on the venv's Scripts/bin path.
    console_script = _venv_console_script(venv_dir, "work-journal")
    assert console_script.exists(), f"console script not installed at {console_script}"

    # 6. importlib.metadata inside the venv must report version 2.0.0.
    r = subprocess.run(
        [
            str(venv_python),
            "-c",
            "from importlib.metadata import version; print(version('work-journal'))",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "2.0.0" in r.stdout, f"unexpected metadata version output: {r.stdout!r}"

    # 7. work-journal --version (run from a cwd OUTSIDE the repo) must print 2.0.0.
    external_cwd = tmp_path  # tmp_path is never inside REPO_ROOT
    r = subprocess.run(
        [str(console_script), "--version"],
        capture_output=True,
        text=True,
        cwd=str(external_cwd),
    )
    assert r.returncode == 0, (
        f"work-journal --version failed: rc={r.returncode}\nstdout={r.stdout}\nstderr={r.stderr}"
    )
    combined = r.stdout + r.stderr  # argparse --version writes to stdout on 3.4+
    assert "2.0.0" in combined, f"--version did not print 2.0.0; got {combined!r}"

    # 8. importlib.resources must resolve the wheel-shipped runtime resources from the venv,
    # with a cwd outside the repo so source-tree imports cannot mask the wheel.
    r = subprocess.run(
        [
            str(venv_python),
            "-c",
            (
                "import importlib.resources as r; "
                "assert r.files('work_journal.resources.scripts').joinpath('run-daily.ps1.template').is_file(); "
                "assert r.files('work_journal.resources.scripts').joinpath('run-heartbeat.ps1.template').is_file(); "
                "assert r.files('work_journal.summarize.prompts').joinpath('daily_v1.txt').is_file()"
            ),
        ],
        capture_output=True,
        text=True,
        cwd=str(external_cwd),
        check=False,
    )
    assert r.returncode == 0, (
        f"importlib.resources lookup failed in installed venv: "
        f"rc={r.returncode}\nstdout={r.stdout}\nstderr={r.stderr}"
    )
