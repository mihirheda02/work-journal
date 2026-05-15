"""`work-journal show [YYYY-MM]` -- monthly journal viewer (CLI-05).

Reads <OneDrive>/work-journal/YYYY/MM.md and emits to stdout. Auto-detects
glow/bat for pretty rendering; falls back to raw markdown.

Per D-05 (renderer detection order glow -> bat -> raw), D-06 (positional only),
D-07 (missing month -> friendly stderr + exit 0).

Exit codes:
  0  found and printed (or month missing -- friendly stderr per D-07)
  1  config error / OneDrive unresolved / invalid month format / renderer subprocess failed
  2  AuthExpired (n/a here -- no auth path; reserved for top-level handler)
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from datetime import datetime

from work_journal.config import Config, ConfigError, load_dotenv_if_present
from work_journal.exceptions import OneDriveOffline
from work_journal.journal.onedrive import month_path, resolve_onedrive_root
from work_journal.obs import get_logger

log = get_logger(__name__)


def cmd_show(*, run_id: str, month_arg: str | None) -> int:
    """Print a monthly journal file. See module docstring for exit code map."""
    env = load_dotenv_if_present()
    try:
        cfg = Config.from_env(env=env)
    except ConfigError as e:
        print(f"ERROR: config -- {e}", file=sys.stderr)
        return 1

    # Default month: derived from cfg.local_tz "now" per D-06.
    if month_arg is None:
        now_local = datetime.now(cfg.local_tz)
        year, month = now_local.year, now_local.month
    else:
        # Strict YYYY-MM parse. Both halves are passed to int() (raises
        # ValueError on non-digits). Path is built from int year, int month
        # downstream -- no string concatenation of user input into the path
        # (T-05-01 mitigation).
        try:
            parts = month_arg.split("-")
            if len(parts) != 2 or len(parts[0]) != 4 or len(parts[1]) != 2:
                raise ValueError(f"expected YYYY-MM, got {month_arg!r}")
            year, month = int(parts[0]), int(parts[1])
        except ValueError as e:
            print(f"ERROR: invalid month {month_arg!r} -- {e}", file=sys.stderr)
            return 1

    try:
        root = resolve_onedrive_root()
    except OneDriveOffline as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1

    try:
        mp = month_path(root, year, month)
    except ValueError as e:
        # month_path validates 1<=month<=12 and 1900<=year<=9999 (defense in depth).
        print(f"ERROR: invalid month {month_arg!r} -- {e}", file=sys.stderr)
        return 1

    log.info(
        "show.invoked",
        run_id=run_id,
        year=year,
        month=month,
        path=str(mp),
    )

    if not mp.exists():
        # D-07: missing month -> friendly stderr message + exit 0.
        print(f"No journal for {year:04d}-{month:02d} at {mp}", file=sys.stderr)
        log.info("show.month_missing", year=year, month=month, path=str(mp))
        return 0

    md_text = mp.read_text(encoding="utf-8")

    # Renderer detection order: glow -> bat -> raw fallback (D-05).
    renderer = shutil.which("glow") or shutil.which("bat")
    if renderer:
        is_bat = renderer.lower().endswith(("bat", "bat.exe"))
        cmd = [renderer, "-l", "md", "-"] if is_bat else [renderer, "-"]
        log.info("show.renderer_detected", renderer=renderer, is_bat=is_bat)
        # NOTE: do NOT pass capture_output=True or stdout=PIPE -- glow/bat
        # detect TTY on stdout and only colorize/page when inheriting it
        # (RESEARCH §4). input= feeds stdin only.
        result = subprocess.run(
            cmd,
            input=md_text,
            text=True,
            encoding="utf-8",
        )
        return result.returncode

    log.info("show.fallback_raw")
    sys.stdout.write(md_text)
    return 0
