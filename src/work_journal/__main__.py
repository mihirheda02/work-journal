"""Module entrypoint -- enables `python -m work_journal <subcommand>`.

Mirrors the `[project.scripts]` `work-journal = work_journal.cli:main` shim so
PowerShell wrappers (run-daily.ps1, run-heartbeat.ps1) and install.ps1 can
invoke the CLI via the venv's python.exe directly. Avoids relying on the
`work-journal.exe` shim being on PATH inside Task Scheduler's stripped env
(D-03 in 05-CONTEXT.md).
"""
from __future__ import annotations

import sys

from work_journal.cli import main

if __name__ == "__main__":
    sys.exit(main())
