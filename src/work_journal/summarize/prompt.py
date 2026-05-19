"""Prompt template loader + digest builder (D-05, D-07, D-10).

Citation tokens woven into digest_text so post-validator substring check (D-11) works.
"""
from __future__ import annotations

import importlib.resources
import json
from typing import Any

from work_journal.cli.fetch import _to_jsonable
from work_journal.filter.report import FilterReport
from work_journal.sources.base import ActivityItem

PROMPT_VERSION = "daily_v1"


def _load_template() -> str:
    """Load prompt template via importlib.resources so a pipx-installed wheel works.

    D-08: replaces the prior Path-based lookup (``__file__``-relative join into
    the ``prompts/`` directory) so the resource resolves correctly from an
    installed wheel with no source checkout.
    """
    return (
        importlib.resources.files("work_journal.summarize.prompts")
        .joinpath("daily_v1.txt")
        .read_text(encoding="utf-8")
    )


def _citation_for(item: ActivityItem) -> str:
    p = item.payload
    if item.kind == "pr_authored" or item.kind == "pr_review":
        return f"[PR {p.get('pr_id', 'unknown')}]"
    if item.kind == "work_item":
        return f"[WI {p.get('work_item_id', 'unknown')}]"
    if item.kind == "coding_session":
        # Normalize Windows backslashes to forward slashes so the citation
        # token has no JSON-escape ambiguity. After normalization, the same
        # literal string survives `json.dumps` -> `json.loads` round-trips
        # unchanged, removing the entire bug class that 5fcc6a0 partially
        # patched (BR-02 from 03-REVIEW.md).
        path = str(p.get("project_path", "unknown")).replace("\\", "/")
        return f"[session: {path}]"
    return f"[{item.kind}]"


def _digest_entry(item: ActivityItem) -> dict[str, Any]:
    return {
        "kind": item.kind,
        "source": item.source,
        "occurred_at": item.occurred_at.isoformat(),
        "citation": _citation_for(item),
        "payload": _to_jsonable(item.payload),
    }


def build_prompt(filter_report: FilterReport) -> tuple[str, str, set[str]]:
    """Return (prompt_text, digest_text, citation_set).

    digest_text is also embedded in prompt_text and kept on the return for
    backwards-compat with callers that log/inspect it. citation_set is the
    canonical anti-hallucination check input — pass it to
    `validate_output(stdout, citation_set)`.
    """
    template = _load_template()
    digest_obj = {
        "date_kept_count": filter_report.kept_total,
        "by_source": {
            name: [_digest_entry(it) for it in result.items]
            for name, result in filter_report.per_source.items()
        },
    }
    digest_text = json.dumps(digest_obj, indent=2, ensure_ascii=False)
    prompt_text = template + "\n" + digest_text + "\n"
    citation_set = {
        entry["citation"]
        for entries in digest_obj["by_source"].values()
        for entry in entries
    }
    return prompt_text, digest_text, citation_set
