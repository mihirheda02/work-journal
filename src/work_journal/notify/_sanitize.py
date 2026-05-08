"""Sanitize error/trace text before sending through notification rungs (T-1-05)."""
from __future__ import annotations

import re

# Match `access_token: eyJ...`, `refresh_token=0.AXoA...`, `Bearer xyz...`, `id_token = eyJ...`,
# `Authorization Bearer ...`. Replace the value portion with `***`. Case-insensitive.
_TOKEN_PATTERN = re.compile(
    r"(?i)\b(access_token|refresh_token|id_token|bearer|authorization)\b\s*[:=]?\s*[A-Za-z0-9._\-]{10,}"
)


def sanitize_for_notification(text: str) -> str:
    """Redact token-shaped substrings to keep them out of Teams/OneDrive/EventLog payloads."""
    if not text:
        return text
    return _TOKEN_PATTERN.sub(lambda m: f"{m.group(1)}=***", text)
