---
phase: 3
slug: filter-summarize
status: draft
nyquist_compliant: false
wave_0_complete: false
created: 2026-05-10
---

# Phase 3 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.
> Source: derived from `03-RESEARCH.md` § Validation Architecture (lines 367-405).
> Note: Phase 3 is **dry-run only** (stdout). OneDrive append/atomic-write tests belong to Phase 4.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest 7.x (per CLAUDE.md stack) |
| **Config file** | `pyproject.toml` `[tool.pytest.ini_options]` (verify in Wave 0) |
| **Quick run command** | `pytest tests/phase3 -x -q` |
| **Full suite command** | `pytest -x` |
| **Estimated runtime** | ~10 seconds (unit), ~30 seconds with integration mocks |

---

## Sampling Rate

- **After every task commit:** Run `pytest tests/phase3 -x -q`
- **After every plan wave:** Run `pytest -x`
- **Before `/gsd-verify-work`:** Full suite must be green AND one live `dry-run --date <today>` smoke
- **Max feedback latency:** 30 seconds

---

## Per-Task Verification Map

> Planner fills `Task ID`, `Plan`, `Wave`, `Requirement` columns. Test types and commands are pre-derived from RESEARCH.md.

| Task ID | Plan | Wave | Requirement | Threat Ref | Secure Behavior | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|------------|-----------------|-----------|-------------------|-------------|--------|
| (planner) | 01 | 1 | FILT-01 | — | Layer-1 drops ack/template/declined-meeting/drive-by-approval/abandoned-session items | unit | `pytest tests/phase3/test_filter_ado.py -x` | ❌ W0 | ⬜ pending |
| (planner) | 01 | 1 | FILT-02 | — | Per-source pre/post-filter counts emitted on `FilterReport` | unit | `pytest tests/phase3/test_filter_report.py -x` | ❌ W0 | ⬜ pending |
| (planner) | 01 | 1 | FILT-03 | — | Trivial AI sessions collapsed (no commit, < N edits) | unit | `pytest tests/phase3/test_filter_sessions.py -x` | ❌ W0 | ⬜ pending |
| (planner) | 01 | 1 | FILT-04 | — | Drive-by ADO approvals (LGTM-only review with no comments) dropped | unit | `pytest tests/phase3/test_filter_ado.py -x -k drive_by` | ❌ W0 | ⬜ pending |
| (planner) | 01 | 1 | FILT-05 | — | Empty day (zero qualifying ActivityItems) short-circuits before Copilot CLI invocation | unit | `pytest tests/phase3/test_empty_day.py -x` | ❌ W0 | ⬜ pending |
| (planner) | 02 | 2 | SUMM-01 | T-3-01 | Copilot CLI subprocess hardened: absolute path, `--no-ask-user`, `--deny-tool=*`, `encoding=utf-8`, `NO_COLOR=1`, `stdin=DEVNULL`, `timeout=`, ANSI strip | unit | `pytest tests/phase3/test_copilot_subprocess.py -x` | ❌ W0 | ⬜ pending |
| (planner) | 02 | 2 | SUMM-02 | — | Prompt forbids vague-collaboration verbs; per-bullet citation grammar enforced | unit | `pytest tests/phase3/test_prompt.py -x` | ❌ W0 | ⬜ pending |
| (planner) | 02 | 2 | SUMM-03 | — | Post-validation drops bullets without citations and bullets containing forbidden verbs | unit | `pytest tests/phase3/test_post_validate.py -x` | ❌ W0 | ⬜ pending |
| (planner) | 02 | 2 | SUMM-04 | — | Per-source filter status header rendered (e.g. `ADO: 12 → 3 substantive`) | unit | `pytest tests/phase3/test_render.py -x -k header` | ❌ W0 | ⬜ pending |
| (planner) | 03 | 3 | CLI-04 | — | `work-journal dry-run --date YYYY-MM-DD` prints summary to stdout, no file written | integration | `pytest tests/phase3/test_dry_run_cli.py -x` | ❌ W0 | ⬜ pending |
| (planner) | 03 | 3 | CLI-04 | — | End-to-end with mocked Copilot subprocess returning canned output | integration | `pytest tests/phase3/test_e2e.py -x` | ❌ W0 | ⬜ pending |
| (planner) | 03 | 3 | CLI-04 | — | Live Copilot smoke (manual gate) — real `dry-run --date <today>` produces valid output | manual | `python -m work_journal dry-run --date <today>` | n/a | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

- [ ] `tests/phase3/__init__.py`
- [ ] `tests/phase3/conftest.py` — fixtures: sample ADO JSONL, sample sessions JSONL, mocked subprocess factory, FilterReport builder
- [ ] `tests/phase3/test_filter_ado.py` — REQ FILT-01, FILT-04
- [ ] `tests/phase3/test_filter_sessions.py` — REQ FILT-03
- [ ] `tests/phase3/test_filter_report.py` — REQ FILT-02
- [ ] `tests/phase3/test_empty_day.py` — REQ FILT-05
- [ ] `tests/phase3/test_copilot_subprocess.py` — REQ SUMM-01 (uses monkeypatch on `subprocess.run`)
- [ ] `tests/phase3/test_prompt.py` — REQ SUMM-02 (regex/string assertions on rendered prompt)
- [ ] `tests/phase3/test_post_validate.py` — REQ SUMM-03
- [ ] `tests/phase3/test_render.py` — REQ SUMM-04
- [ ] `tests/phase3/test_dry_run_cli.py` — REQ CLI-04 (uses Click `CliRunner`)
- [ ] `tests/phase3/test_e2e.py` — REQ CLI-04 end-to-end
- [ ] Mock helper in `conftest.py`: `mock_copilot_subprocess` fixture returning canned JSON/markdown

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| Live Copilot CLI integration produces a valid bullets+citations summary | CLI-04, SUMM-01..03 | Requires authenticated `copilot.exe` and outbound network; subprocess mocks can't catch real flag-shape regressions across Copilot CLI versions | Run `python -m work_journal dry-run --date <yesterday>` on a real workday with non-empty ADO/sessions JSONL. Confirm: (a) no forbidden verbs, (b) every bullet cites a source, (c) per-source counts header present, (d) exit 0. |
| Empty-day honesty | FILT-05 | Requires a day with truly zero substantive items; can't be reliably synthesized in fixtures without becoming a tautology against the mock | Run dry-run against a known-quiet day (e.g. holiday); confirm Copilot CLI was NOT invoked (check structlog event `event="copilot_skipped" reason="empty_day"`). |

---

## Validation Sign-Off

- [ ] All tasks have `<automated>` verify or Wave 0 dependencies
- [ ] Sampling continuity: no 3 consecutive tasks without automated verify
- [ ] Wave 0 covers all MISSING references
- [ ] No watch-mode flags (no `--watch`, no `pytest-watch`)
- [ ] Feedback latency < 30s
- [ ] `nyquist_compliant: true` set in frontmatter
- [ ] Live Copilot smoke executed once before phase verification

**Approval:** pending
