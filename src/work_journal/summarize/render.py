"""Markdown renderer (D-09 layout, D-14 empty-day marker).

Returns BODY only. Phase 4 writer prepends `## YYYY-MM-DD` header.
"""
from __future__ import annotations

from work_journal.filter.report import FilterReport
from work_journal.summarize.post_validate import ValidationResult


def render_body(
    filter_report: FilterReport,
    validation_result: ValidationResult | None,
) -> str:
    status = filter_report.status_line()
    # Empty day (FILT-05): Copilot was skipped, validation_result is None
    if filter_report.is_empty_day or validation_result is None:
        return f"{status}\n_(no substantive activity)_"
    bullets = validation_result.bullets
    if not bullets:
        return f"{status}\n_(no substantive activity after validation)_"
    bullet_lines = "\n".join(
        f"- {b.get('text', '').rstrip()} {b.get('citation', '')}".rstrip()
        for b in bullets
    )
    return f"{status}\n\n{bullet_lines}"
