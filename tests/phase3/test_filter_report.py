"""Tests for FilterReport dataclass (Plan 03-01 Task 2)."""
from __future__ import annotations

from work_journal.filter.report import FilterReport


def test_empty_report_is_empty_day():
    report = FilterReport(per_source={}, dropped_layer1={})
    assert report.kept_total == 0
    assert report.is_empty_day is True


def test_kept_total_sums_across_sources(make_fetch_result, sample_pr_authored, sample_substantive_session, sample_work_item):
    # ado: kept=2, claude: kept=0, copilot: kept=1
    ado = make_fetch_result("ado", [sample_pr_authored, sample_work_item])
    claude = make_fetch_result("claude", [])
    copilot = make_fetch_result("copilot", [sample_substantive_session])
    report = FilterReport(
        per_source={"ado": ado, "claude": claude, "copilot": copilot},
        dropped_layer1={"ado": {}, "claude": {}, "copilot": {}},
    )
    assert report.kept_total == 3
    assert report.is_empty_day is False


def test_status_line_contains_ado_and_sessions(make_fetch_result, sample_pr_authored):
    ado = make_fetch_result("ado", [sample_pr_authored], dropped={"drive_by_no_comment": 1})
    claude = make_fetch_result("claude", [])
    report = FilterReport(
        per_source={"ado": ado, "claude": claude},
        dropped_layer1={"ado": {}, "claude": {}},
    )
    line = report.status_line()
    assert "ADO" in line
    assert "Sessions" in line
    # raw=2 (kept 1 + 1 dropped), kept=1
    assert "2" in line and "1" in line


def test_status_line_combines_claude_and_copilot(
    make_fetch_result, make_activity_item
):
    s1 = make_activity_item("coding_session", "claude", {"prompt_count": 5, "files_modified": ["x.py"], "commands_run": [], "project_path": "p", "intent": "i"})
    s2 = make_activity_item("coding_session", "claude", {"prompt_count": 4, "files_modified": ["y.py"], "commands_run": [], "project_path": "p", "intent": "i"})
    s3 = make_activity_item("coding_session", "copilot", {"prompt_count": 3, "files_modified": ["z.py"], "commands_run": [], "project_path": "p", "intent": "i"})
    claude = make_fetch_result("claude", [s1, s2])
    copilot = make_fetch_result("copilot", [s3])
    report = FilterReport(
        per_source={"claude": claude, "copilot": copilot},
        dropped_layer1={"claude": {}, "copilot": {}},
    )
    line = report.status_line()
    # claude raw=2 + copilot raw=1 = 3; same kept
    assert "Sessions: 3" in line
    assert "3 substantive" in line
