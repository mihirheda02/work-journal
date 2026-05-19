"""`work-journal init`: interactive wizard for config.toml.

Plan 01 lands this module as a minimal stub so cli/__init__.py can lazy-import
`cmd_init` without ImportError on a fresh checkout. Plan 02 replaces the body
with the questionary-driven wizard implementation (INIT-01..06).
"""
from __future__ import annotations

from work_journal.obs import get_logger

log = get_logger(__name__)


def cmd_init(
    run_id: str,
    *,
    write_default: bool = False,
    reconfigure: bool = False,
) -> int:
    """Wizard entrypoint — stub until Plan 02 implements INIT-01..06."""
    raise NotImplementedError("Plan 02 implements cmd_init")
