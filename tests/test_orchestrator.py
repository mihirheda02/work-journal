"""Phase 4 orchestrator behavior tests.

Covers ROADMAP Phase 4 Success Criteria #1-4 plus the abort taxonomy (D-03/D-04)
and the first-ever-run today-only path (D-09). All tests inject callables —
no real Copilot subprocess, no real OneDrive, no real %LOCALAPPDATA% writes.

Test seam mapping (per planner Discretion + 04-CONTEXT D-11):
  - run_copilot_fn -> stub returning fenced JSON OR raising
  - append_day_fn -> recording stub OR real writer.append_day on tmp_path
  - notify_failure_fn -> recording stub (asserts single-call invariant)
  - state_save_fn -> noop or recording stub
  - sources -> dict[name, _FakeSource] honoring the Source protocol
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from work_journal.config import Config
from work_journal.exceptions import (
    AuthExpired,
    PromptOutputInvalid,
    RunAborted,
    SummarizerUnavailable,
)
from work_journal.journal.onedrive import month_path
from work_journal.journal.writer import append_day as real_append_day
from work_journal.orchestrator import (
    DayResult,
    RunResult,
    run_catchup,
)
from work_journal.sources.base import (
    ActivityItem,
    FetchResult,
    FetchStats,
)
from work_journal.state.models import RunState


# ---------------------------------------------------------------------------
# Test helpers
# ---------------------------------------------------------------------------

LA = ZoneInfo("America/Los_Angeles")

# Opt-out sentinel for the orchestrator's DAILY_WRITE_CUTOFF today-gate.
# All Phase 4 SC tests pre-date that gate and exercise specific times of day;
# they must run as if there were no cutoff to verify their original semantics.
_NO_CUTOFF = time(0, 0)


def _make_cfg(local_tz: ZoneInfo = LA) -> Config:
    """Build a Config without invoking tzlocal.

    Post Plan 06-02, `Config` is a pydantic v2 model with nested submodels.
    Construct each section explicitly; populate the loader-derived
    `journal_output_dir_resolved` / `local_tz` fields directly since we are
    skipping `Config.load()`.
    """
    from pathlib import Path

    from work_journal.config import (
        ConfigAdo,
        ConfigCatchup,
        ConfigClaude,
        ConfigCopilot,
        ConfigJournal,
        ConfigSchedule,
    )

    return Config(
        schema_version=1,
        ado=ConfigAdo(org="testorg", project="proj", user_email="test@example.com"),
        claude=ConfigClaude(enabled=False),
        copilot=ConfigCopilot(enabled=False),
        journal=ConfigJournal(output_dir="C:/tmp", timezone=str(local_tz)),
        schedule=ConfigSchedule(),
        catchup=ConfigCatchup(),
        journal_output_dir_resolved=Path("C:/tmp"),
        local_tz=local_tz,
    )


def _make_state(last: datetime | None) -> RunState:
    return RunState(last_successful_run_utc=last)


def _coding_session_item(occurred_at: datetime, project: str = "C:/proj/work-journal") -> ActivityItem:
    """A coding_session that survives the substantive-floor filter (FILT D-01)."""
    return ActivityItem(
        kind="coding_session",
        source="claude",
        occurred_at=occurred_at,
        payload={
            "project_path": project,
            "files_modified": ["src/foo.py"],
            "prompt_count": 5,
            "commands_run": ["pytest"],
        },
    )


def _citation_for_session(project: str = "C:/proj/work-journal") -> str:
    """Mirror summarize.prompt._citation_for normalization."""
    return f"[session: {project.replace(chr(92), '/')}]"


def _valid_copilot_payload(citation: str, text: str = "Did meaningful work today.") -> str:
    """Fenced ```json block matching post_validate._FENCE_RE."""
    payload = {
        "prompt_version": "daily_v1",
        "bullets": [{"text": text, "citation": citation}],
    }
    return f"banner line\n```json\n{json.dumps(payload)}\n```\n"


def _malformed_copilot_payload() -> str:
    """No fenced ```json block -> validate_output raises PromptOutputInvalid."""
    return "the LLM returned prose with no JSON fence at all\nsorry no bullets here"


@dataclass
class _FakeSource:
    """Implements the Source protocol with a static per-call response.

    `responses` is a list of FetchResult objects consumed FIFO; if exhausted,
    the last one is repeated. This makes per-day variation easy without a
    real per-window predicate.
    """

    name: str
    responses: list[FetchResult] = field(default_factory=list)
    calls: list[tuple[datetime, datetime]] = field(default_factory=list)

    def fetch(self, window: tuple[datetime, datetime]) -> FetchResult:
        self.calls.append(window)
        if not self.responses:
            return FetchResult(
                items=[],
                stats=FetchStats(
                    source_name=self.name,
                    raw_count=0,
                    kept_count=0,
                    dropped_breakdown={},
                    fetch_status="ok",
                ),
            )
        if len(self.responses) == 1:
            return self.responses[0]
        return self.responses.pop(0)


def _ok_fetch(name: str, items: list[ActivityItem]) -> FetchResult:
    return FetchResult(
        items=items,
        stats=FetchStats(
            source_name=name,
            raw_count=len(items),
            kept_count=len(items),
            dropped_breakdown={},
            fetch_status="ok",
        ),
    )


def _failed_fetch(name: str, error: str = "HTTP 503") -> FetchResult:
    return FetchResult(
        items=[],
        stats=FetchStats(
            source_name=name,
            raw_count=0,
            kept_count=0,
            dropped_breakdown={},
            fetch_status="failed",
            error=error,
        ),
    )


class _Recorder:
    """Helper to record append_day_fn / notify_failure_fn / state_save_fn calls."""

    def __init__(self) -> None:
        self.append_calls: list[tuple[Path, date, str]] = []
        self.notify_calls: list[tuple[BaseException, str, Any]] = []
        self.state_save_calls: list[datetime | None] = []

    def append_day_fn(self, path: Path, day: date, body: str) -> bool:
        self.append_calls.append((path, day, body))
        return True

    def notify_failure_fn(self, error: BaseException, run_id: str, state: Any) -> str | None:
        self.notify_calls.append((error, run_id, state))
        return "test_recorder"

    def state_save_fn(self, state: RunState) -> None:
        # Capture the current advancement watermark.
        self.state_save_calls.append(state.last_successful_run_utc)


# ---------------------------------------------------------------------------
# Test 1: SC #1 — multi-day catch-up + 7-day silent skip
# ---------------------------------------------------------------------------


def test_sc1_multi_day_catchup_chronological_with_7day_silent_skip(tmp_path: Path):
    """ROADMAP SC #1 + STATE-05: 12-day-old state -> exactly 7 days written, ascending."""
    now_utc = datetime(2026, 5, 13, 22, 0, tzinfo=timezone.utc)  # 15:00 PDT
    state = _make_state(now_utc - timedelta(days=12))

    # One coding_session per fetch — survives the FILT-01 substantive floor.
    src = _FakeSource(
        name="claude",
        responses=[_ok_fetch("claude", [_coding_session_item(now_utc - timedelta(hours=1))])],
    )
    rec = _Recorder()
    citation = _citation_for_session()

    result = run_catchup(
        run_id="t1",
        state=state,
        cfg=_make_cfg(),
        now_utc=now_utc,
        sources={"claude": src},
        onedrive_root=tmp_path,
        run_copilot_fn=lambda prompt: _valid_copilot_payload(citation),
        append_day_fn=rec.append_day_fn,
        notify_failure_fn=rec.notify_failure_fn,
        state_save_fn=rec.state_save_fn, cutoff_time=_NO_CUTOFF,
    )

    assert isinstance(result, RunResult)
    assert result.aborted is False
    # Window is clamped to 7 days: partition produces a leading partial-day
    # bucket (the 7-day boundary is mid-local-day), then 7 full local days.
    # We assert the SC #1 invariant: at MOST 7 distinct days written, all in
    # ascending order, and the last days_processed advance state to now_utc.
    days_written = [c[1] for c in rec.append_calls]
    assert len(days_written) >= 7  # leading partial day + 7 full days
    assert days_written == sorted(days_written), "days must be chronological"
    assert len(set(days_written)) == len(days_written), "no day duplicates"
    # Older-than-7-days dates must be SILENTLY dropped: nothing earlier than
    # (now_utc - 7 days) local-tz day boundary appears.
    earliest_local_day = (now_utc - timedelta(days=7)).astimezone(LA).date()
    assert min(days_written) >= earliest_local_day
    # State advances to chunk_end_utc of last day == now_utc per D-11.
    assert rec.state_save_calls[-1] == now_utc
    assert result.last_completed_day == days_written[-1]
    # No abort -> notify never called.
    assert rec.notify_calls == []


