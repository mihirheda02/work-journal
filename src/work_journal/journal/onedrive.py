"""OneDrive root discovery + monthly file path layout.

Per JOUR-01: <work-OneDrive>/work-journal/YYYY/MM.md (one markdown per month, year folders auto-created on write).
Per JOUR-06: OneDrive root discovered via %OneDriveCommercial% env var; explicit error if unset.

Path components are zero-formatted with explicit format strings (year:04d, month:02d)
- never user-supplied path segments - to mitigate threat T-1-03 (path traversal via injected date).
"""
from __future__ import annotations

import os
from pathlib import Path

from work_journal.exceptions import OneDriveOffline

JOURNAL_SUBDIR = "work-journal"
ONEDRIVE_ENV_VAR = "OneDriveCommercial"


def resolve_onedrive_root(env: dict[str, str] | None = None) -> Path:
    """Return Path(%OneDriveCommercial%). Raises OneDriveOffline if unset or path missing.

    Uses os.environ directly when no env override is given so that Windows'
    case-insensitive env lookup works (dict(os.environ) loses that property —
    keys are stored UPPER-CASED on Windows).
    """
    if env is not None:
        # Caller-supplied dict: do a case-insensitive lookup so the API behaves
        # the same regardless of which case the caller uses for the key.
        raw = ""
        target = ONEDRIVE_ENV_VAR.lower()
        for k, v in env.items():
            if k.lower() == target:
                raw = (v or "").strip()
                break
    else:
        raw = os.environ.get(ONEDRIVE_ENV_VAR, "").strip()
    if not raw:
        raise OneDriveOffline(
            f"%{ONEDRIVE_ENV_VAR}% env var is unset. "
            "Ensure OneDrive for Business is signed in and has completed initial sync."
        )
    root = Path(raw)
    if not root.exists():
        raise OneDriveOffline(
            f"%{ONEDRIVE_ENV_VAR}% resolves to {root} which does not exist on disk. "
            "Verify OneDrive client is running."
        )
    return root


def month_path(root: Path, year: int, month: int) -> Path:
    """Build the YYYY/MM.md path under <root>/work-journal/.

    year and month are integers; formatting is explicit (4-digit year, 2-digit month)
    to prevent any user-supplied string from influencing the path (T-1-03).
    """
    if not (1 <= month <= 12):
        raise ValueError(f"month must be 1-12, got {month}")
    if not (1900 <= year <= 9999):
        raise ValueError(f"year out of range: {year}")
    return root / JOURNAL_SUBDIR / f"{year:04d}" / f"{month:02d}.md"
