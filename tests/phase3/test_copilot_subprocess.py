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
    assert captured["args"] == ["/fake/copilot", "-p", "-", "--no-ask-user"]
    kw = captured["kwargs"]
    assert kw["shell"] is False
    assert kw["encoding"] == "utf-8"
    assert kw["timeout"] == 180
    assert kw["env"]["NO_COLOR"] == "1"
    assert kw["env"]["TERM"] == "dumb"


def test_subprocess_passes_prompt_via_stdin(monkeypatch):
    from work_journal.summarize.copilot import run_copilot

    captured = _patch_copilot(
        monkeypatch,
        run_result=subprocess.CompletedProcess(
            args=[], returncode=0, stdout="", stderr=""
        ),
    )
    run_copilot("test prompt")
    assert captured["kwargs"]["input"] == "test prompt"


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