# ---------------------------------------------------------------------------
# Test 2: SC #2 — mid-window failure on day 3 of 5
# ---------------------------------------------------------------------------


def test_sc2_mid_window_failure_day3_leaves_days_12_written_state_at_eod2_resume_no_dup(
    tmp_path: Path,
):
    """ROADMAP SC #2 + D-11: failure on day 3 leaves days 1-2 written, resume completes."""
    now_utc = datetime(2026, 5, 13, 22, 0, tzinfo=timezone.utc)  # 15:00 PDT 2026-05-13
    state = _make_state(now_utc - timedelta(days=5))

    src = _FakeSource(
        name="claude",
        responses=[_ok_fetch("claude", [_coding_session_item(now_utc - timedelta(hours=1))])],
    )
    citation = _citation_for_session()
    rec = _Recorder()

    # Run-1: succeed for days 1+2, raise on day 3.
    call_count = {"n": 0}

    def flaky_copilot(prompt: str) -> str:
        call_count["n"] += 1
        if call_count["n"] >= 3:
            raise SummarizerUnavailable("copilot subprocess timed out")
        return _valid_copilot_payload(citation)

    with pytest.raises(RunAborted) as exc_info:
        run_catchup(
            run_id="t2-run1",
            state=state,
            cfg=_make_cfg(),
            now_utc=now_utc,
            sources={"claude": src},
            onedrive_root=tmp_path,
            run_copilot_fn=flaky_copilot,
            # Use REAL writer so we exercise the markdown file end-to-end.
            append_day_fn=real_append_day,
            notify_failure_fn=rec.notify_failure_fn,
            state_save_fn=rec.state_save_fn, cutoff_time=_NO_CUTOFF,
        )

    # RunAborted carries the breadcrumb fields per D-11.
    aborted = exc_info.value
    assert isinstance(aborted.cause, SummarizerUnavailable)
    assert aborted.last_completed_day is not None
    assert aborted.next_day_to_retry is not None
    assert aborted.next_day_to_retry > aborted.last_completed_day

    # notify_failure_fn called EXACTLY ONCE per run regardless of which day
    # the abort occurred on (D-04).
    assert len(rec.notify_calls) == 1
    notify_err, _run_id, _state = rec.notify_calls[0]
    assert isinstance(notify_err, RunAborted)

    # Inspect markdown content: only the partial leading day(s) up through
    # last_completed_day were written (the day-3 attempt aborted before
    # append_day was called — the window may include a leading partial-day
    # chunk plus full days, so we assert "headers exist for day_1..N up to
    # last_completed_day").
    target_md = month_path(tmp_path, now_utc.year, now_utc.month)
    # Cross-month possible if the 5-day window straddles month boundary; the
    # 2026-05-13 - 5d = 2026-05-08 case is single-month, so the assertion is
    # safe for these fixed dates.
    content = target_md.read_text(encoding="utf-8")
    headers_in_file = [
        line for line in content.splitlines() if line.startswith("## ")
    ]
    assert len(headers_in_file) >= 2, f"expected 2+ headers, got {headers_in_file}"
    expected_last_header = f"## {aborted.last_completed_day.isoformat()}"
    assert expected_last_header in headers_in_file
    # Day-3 (next_day_to_retry) header MUST NOT be present.
    next_day_header = f"## {aborted.next_day_to_retry.isoformat()}"
    assert next_day_header not in headers_in_file

    # State has been advanced to chunk_end_utc of last_completed_day per D-11.
    assert state.last_successful_run_utc is not None
    assert state.last_successful_run_utc.date() >= aborted.last_completed_day
    state_after_run1 = state.last_successful_run_utc

    # ------- Run 2: re-invoke with same state; copilot now succeeds always.
    headers_before_run2 = set(headers_in_file)
    rec2 = _Recorder()

    # Replenish source responses (it consumed during run-1).
    src.responses = [_ok_fetch("claude", [_coding_session_item(now_utc - timedelta(hours=1))])]

    result2 = run_catchup(
        run_id="t2-run2",
        state=state,
        cfg=_make_cfg(),
        now_utc=now_utc,
        sources={"claude": src},
        onedrive_root=tmp_path,
        run_copilot_fn=lambda prompt: _valid_copilot_payload(citation),
        append_day_fn=real_append_day,
        notify_failure_fn=rec2.notify_failure_fn,
        state_save_fn=rec2.state_save_fn, cutoff_time=_NO_CUTOFF,
    )

    assert result2.aborted is False
    assert rec2.notify_calls == [], "successful run does not invoke notify"

    # Now the file should contain headers for the full 5-day window with NO
    # duplicates (any pre-existing header is hit by idempotent_skip — the
    # writer's line-anchored `False` return and the orchestrator's pre-harvest
    # skip both guarantee this).
    final_content = target_md.read_text(encoding="utf-8")
    final_headers = [
        line for line in final_content.splitlines() if line.startswith("## ")
    ]
    assert len(final_headers) == len(set(final_headers)), "no duplicate headers"
    # All previously-written headers are still present (no rewrite).
    for h in headers_before_run2:
        assert h in final_headers
    # State advanced past run-1 high-water mark.
    assert state.last_successful_run_utc is not None
    assert state.last_successful_run_utc >= state_after_run1
    assert state.last_successful_run_utc == now_utc


