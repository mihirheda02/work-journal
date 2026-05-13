"""Hardened Copilot CLI subprocess wrapper (SUMM-01, Pitfall #1, #2, #4).

Copilot CLI 1.0.39+ invocation contract:
- absolute path via shutil.which (Task Scheduler PATH differs from shell)
- prompt written to a temp file, passed as ``-p @<abs_path>``. Copilot CLI's
  ``-p -`` does NOT read stdin — it treats ``-`` as a literal empty prompt and
  the agent then explores autonomously, never producing the requested output.
  The ``@<file>`` form is the documented way to pass large prompts and also
  sidesteps Windows' ~32KB CreateProcess argv limit.
- ``--allow-all-tools`` (per ``copilot --help``: "required for non-interactive
  mode"). Without it the CLI ignores the prompt body and runs in an exploratory
  chat mode that never produces deterministic output.
- ``--no-ask-user`` belt-and-braces against any residual prompts.
- encoding=utf-8 (Windows default cp1252 mangles unicode)
- env: NO_COLOR=1, TERM=dumb, PYTHONIOENCODING=utf-8 (suppress banner ANSI)
- timeout=180s default (bounded; raise SummarizerUnavailable on hang)
- shell=False (always)

Errors mapped to SummarizerUnavailable so the failure-notify ladder routes uniformly.
"""
from __future__ import annotations

import contextlib
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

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


def _write_prompt_file(prompt: str) -> Path:
    fd, name = tempfile.mkstemp(prefix="wj-copilot-prompt-", suffix=".txt")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        f.write(prompt)
    return Path(name)


def run_copilot(prompt: str, *, timeout_s: int = 180) -> str:
    abs_path = _resolve_copilot()
    prompt_file = _write_prompt_file(prompt)
    log.info(
        "summarize.subprocess.start",
        abs_path=abs_path,
        prompt_bytes=len(prompt),
        prompt_file=str(prompt_file),
        timeout_s=timeout_s,
    )
    env = {
        **os.environ,
        "NO_COLOR": "1",
        "TERM": "dumb",
        "PYTHONIOENCODING": "utf-8",
    }
    try:
        try:
            result = subprocess.run(
                [
                    abs_path,
                    "-p",
                    f"@{prompt_file}",
                    "--allow-all-tools",
                    "--no-ask-user",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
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
            stdout_head=(result.stdout or "")[:1200].replace("\n", "\\n"),
        )

        if result.returncode != 0:
            raise SummarizerUnavailable(
                f"copilot rc={result.returncode}: {(result.stderr or '')[:500]}"
            )

        return _strip_ansi(result.stdout or "")
    finally:
        with contextlib.suppress(OSError):
            prompt_file.unlink()
