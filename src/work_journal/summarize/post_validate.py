"""Post-validation of Copilot CLI output (D-05, D-11, D-12).

- Extract LAST fenced ```json block (banners come first; output last).
- Citation substring check against the digest fed to the LLM (anti-hallucination).
- 25-word soft cap (warn-only; do NOT drop).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from work_journal.exceptions import PromptOutputInvalid
from work_journal.obs import get_logger

log = get_logger(__name__)

_FENCE_RE = re.compile(r"```json\s*\n(.+?)\n```", re.DOTALL)
_WORD_CAP = 25


@dataclass(frozen=True)
class ValidationResult:
    bullets: list[dict]
    dropped: dict[str, int] = field(default_factory=dict)
    prompt_version: str | None = None


def _bump(d: dict[str, int], k: str) -> None:
    d[k] = d.get(k, 0) + 1


def validate_output(stdout: str, digest_text: str) -> ValidationResult:
    matches = _FENCE_RE.findall(stdout)
    if not matches:
        snippet = (stdout or "")[:600].replace("\n", "\\n")
        log.error(
            "summarize.parse.fail",
            reason="no_fenced_json",
            stdout_bytes=len(stdout or ""),
            stdout_head=snippet,
        )
        raise PromptOutputInvalid("no fenced ```json block found in copilot stdout")

    raw = matches[-1]
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        log.error("summarize.parse.fail", reason="json_decode_error", error=str(exc))
        raise PromptOutputInvalid(f"json decode failed: {exc}") from exc

    if not isinstance(payload, dict) or "bullets" not in payload:
        log.error("summarize.parse.fail", reason="schema_mismatch")
        raise PromptOutputInvalid("payload missing 'bullets' key or not a dict")

    bullets_in = payload.get("bullets", [])
    if not isinstance(bullets_in, list):
        raise PromptOutputInvalid("'bullets' is not a list")

    kept: list[dict] = []
    dropped: dict[str, int] = {}

    for bullet in bullets_in:
        if not isinstance(bullet, dict):
            _bump(dropped, "schema_mismatch")
            log.info("validate.drop_bullet", reason="schema_mismatch")
            continue
        citation = bullet.get("citation", "")
        if not citation or citation not in digest_text:
            _bump(dropped, "no_citation")
            log.info("validate.drop_bullet", reason="no_citation")
            continue
        text = bullet.get("text", "")
        word_count = len(text.split())
        if word_count > _WORD_CAP:
            log.warning("validate.bullet_over_cap", words=word_count)
        kept.append(bullet)

    return ValidationResult(
        bullets=kept,
        dropped=dropped,
        prompt_version=payload.get("prompt_version"),
    )