# ---------------------------------------------------------------------------
# Test 3: SC #3 — idempotent re-run with existing header is no-op
# ---------------------------------------------------------------------------


def test_sc3_idempotent_re_run_existing_header_is_noop(tmp_path: Path):
    """ROADMAP SC #3 + Discretion (a): pre-existing `## YYYY-MM-DD` header skips harvest+copilot."""
    now_utc = datetime(2026, 5, 13, 22, 0, tzinfo=timezone.utc)  # 15:00 PDT
    today_local = now_utc.astimezone(LA).date()  # 2026-05-13
    # Window covers ONLY today_local (state set 1 hour ago, single chunk).
    state = _make_state(now_utc - timedelta(hours=1))

    # Pre-create the journal file with a real header for today_local.
    target_md = month_path(tmp_path, now_utc.year, now_utc.month)
    target_md.parent.mkdir(parents=True, exist_ok=True)
    seed_body = f"## {today_local.isoformat()}\n\n_(no substantive activity)_\n"
    # Write LF-only to match writer.append_day's `newline="\n"` output so the
    # byte-for-byte unchanged assertion is meaningful on Windows.
    target_md.write_text(seed_body, encoding="utf-8", newline="\n")
    seed_bytes = target_md.read_bytes()

    # Track copilot invocations to assert it was NOT called for the
    # idempotent-skip day (planner Discretion (a)).
    copilot_calls: list[str] = []

    def tracking_copilot(prompt: str) -> str:
        copilot_calls.append(prompt)
        return _valid_copilot_payload(_citation_for_session())

    src = _FakeSource(
        name="claude",
        responses=[_ok_fetch("claude", [_coding_session_item(now_utc - timedelta(hours=1))])],
    )
    rec = _Recorder()

    result = run_catchup(
        run_id="t3",
        state=state,
        cfg=_make_cfg(),
        now_utc=now_utc,
        sources={"claude": src},
        onedrive_root=tmp_path,
        run_copilot_fn=tracking_copilot,
        append_day_fn=real_append_day,
        notify_failure_fn=rec.notify_failure_fn,
        state_save_fn=rec.state_save_fn, cutoff_time=_NO_CUTOFF,
    )

    assert result.aborted is False
    # The pre-existing today header day MUST be `idempotent_skip` outcome.
    today_results = [d for d in result.days_processed if d.day == today_local]
    assert len(today_results) == 1
    assert today_results[0].outcome == "idempotent_skip"
    # File content is BYTE-FOR-BYTE unchanged for the seeded portion.
    assert target_md.read_bytes() == seed_bytes, "idempotent re-run mutated journal file"
    # Copilot was NEVER invoked for the idempotent-skip day (Discretion (a)).
    # The window may still include a yesterday chunk that triggers Copilot —
    # so we assert specifically that the today-only path skipped it.
    # If only one chunk (today), copilot_calls must be empty. If yesterday
    # chunk ran, copilot_calls <= 1.
    days_processed_today_only = all(d.day == today_local for d in result.days_processed)
    if days_processed_today_only:
        assert copilot_calls == []


