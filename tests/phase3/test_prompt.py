"""Tests for work_journal.summarize.prompt — template + digest builder."""
from __future__ import annotations

from work_journal.filter.report import FilterReport
from work_journal.summarize.prompt import (
    PROMPT_VERSION,
    _load_template,
    build_prompt,
)


def test_prompt_template_loads():
    text = _load_template()
    assert text
    assert "daily_v1" in text
    assert PROMPT_VERSION == "daily_v1"


def test_prompt_contains_forbidden_phrases_list():
    text = _load_template()
    assert "collaborated" in text
    assert "leveraged" in text


def test_prompt_contains_citation_grammar():
    text = _load_template()
    assert "[PR <id>]" in text
    assert "[WI <id>]" in text
    assert "[session:" in text


def test_build_prompt_includes_pr_citation_in_digest(make_activity_item, make_fetch_result):
    pr = make_activity_item(
        "pr_authored", "ado",
        {"pr_id": 12345, "title": "fix x"},
    )
    fr = FilterReport(
        per_source={"ado": make_fetch_result("ado", [pr])},
        dropped_layer1={"ado": {}},
    )
    prompt_text, digest_text, citations = build_prompt(fr)
    assert "[PR 12345]" in digest_text
    assert "[PR 12345]" in prompt_text
    assert "[PR 12345]" in citations


def test_build_prompt_includes_session_citation(make_activity_item, make_fetch_result):
    sess = make_activity_item(
        "coding_session", "claude",
        {
            "prompt_count": 8,
            "files_modified": ["a.py"],
            "commands_run": [],
            "project_path": "work-journal",
            "intent": "refactor",
        },
    )
    fr = FilterReport(
        per_source={"claude": make_fetch_result("claude", [sess])},
        dropped_layer1={"claude": {}},
    )
    _, digest_text, citations = build_prompt(fr)
    assert "[session: work-journal]" in digest_text
    assert "[session: work-journal]" in citations


def test_build_prompt_includes_work_item_citation(make_activity_item, make_fetch_result):
    wi = make_activity_item(
        "work_item", "ado",
        {"work_item_id": 999, "title": "ship feature"},
    )
    fr = FilterReport(
        per_source={"ado": make_fetch_result("ado", [wi])},
        dropped_layer1={"ado": {}},
    )
    _, digest_text, citations = build_prompt(fr)
    assert "[WI 999]" in digest_text
    assert "[WI 999]" in citations


def test_build_prompt_returns_three_tuple(make_activity_item, make_fetch_result):
    pr = make_activity_item("pr_authored", "ado", {"pr_id": 1, "title": "x"})
    fr = FilterReport(
        per_source={"ado": make_fetch_result("ado", [pr])},
        dropped_layer1={"ado": {}},
    )
    result = build_prompt(fr)
    assert isinstance(result, tuple)
    assert len(result) == 3
    prompt_text, digest_text, citations = result
    assert isinstance(prompt_text, str)
    assert isinstance(digest_text, str)
    assert isinstance(citations, set)


def test_build_prompt_citation_set_handles_windows_paths(
    make_activity_item, make_fetch_result
):
    """Regression: Windows session paths must round-trip through citation_set
    cleanly so post_validate.validate_output(stdout, citation_set) can match
    the LLM's emitted `[session: C:\\Users\\...]` against the digest's tokens
    without hitting the JSON-vs-raw backslash mismatch."""
    sess = make_activity_item(
        "coding_session", "claude",
        {
            "prompt_count": 8,
            "files_modified": ["a.py"],
            "commands_run": [],
            "project_path": r"C:\Users\mihirheda\source\repos\ifs",
            "intent": "debug IcM",
        },
    )
    fr = FilterReport(
        per_source={"claude": make_fetch_result("claude", [sess])},
        dropped_layer1={"claude": {}},
    )
    _, _, citations = build_prompt(fr)
    # Post-BR-02 fix: backslashes are normalized to forward slashes so the
    # citation token survives JSON round-trip without escape ambiguity.
    assert "[session: C:/Users/mihirheda/source/repos/ifs]" in citations


def test_session_citation_normalizes_backslashes_to_forward_slashes(
    make_activity_item, make_fetch_result
):
    """BR-02: session citations strip JSON-escape ambiguity by using
    forward slashes. The same literal must survive json.dumps -> json.loads
    round-trip and then match the citation_set.
    """
    import json as _json

    sess = make_activity_item(
        "coding_session", "claude",
        {
            "prompt_count": 8,
            "files_modified": ["a.py"],
            "commands_run": [],
            "project_path": r"C:\Users\mihirheda\source\repos\ifs",
            "intent": "debug",
        },
    )
    fr = FilterReport(
        per_source={"claude": make_fetch_result("claude", [sess])},
        dropped_layer1={"claude": {}},
    )
    _, digest_text, citations = build_prompt(fr)
    expected = "[session: C:/Users/mihirheda/source/repos/ifs]"
    assert expected in citations
    # The JSON-encoded digest_text must contain the same forward-slash form
    # (forward slashes are NOT JSON-escaped, so they survive round-trip
    # unchanged — that's the whole point).
    assert expected in digest_text
    # Round-trip a hypothetical LLM response that echoes the digest's citation
    fake_llm_payload = _json.dumps({"citation": expected})
    assert _json.loads(fake_llm_payload)["citation"] == expected
    assert _json.loads(fake_llm_payload)["citation"] in citations
