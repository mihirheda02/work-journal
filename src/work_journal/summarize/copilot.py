"""Hardened Copilot CLI subprocess wrapper (SUMM-01, Pitfall #1, #2, #4).

Flag set (CONTEXT Claude's Discretion + RESEARCH.md Pattern 1):
- absolute path via shutil.which (Task Scheduler PATH differs from shell)
- -p - to read prompt from stdin (avoid Windows ~8KB argv limit)
- --no-ask-user to suppress interactive confirmation
- encoding=utf-8 (Windows default cp1252 mangles unicode)
- env: NO_COLOR=1, TERM=dumb, PYTHONIOENCODING=utf-8 (suppress banner ANSI)
- timeout=180s default (bounded; raise SummarizerUnavailable on hang)
- shell=False (always)

Errors mapped to SummarizerUnavailable so the failure-notify ladder routes uniformly.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess

from work_journal.exceptions import SummarizerUnavailable
from work_journal.obs import get_logger

log = get_logger(__name__)

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[a-zA-Z]")


def _strip_ansi(s: str) -> str:
    return _ANSI_RE.sub("", s)


def _resolve_copilot() -> str:
    abs_path = shutil.which("copilot")
    if not abs_path:
        raise SummarizerUnavailable(
            "copilot CLI not found on PATH. Install GitHub Copilot CLI and re-run "
            "`work-journal doctor` to confirm availability."
        )
    return abs_path


def run_copilot(prompt: str, *, timeout_s: int = 180) -> str:
    abs_path = _resolve_copilot()
    log.info(
        "summarize.subprocess.start",
        abs_path=abs_path,
        prompt_bytes=len(prompt),
        timeout_s=timeout_s,
    )
    env = {
        **os.environ,
        "NO_COLOR": "1",
        "TERM": "dumb",
        "PYTHONIOENCODING": "utf-8",
    }
    try:
        result = subprocess.run(
            [abs_path, "-p", "-", "--no-ask-user"],
            input=prompt,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=timeout_s,
            shell=False,
            check=False,
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        log.error(
            "summarize.subprocess.timeout",
            abs_path=abs_path,
            timeout_s=timeout_s,
            error_type=type(exc).__name__,
        )
        raise SummarizerUnavailable(
            f"copilot timed out after {timeout_s}s"
        ) from exc
    except FileNotFoundError as exc:
        raise SummarizerUnavailable(
            f"copilot exe disappeared after which: {abs_path}"
        ) from exc

    log.info(
        "summarize.subprocess.end",
        rc=result.returncode,
        stdout_bytes=len(result.stdout or ""),
        stderr_bytes=len(result.stderr or ""),
    )

    if result.returncode != 0:
        raise SummarizerUnavailable(
            f"copilot rc={result.returncode}: {(result.stderr or '')[:500]}"
        )

    return _strip_ansi(result.stdout or "")