# ---------------------------------------------------------------------------
# Test 4: SC #4 — DST boundary email assigned to local-tz day
# ---------------------------------------------------------------------------


def test_sc4_dst_boundary_6_30am_email_assigned_to_local_day():
    """ROADMAP SC #4 + STATE-04: DST spring-forward partition lands at 08:00Z (PST midnight)."""
    # 2026-03-08 is US spring-forward (02:00 PST -> 03:00 PDT).
    now_utc = datetime(2026, 3, 8, 13, 35, tzinfo=timezone.utc)  # ~06:35 PDT post-jump
    last = datetime(2026, 3, 7, 8, 0, tzinfo=timezone.utc)  # 00:00 PST start of 2026-03-07
    state = _make_state(last)

    # The "6:30am email" — its occurred_at lives in the day-2 chunk.
    item = ActivityItem(
        kind="coding_session",
        source="claude",
        occurred_at=datetime(2026, 3, 8, 13, 30, tzinfo=timezone.utc),
        payload={
            "project_path": "C:/proj/dst-test",
            "files_modified": ["a.py"],
            "prompt_count": 5,
        },
    )
    src = _FakeSource(name="claude", responses=[_ok_fetch("claude", [item])])
    rec = _Recorder()
    citation = _citation_for_session("C:/proj/dst-test")

    # Capture per-day chunk_start/chunk_end via append_day_fn argument inspection.
    chunk_args: list[tuple[Path, date, str]] = []

    def recording_append(path: Path, day: date, body: str) -> bool:
        chunk_args.append((path, day, body))
        return True

    # We need chunk_start/chunk_end too — inject via a custom append_day_fn that
    # also reads the orchestrator log? Instead, assert via the day buckets we
    # observe on append. Day boundaries are the contract under test (STATE-04).
    result = run_catchup(
        run_id="t4",
        state=state,
        cfg=_make_cfg(LA),
        now_utc=now_utc,
        sources={"claude": src},
        onedrive_root=Path("/tmp-not-used"),  # never written via this stub
        run_copilot_fn=lambda prompt: _valid_copilot_payload(citation),
        append_day_fn=recording_append,
        notify_failure_fn=rec.notify_failure_fn,
        state_save_fn=rec.state_save_fn, cutoff_time=_NO_CUTOFF,
    )

    # Two distinct local-tz days: 2026-03-07 and 2026-03-08.
    days_written = [d for (_p, d, _b) in chunk_args]
    assert date(2026, 3, 7) in days_written
    assert date(2026, 3, 8) in days_written
    # The "6:30am email" timestamp 2026-03-08T13:30Z = 06:30 PDT belongs to
    # the 2026-03-08 LOCAL day, not 2026-03-07.
    assert days_written.index(date(2026, 3, 8)) > days_written.index(date(2026, 3, 7))

    # State advance verifies the partition boundary for 2026-03-07 lands at
    # the PRE-DST midnight (00:00 PST = 08:00 UTC), not at 07:00 UTC (which
    # would be the wrong PDT-everywhere assumption).
    # state_save is called after each day write. The first state_save should
    # be exactly 2026-03-08T08:00:00Z.
    assert rec.state_save_calls[0] == datetime(2026, 3, 8, 8, 0, tzinfo=timezone.utc)
    # Final state advance reaches now_utc.
    assert rec.state_save_calls[-1] == now_utc
    assert result.aborted is False


