---
phase: 5
slug: deployment-polish
status: draft
nyquist_compliant: false
wave_0_complete: false
created: 2026-05-15
---

# Phase 5 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.
> See `05-RESEARCH.md` § "Validation Architecture" for the full surface map.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework (Python)** | pytest 8.x (existing — see Phase 1/3/4 plans) |
| **Framework (PowerShell)** | Pester 5.x — smoke-only (single-user tool, full coverage is overkill) |
| **Config file** | `pyproject.toml` `[tool.pytest.ini_options]` |
| **Quick run command** | `pytest tests/cli/test_show.py -q` |
| **Full Python suite** | `pytest -q` |
| **Pester smoke** | `Invoke-Pester scripts/tests -Output Minimal` |
| **Estimated runtime** | Python ~5s; Pester smoke ~10s |

---

## Sampling Rate

- **After every task commit:** Run `pytest tests/cli/test_show.py -q` (or relevant new test file).
- **After every plan wave:** Run `pytest -q` (full Python suite).
- **PowerShell wrapper / install-script changes:** Run `Invoke-Pester scripts/tests -Output Minimal`.
- **Before `/gsd-verify-work`:** Both Python full suite and Pester smoke must be green; manual UAT (see below) executed at least once.
- **Max feedback latency:** ~15 seconds.

---

## Per-Task Verification Map

> Populated by the planner — one row per task. Planner derives `Test Type` and `Automated Command` from task type.

| Task ID | Plan | Wave | Requirement | Threat Ref | Secure Behavior | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|------------|-----------------|-----------|-------------------|-------------|--------|
| TBD     | TBD  | TBD  | TBD         | TBD        | TBD             | TBD       | TBD               | TBD         | ⬜      |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

Phase 5 wave 0 likely needs:

- [ ] `tests/cli/test_show.py` — stubs for CLI-05 (positional `[YYYY-MM]`, missing-month → exit 0 + stderr, renderer detection fallback)
- [ ] `tests/scripts/` directory — placeholder for any Pester `.Tests.ps1` files (planner decides exact files)
- [ ] Pester install in dev: documented in README only — Pester 5.x ships with Windows 10+ by default; no install task needed

*Existing pytest infrastructure already covers Phase 1/3/4 patterns; only the new `cli/show.py` module needs fresh test stubs.*

---

## Manual-Only Verifications

These behaviors require human interaction or real Windows Task Scheduler state and cannot be unit-tested.

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| Install script registers two scheduled tasks | DEPLOY-02, DEPLOY-03 | Touches real Task Scheduler | Run `scripts\install.ps1` on a clean checkout. Then `Get-ScheduledTask -TaskPath '\WorkJournal\'` must list `Daily` and `Heartbeat` with `LogonType=Interactive`, `RunLevel=Limited`, `StartWhenAvailable=True`, `WakeToRun=True`. |
| Daily task fires after laptop wakes from sleep | DEPLOY-03 (success criterion 2) | Requires real sleep + wake cycle | Disable network at 5:25pm, sleep laptop. Wake next morning. Verify journal entry exists in `<OneDrive>/work-journal/YYYY/MM.md` for the missed date AND today (catch-up logic from Phase 4). |
| Heartbeat toast appears on stale `last_successful_run` | DEPLOY-02 (heartbeat alarm) | Requires forcing stale state + visible toast | Set `state.json` `last_successful_run` to 8 days ago. Manually invoke `scripts\run-heartbeat.ps1`. Toast must appear in Action Center; Event Log entry written; exit code 3. |
| README walkthrough succeeds end-to-end | DEPLOY-04 (success criterion 3) | Validates docs against actual behavior | On a fresh user account: clone repo, follow README from "Prerequisites" through "Install" through first scheduled run. No step missing, no command typo, first 5:30pm run produces a journal entry. |
| `work-journal show` prints current month | CLI-05 | Real `glow`/`bat` PATH detection + non-ASCII rendering | After at least one journal entry exists: `work-journal show` (no args) prints current month's markdown. With `glow` installed: ANSI rendering. Without: raw markdown. `work-journal show 2099-01` prints `No journal for 2099-01 at <path>` to stderr, exit 0. |

---

## Validation Sign-Off

- [ ] All Python tasks have `<automated>` pytest verify or Wave 0 dependencies
- [ ] PowerShell wrapper/script tasks have at minimum a Pester smoke test OR an explicit manual UAT row above
- [ ] Sampling continuity: no 3 consecutive tasks without automated verify (manual UAT does not count toward continuity — pair each manual row with at least one adjacent automated test)
- [ ] Wave 0 covers all MISSING references
- [ ] No watch-mode flags in any test command
- [ ] Feedback latency < 30 seconds (Python suite + Pester smoke combined)
- [ ] `nyquist_compliant: true` set in frontmatter once planner has filled the per-task verification map

**Approval:** pending
