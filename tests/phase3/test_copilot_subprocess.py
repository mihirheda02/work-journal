"""Tests for work_journal.summarize.copilot — hardened subprocess wrapper."""
from __future__ import annotations

import subprocess

import pytest

from work_journal.exceptions import SummarizerUnavailable


def _patch_copilot(monkeypatch, *, which="/fake/copilot", run_result=None, run_exc=None):
    from work_journal.summarize import copilot as mod

    monkeypatch.setattr(mod.shutil, "which", lambda name: which)
    captured: dict = {}

    def fake_run(*args, **kwargs):
        captured["args"] = args[0] if args else None
        captured["kwargs"] = kwargs
        if run_exc is not None:
            raise run_exc
        return run_result

    monkeypatch.setattr(mod.subprocess, "run", fake_run)
    return captured


def test_missing_copilot_raises_summarizer_unavailable(monkeypatch):
    from work_journal.summarize import copilot as mod

    monkeypatch.setattr(mod.shutil, "which", lambda name: None)
    with pytest.raises(SummarizerUnavailable, match="PATH"):
        mod.run_copilot("anything")


def test_subprocess_invocation_uses_correct_argv(monkeypatch):
    from work_journal.summarize.copilot import run_copilot

    captured = _patch_copilot(
        monkeypatch,
        run_result=subprocess.CompletedProcess(
            args=[], returncode=0, stdout="", stderr=""
        ),
    )
    run_copilot("test prompt")
    argv = captured["args"]
    assert argv[0] == "/fake/copilot"
    assert argv[1] == "-p"
    # argv[2] is "@<temp-prompt-file>" — verify shape, not exact path
    assert argv[2].startswith("@")
    assert "wj-copilot-prompt-" in argv[2]
    assert "--allow-all-tools" in argv
    assert "--no-ask-user" in argv
    kw = captured["kwargs"]
    assert kw["shell"] is False
    assert kw["encoding"] == "utf-8"
    assert kw["timeout"] == 180
    assert kw["env"]["NO_COLOR"] == "1"
    assert kw["env"]["TERM"] == "dumb"


def test_subprocess_writes_prompt_to_temp_file(monkeypatch):
    """Prompt is delivered via @file (Copilot CLI 1.0.39+ does not read stdin)."""
    from work_journal.summarize.copilot import run_copilot

    captured = _patch_copilot(
        monkeypatch,
        run_result=subprocess.CompletedProcess(
            args=[], returncode=0, stdout="", stderr=""
        ),
    )
    # Capture the prompt file path BEFORE run_copilot's finally-block deletes it
    file_contents = {}

    real_run = captured  # unused; we just need a hook into subprocess.run timing
    from work_journal.summarize import copilot as mod

    orig_fake = mod.subprocess.run

    def capturing_run(*args, **kwargs):
        # The @-prefixed path is in argv[2]; read it before the finally-cleanup
        argv = args[0] if args else kwargs.get("args", [])
        for tok in argv:
            if isinstance(tok, str) and tok.startswith("@"):
                from pathlib import Path

                p = Path(tok[1:])
                if p.exists():
                    file_contents["body"] = p.read_text(encoding="utf-8")
        return orig_fake(*args, **kwargs)

    monkeypatch.setattr(mod.subprocess, "run", capturing_run)
    run_copilot("test prompt body ☃")
    assert file_contents.get("body") == "test prompt body ☃"


def test_prompt_file_cleaned_up_after_run(monkeypatch):
    """Temp prompt file is deleted in the wrapper's finally-block."""
    from pathlib import Path

    from work_journal.summarize import copilot as mod
    from work_journal.summarize.copilot import run_copilot

    monkeypatch.setattr(mod.shutil, "which", lambda name: "/fake/copilot")
    seen_paths: list[Path] = []

    def fake_run(*args, **kwargs):
        argv = args[0] if args else kwargs.get("args", [])
        for tok in argv:
            if isinstance(tok, str) and tok.startswith("@"):
                seen_paths.append(Path(tok[1:]))
        return subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")

    monkeypatch.setattr(mod.subprocess, "run", fake_run)
    run_copilot("p")
    assert seen_paths, "expected wrapper to write a prompt file"
    for p in seen_paths:
        assert not p.exists(), f"prompt file {p} should have been deleted"


def test_nonzero_rc_raises(monkeypatch):
    from work_journal.summarize.copilot import run_copilot

    _patch_copilot(
        monkeypatch,
        run_result=subprocess.CompletedProcess(
            args=[], returncode=1, stdout="", stderr="bad token"
        ),
    )
    with pytest.raises(SummarizerUnavailable) as ei:
        run_copilot("p")
    msg = str(ei.value)
    assert "rc=1" in msg
    assert "bad token" in msg


def test_timeout_raises(monkeypatch):
    from work_journal.summarize.copilot import run_copilot

    _patch_copilot(
        monkeypatch,
        run_exc=subprocess.TimeoutExpired(cmd="copilot", timeout=180),
    )
    with pytest.raises(SummarizerUnavailable, match="timed out"):
        run_copilot("p")


def test_ansi_stripped_from_stdout(monkeypatch):
    from work_journal.summarize.copilot import run_copilot

    _patch_copilot(
        monkeypatch,
        run_result=subprocess.CompletedProcess(
            args=[], returncode=0,
            stdout="\x1b[31mhello\x1b[0m world",
            stderr="",
        ),
    )
    out = run_copilot("p")
    assert out == "hello world"


def test_success_returns_stripped_stdout(monkeypatch):
    from work_journal.summarize.copilot import run_copilot

    canned = '```json\n{"bullets":[]}\n```'
    _patch_copilot(
        monkeypatch,
        run_result=subprocess.CompletedProcess(
            args=[], returncode=0, stdout=canned, stderr=""
        ),
    )
    assert run_copilot("p") == canned