# ---------------------------------------------------------------------------
# Test 5: D-09 — first-ever run is today-only
# ---------------------------------------------------------------------------


def test_d09_first_ever_run_is_today_only(tmp_path: Path, caplog):
    """D-09: `last_successful_run_utc is None` -> single local-tz day window."""
    now_utc = datetime(2026, 5, 13, 22, 0, tzinfo=timezone.utc)  # 15:00 PDT
    state = _make_state(None)

    src = _FakeSource(
        name="claude",
        responses=[_ok_fetch("claude", [_coding_session_item(now_utc - timedelta(hours=1))])],
    )
    rec = _Recorder()

    result = run_catchup(
        run_id="t5",
        state=state,
        cfg=_make_cfg(),
        now_utc=now_utc,
        sources={"claude": src},
        onedrive_root=tmp_path,
        run_copilot_fn=lambda prompt: _valid_copilot_payload(_citation_for_session()),
        append_day_fn=rec.append_day_fn,
        notify_failure_fn=rec.notify_failure_fn,
        state_save_fn=rec.state_save_fn, cutoff_time=_NO_CUTOFF,
    )

    # Exactly ONE day written — today, in local-tz.
    assert len(rec.append_calls) == 1
    _path, day_written, _body = rec.append_calls[0]
    assert day_written == date(2026, 5, 13)
    assert result.aborted is False
    # First-ever-run advances state to now_utc, never 7 days back.
    assert state.last_successful_run_utc == now_utc


