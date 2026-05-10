"""Tests for work_journal.summarize.render — markdown body renderer."""
from __future__ import annotations

from work_journal.filter.report import FilterReport
from work_journal.summarize.post_validate import ValidationResult
from work_journal.summarize.render import render_body


def test_empty_day_renders_marker():
    fr = FilterReport(per_source={}, dropped_layer1={})
    out = render_body(fr, None)
    assert "_(no substantive activity)_" in out
    assert "ADO" in out
    assert "Sessions" in out


def test_status_header_present_in_non_empty(make_activity_item, make_fetch_result):
    pr = make_activity_item("pr_authored", "ado", {"pr_id": 1, "title": "x"})
    fr = FilterReport(
        per_source={"ado": make_fetch_result("ado", [pr])},
        dropped_layer1={"ado": {}},
    )
    vr = ValidationResult(bullets=[{"text": "did x", "citation": "[PR 1]"}])
    out = render_body(fr, vr)
    first = out.split("\n")[0]
    assert first.startswith("_")
    assert "→" in first


def test_bullets_rendered_with_dash_prefix(make_activity_item, make_fetch_result):
    pr = make_activity_item("pr_authored", "ado", {"pr_id": 1, "title": "x"})
    fr = FilterReport(
        per_source={"ado": make_fetch_result("ado", [pr])},
        dropped_layer1={"ado": {}},
    )
    vr = ValidationResult(bullets=[{"text": "Merged x", "citation": "[PR 1]"}])
    out = render_body(fr, vr)
    assert "- Merged x [PR 1]" in out


def test_multiple_bullets_separated_by_newlines(make_activity_item, make_fetch_result):
    pr = make_activity_item("pr_authored", "ado", {"pr_id": 1, "title": "x"})
    fr = FilterReport(
        per_source={"ado": make_fetch_result("ado", [pr])},
        dropped_layer1={"ado": {}},
    )
    vr = ValidationResult(bullets=[
        {"text": "a", "citation": "[PR 1]"},
        {"text": "b", "citation": "[PR 2]"},
        {"text": "c", "citation": "[PR 3]"},
    ])
    out = render_body(fr, vr)
    bullet_lines = [ln for ln in out.split("\n") if ln.startswith("- ")]
    assert len(bullet_lines) == 3


def test_validation_dropped_all_renders_post_validation_marker(
    make_activity_item, make_fetch_result
):
    pr = make_activity_item("pr_authored", "ado", {"pr_id": 1, "title": "x"})
    fr = FilterReport(
        per_source={"ado": make_fetch_result("ado", [pr])},
        dropped_layer1={"ado": {}},
    )
    vr = ValidationResult(bullets=[])
    out = render_body(fr, vr)
    assert "_(no substantive activity after validation)_" in out


def test_no_double_header_emitted(make_activity_item, make_fetch_result):
    pr = make_activity_item("pr_authored", "ado", {"pr_id": 1, "title": "x"})
    fr = FilterReport(
        per_source={"ado": make_fetch_result("ado", [pr])},
        dropped_layer1={"ado": {}},
    )
    vr = ValidationResult(bullets=[{"text": "did x", "citation": "[PR 1]"}])
    out = render_body(fr, vr)
    assert "##" not in out
