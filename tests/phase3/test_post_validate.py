"""Tests for work_journal.summarize.post_validate."""
from __future__ import annotations

import pytest

from work_journal.exceptions import PromptOutputInvalid
from work_journal.summarize.post_validate import validate_output


def _fence(json_str: str) -> str:
    return f"```json\n{json_str}\n```"


def test_no_fence_raises_prompt_output_invalid():
    with pytest.raises(PromptOutputInvalid, match="no fenced"):
        validate_output("just banner text", "digest")


def test_invalid_json_raises():
    stdout = _fence("{not json")
    with pytest.raises(PromptOutputInvalid, match="json decode"):
        validate_output(stdout, "digest")


def test_missing_bullets_key_raises():
    stdout = _fence('{"prompt_version":"daily_v1"}')
    with pytest.raises(PromptOutputInvalid, match="bullets"):
        validate_output(stdout, "digest")


def test_picks_last_fence():
    first = _fence('{"bullets":[{"text":"OLD","citation":"[PR 99]"}]}')
    second = _fence(
        '{"prompt_version":"daily_v1","bullets":'
        '[{"text":"x","citation":"[PR 1]"}]}'
    )
    stdout = first + "\nbanner\n" + second
    result = validate_output(stdout, "[PR 1]")
    assert len(result.bullets) == 1
    assert result.bullets[0]["text"] == "x"


def test_drops_bullet_without_citation():
    stdout = _fence('{"bullets":[{"text":"x","citation":""}]}')
    result = validate_output(stdout, "any digest")
    assert result.dropped.get("no_citation") == 1
    assert result.bullets == []


def test_drops_bullet_with_hallucinated_citation():
    stdout = _fence('{"bullets":[{"text":"x","citation":"[PR 99999]"}]}')
    result = validate_output(stdout, "digest with [PR 1] only")
    assert result.dropped.get("no_citation") == 1
    assert result.bullets == []


def test_keeps_bullet_with_valid_citation():
    stdout = _fence(
        '{"bullets":[{"text":"merged refactor","citation":"[PR 12345]"}]}'
    )
    result = validate_output(stdout, "digest contains [PR 12345] token")
    assert len(result.bullets) == 1


def test_over_25_words_warns_but_keeps():
    long_text = " ".join(["word"] * 30)
    stdout = _fence(
        '{"bullets":[{"text":"' + long_text + '","citation":"[PR 1]"}]}'
    )
    result = validate_output(stdout, "[PR 1]")
    assert len(result.bullets) == 1
    assert result.dropped == {} or "no_citation" not in result.dropped


def test_prompt_version_preserved():
    stdout = _fence('{"prompt_version":"daily_v1","bullets":[]}')
    result = validate_output(stdout, "digest")
    assert result.prompt_version == "daily_v1"


def test_non_dict_bullet_dropped_as_schema_mismatch():
    stdout = _fence(
        '{"bullets":[{"text":"a","citation":"[PR 1]"},"not a dict"]}'
    )
    result = validate_output(stdout, "[PR 1]")
    assert len(result.bullets) == 1
    assert result.dropped.get("schema_mismatch") == 1


def test_keeps_bullet_with_valid_citation_via_set():
    """Pass an explicit set[str] of valid tokens — the preferred shape."""
    stdout = _fence(
        '{"bullets":[{"text":"merged refactor","citation":"[PR 12345]"}]}'
    )
    result = validate_output(stdout, {"[PR 12345]", "[PR 99]"})
    assert len(result.bullets) == 1


def test_set_path_rejects_unknown_citation():
    stdout = _fence('{"bullets":[{"text":"x","citation":"[PR 999]"}]}')
    result = validate_output(stdout, {"[PR 12345]"})
    assert result.dropped.get("no_citation") == 1


def test_windows_path_session_citation_passes_via_set():
    r"""Regression: digest_text JSON-escapes `\` to `\\`, so substring match
    drops Windows-path session bullets. The set[str] path is exact-token
    match and must keep them.
    """
    win_path = r"C:\Users\mihirheda\source\repos\ifs"
    citation = f"[session: {win_path}]"
    # LLM produces single-backslash form after JSON decode
    stdout = _fence(
        '{"bullets":[{"text":"investigated icm","citation":"'
        + citation.replace("\\", "\\\\")  # re-encode for the JSON literal
        + '"}]}'
    )
    # set-membership form: must keep
    result_set = validate_output(stdout, {citation})
    assert len(result_set.bullets) == 1, (
        "set form must keep windows-path session citation"
    )
    # legacy substring-on-digest form: documents the pre-fix bug — digest_text
    # is JSON-serialized so contains `\\`, single-backslash citation is not
    # a substring.
    import json
    digest_text = json.dumps({"by_source": {"claude": [{"citation": citation}]}})
    result_str = validate_output(stdout, digest_text)
    assert len(result_str.bullets) == 0, (
        "legacy substring path drops windows-path citations (the bug)"
    )


def test_close_fence_without_trailing_newline_parses(monkeypatch):
    """BR-01: Copilot may emit `}` immediately followed by closing ```` fence
    on the same line (no trailing `\n` before fence). Validator must accept it.
    """
    stdout = '```json\n{"bullets":[{"text":"x","citation":"[PR 1]"}]}```'
    result = validate_output(stdout, {"[PR 1]"})
    assert len(result.bullets) == 1