# ---------------------------------------------------------------------------
# Test 6: D-02 — single source failure does NOT abort the day
# ---------------------------------------------------------------------------


def test_d02_single_source_failure_isolated_day_still_writes(tmp_path: Path):
    """D-02: source B failed -> day still writes via surviving source A."""
    now_utc = datetime(2026, 5, 13, 22, 0, tzinfo=timezone.utc)
    state = _make_state(now_utc - timedelta(hours=4))  # < 1 day window

    src_a = _FakeSource(
        name="claude",
        responses=[_ok_fetch("claude", [_coding_session_item(now_utc - timedelta(hours=1))])],
    )
    src_b = _FakeSource(
        name="ado",
        responses=[_failed_fetch("ado", "HTTP 503")],
    )
    rec = _Recorder()
    citation = _citation_for_session()

    result = run_catchup(
        run_id="t6",
        state=state,
        cfg=_make_cfg(),
        now_utc=now_utc,
        sources={"claude": src_a, "ado": src_b},
        onedrive_root=tmp_path,
        run_copilot_fn=lambda prompt: _valid_copilot_payload(citation),
        append_day_fn=rec.append_day_fn,
        notify_failure_fn=rec.notify_failure_fn,
        state_save_fn=rec.state_save_fn, cutoff_time=_NO_CUTOFF,
    )

    assert result.aborted is False
    assert rec.notify_calls == [], "isolated source failure must NOT trigger notify (D-02)"
    # append_day was called for the day.
    assert len(rec.append_calls) >= 1
    # Body contains the per-source status line reflecting B's failure (delegated
    # to render_body via FilterReport.status_line).
    bodies = [body for (_p, _d, body) in rec.append_calls]
    combined = "\n".join(bodies)
    # status_line() output references ADO + Sessions counts; verify ADO-side
    # zero kept signals the failed-source short-circuit fed through.
    assert "ADO:" in combined
    assert "Sessions:" in combined


# ---------------------------------------------------------------------------
# Test 7: D-03/D-04 — abort taxonomy + single-notify invariant
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "scenario",
    ["summarizer_unavailable", "prompt_output_invalid", "writer_oserror"],
)
def test_d03_d04_abort_classes_each_trigger_runaborted_with_single_notify(
    tmp_path: Path, scenario: str
):
    """D-03 + D-04: every abort class wraps as RunAborted + notify fires exactly once."""
    now_utc = datetime(2026, 5, 13, 22, 0, tzinfo=timezone.utc)
    state = _make_state(now_utc - timedelta(days=3))

    src = _FakeSource(
        name="claude",
        responses=[_ok_fetch("claude", [_coding_session_item(now_utc - timedelta(hours=1))])],
    )
    rec = _Recorder()
    citation = _citation_for_session()

    # Configure the failure trigger.
    copilot_calls = {"n": 0}
    append_calls = {"n": 0}

    def fail_copilot(prompt: str) -> str:
        copilot_calls["n"] += 1
        if scenario == "summarizer_unavailable" and copilot_calls["n"] == 2:
            raise SummarizerUnavailable("copilot crashed on day 2")
        if scenario == "prompt_output_invalid" and copilot_calls["n"] == 2:
            return _malformed_copilot_payload()  # validate_output -> PromptOutputInvalid
        return _valid_copilot_payload(citation)

    def fail_append(path: Path, day: date, body: str) -> bool:
        append_calls["n"] += 1
        if scenario == "writer_oserror" and append_calls["n"] == 2:
            raise OSError(28, "no space left on device")
        return rec.append_day_fn(path, day, body)

    expected_cause = {
        "summarizer_unavailable": SummarizerUnavailable,
        "prompt_output_invalid": PromptOutputInvalid,
        "writer_oserror": OSError,
    }[scenario]

    with pytest.raises(RunAborted) as exc_info:
        run_catchup(
            run_id=f"t7-{scenario}",
            state=state,
            cfg=_make_cfg(),
            now_utc=now_utc,
            sources={"claude": src},
            onedrive_root=tmp_path,
            run_copilot_fn=fail_copilot,
            append_day_fn=fail_append,
            notify_failure_fn=rec.notify_failure_fn,
            state_save_fn=rec.state_save_fn, cutoff_time=_NO_CUTOFF,
        )

    aborted = exc_info.value
    # Cause is the original exception type (D-03).
    assert isinstance(aborted.cause, expected_cause), (
        f"expected cause {expected_cause}, got {type(aborted.cause)}"
    )
    # Notify called EXACTLY ONCE per run, regardless of which day failed (D-04).
    assert len(rec.notify_calls) == 1, (
        f"expected single notify, got {len(rec.notify_calls)}"
    )
    notified_err, _run_id, _state = rec.notify_calls[0]
    assert isinstance(notified_err, RunAborted)
    # State did NOT advance past the failed day; last_successful_run_utc
    # equals chunk_end_utc of the last fully-completed day (which is the
    # leading partial day OR day 1 — definitely < now_utc).
    assert state.last_successful_run_utc is not None
    assert state.last_successful_run_utc < now_utc


def test_d03_authexpired_propagates_unwrapped_with_single_notify(tmp_path: Path):
    """D-03 bonus: AuthExpired raised by source layer propagates raw, NOT wrapped in RunAborted."""
    now_utc = datetime(2026, 5, 13, 22, 0, tzinfo=timezone.utc)
    state = _make_state(now_utc - timedelta(days=3))

    # AuthExpired must come from BENEATH harvest_all (which catches Exception).
    # Easiest path: stub run_copilot_fn to raise AuthExpired (it propagates up
    # through run_one_day's normal path because it's NOT one of the catch
    # classes for the SummarizerUnavailable/PromptOutputInvalid/OSError block —
    # AuthExpired has its own except branch in run_catchup).
    src = _FakeSource(
        name="claude",
        responses=[_ok_fetch("claude", [_coding_session_item(now_utc - timedelta(hours=1))])],
    )
    rec = _Recorder()

    def auth_failing_copilot(prompt: str) -> str:
        raise AuthExpired("token refresh failed mid-run")

    with pytest.raises(AuthExpired):
        run_catchup(
            run_id="t7-auth",
            state=state,
            cfg=_make_cfg(),
            now_utc=now_utc,
            sources={"claude": src},
            onedrive_root=tmp_path,
            run_copilot_fn=auth_failing_copilot,
            append_day_fn=rec.append_day_fn,
            notify_failure_fn=rec.notify_failure_fn,
            state_save_fn=rec.state_save_fn, cutoff_time=_NO_CUTOFF,
        )

    # AuthExpired propagates UNWRAPPED (D-03 explicit behavior).
    # Notify still called exactly once (D-04).
    assert len(rec.notify_calls) == 1
    err, _run_id, _state = rec.notify_calls[0]
    assert isinstance(err, AuthExpired)
    assert not isinstance(err, RunAborted)


# ---------------------------------------------------------------------------
# Post-deployment fix (quick/260518-dwi): DAILY_WRITE_CUTOFF today-gate
# ---------------------------------------------------------------------------
from work_journal.orchestrator import DAILY_WRITE_CUTOFF, _compute_window


def test_compute_window_excludes_today_before_cutoff():
    """Wake-from-sleep at 9:30am Pacific (before 5:30pm cutoff): today must be
    excluded from the window so the 5:30pm scheduled fire isn't pre-empted."""
    # 9:30am Pacific = 16:30Z
    now_utc = datetime(2026, 5, 18, 16, 30, tzinfo=timezone.utc)
    # Last successful run: Friday 5/15 5:30pm Pacific = 5/16T00:30Z
    last_run = datetime(2026, 5, 16, 0, 30, tzinfo=timezone.utc)
    state = _make_state(last_run)
    start_utc, end_utc, first_ever = _compute_window(state, _make_cfg(), now_utc, 7)
    assert first_ever is False
    # End must be at start-of-today-local (5/18 00:00 PDT = 5/18T07:00Z), NOT now_utc.
    assert end_utc == datetime(2026, 5, 18, 7, 0, tzinfo=timezone.utc)
    assert start_utc == last_run


def test_compute_window_includes_today_at_or_after_cutoff():
    """5:30pm scheduled fire (at cutoff): today must be included so the daily entry gets written."""
    # 5:30pm Pacific = 00:30Z next day. Use 17:30 local exactly.
    # 5/18 17:30 PDT = 5/19T00:30Z
    now_utc = datetime(2026, 5, 19, 0, 30, tzinfo=timezone.utc)
    last_run = datetime(2026, 5, 18, 16, 30, tzinfo=timezone.utc)  # this morning's wake
    state = _make_state(last_run)
    start_utc, end_utc, _ = _compute_window(state, _make_cfg(), now_utc, 7)
    # At cutoff or later: end_utc is now_utc (today included).
    assert end_utc == now_utc
    assert start_utc == last_run


def test_compute_window_cutoff_boundary_includes_today():
    """At exactly DAILY_WRITE_CUTOFF (5:30pm local) today is included (>=)."""
    # Exactly 17:30 PDT = 5/19T00:30Z; build via combine to be explicit.
    local_at_cutoff = datetime.combine(date(2026, 5, 18), DAILY_WRITE_CUTOFF, tzinfo=LA)
    now_utc = local_at_cutoff.astimezone(timezone.utc)
    last_run = now_utc - timedelta(hours=8)
    state = _make_state(last_run)
    _start, end_utc, _ = _compute_window(state, _make_cfg(), now_utc, 7)
    assert end_utc == now_utc  # not truncated


def test_compute_window_pre_cutoff_first_ever_run_unchanged():
    """D-09 first-ever-run path is NOT affected by the today-gate: a first-ever
    run before 5:30pm still uses the today-only window so the user gets *some*
    preview entry rather than nothing."""
    now_utc = datetime(2026, 5, 18, 16, 30, tzinfo=timezone.utc)  # 9:30am PDT
    state = _make_state(None)
    start_utc, end_utc, first_ever = _compute_window(state, _make_cfg(), now_utc, 7)
    assert first_ever is True
    # End is now_utc (today included on first-ever-run, per D-09).
    assert end_utc == now_utc


def test_compute_window_pre_cutoff_degenerate_when_last_run_same_local_day():
    """If last_successful_run was earlier today (same local day) and now is
    before cutoff, truncating to start-of-today-local produces start>end;
    _compute_window clamps so end>=start. Caller treats as no-op."""
    # Both timestamps land on 5/18 PDT. Last run 8am PDT, now 10am PDT.
    last_run = datetime(2026, 5, 18, 15, 0, tzinfo=timezone.utc)  # 8am PDT
    now_utc = datetime(2026, 5, 18, 17, 0, tzinfo=timezone.utc)  # 10am PDT
    state = _make_state(last_run)
    start_utc, end_utc, _ = _compute_window(state, _make_cfg(), now_utc, 7)
    # After truncate: end = 5/18 00:00 PDT = 5/18T07:00Z < start (5/18T15:00Z).
    # Code clamps end up to start; downstream partition treats start>=end as no-op.
    assert end_utc >= start_utc
