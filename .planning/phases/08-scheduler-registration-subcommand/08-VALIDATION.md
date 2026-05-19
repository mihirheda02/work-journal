---
phase: 8
slug: scheduler-registration-subcommand
status: draft
nyquist_compliant: false
wave_0_complete: false
created: 2026-05-19
---

# Phase 8 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution. Detailed per-requirement validation matrix lives in `08-RESEARCH.md` § Validation Architecture; this file holds the infra contract + per-task verification map the planner fills in.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest 8.x (already in `pyproject.toml`) |
| **Config file** | `pyproject.toml` `[tool.pytest.ini_options]` |
| **Quick run command** | `pytest tests/test_install_schedule.py tests/test_uninstall_schedule.py -x -q` |
| **Full suite command** | `pytest -x -q` |
| **Estimated runtime** | ~15 seconds (mocked subprocess; no real Task Scheduler calls) |

Pester smoke (real Task Scheduler on Windows 11) is **manual-only** — see Manual-Only Verifications below.

---

## Sampling Rate

- **After every task commit:** Run quick command
- **After every plan wave:** Run full suite command
- **Before `/gsd-verify-work`:** Full suite must be green
- **Max feedback latency:** 15 seconds

---

## Per-Task Verification Map

*Planner populates this table during plan generation. One row per task; map to a REQ-ID and an automated command.*

| Task ID | Plan | Wave | Requirement | Threat Ref | Secure Behavior | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|------------|-----------------|-----------|-------------------|-------------|--------|
| _planner-fills_ | _NN_ | _N_ | REQ-{XX} | — | {expected behavior} | unit | `pytest tests/test_*.py::test_*` | ❌ W0 | ⬜ pending |

*Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

- [ ] `tests/test_install_schedule.py` — pytest module with mocked `subprocess.run`, mocked `shutil.which`, mocked `importlib.resources.as_file`, mocked `Config.load()`. Covers CWD-04, SCHED-01, SCHED-02, SCHED-03, SCHED-05.
- [ ] `tests/test_uninstall_schedule.py` — pytest module mocking `subprocess.run` for the uninstall PS shell-out. Covers SCHED-04 (safe-when-absent: exit 0 + "nothing to remove" stdout) and SCHED-04 (clean removal when present).
- [ ] `tests/test_resources_packaging.py` — asserts the four PS resources (`install-tasks.ps1`, `uninstall-tasks.ps1`, `run-daily.ps1.template`, `run-heartbeat.ps1.template`) are reachable via `importlib.resources.files("work_journal.resources.scripts")` and that `as_file()` yields a real on-disk path.
- [ ] `tests/conftest.py` — extend existing fixtures with `fake_pipx_paths` (monkeypatches `shutil.which` to return deterministic Windows-shaped paths for `work-journal.exe` and `copilot.exe`).
- [ ] `scripts/tests/install-tasks.Tests.ps1` — Pester smoke test (manual / dev-laptop) that exercises real `Register-ScheduledTask` against a throwaway `\WorkJournalTest\` path and asserts the post-install invariants from D-D3. Non-blocking for CI (no Windows runners in scope per project decisions).

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| Two tasks visible in `taskschd.msc` under `\WorkJournal\` with correct Action.Execute pointing at absolute `work-journal.exe` | SCHED-01 / CWD-04 | UI-only verification of cmdlet outcome; no programmatic equivalent that gives the same confidence as the actual Task Scheduler MMC | After `work-journal install-schedule`, open `taskschd.msc`, navigate to `Task Scheduler Library > WorkJournal`, double-click each task, verify Actions tab shows absolute path and no `cd` |
| Wake-from-sleep + missed-trigger replay | SCHED-02 (StartWhenAvailable + WakeToRun) | Cannot reasonably automate sleep/wake cycles in pytest | Suspend laptop, sleep past scheduled time, wake; verify task fires within Task Scheduler's catch-up window (logged event 200/201) |
| Heartbeat fires on the correct Thursday at the correct time | SCHED-05 | Requires real wall-clock + week-long observation | Install on Mon/Tue, observe heartbeat fires the following Thursday at `config.schedule.daily_time` |
| Re-running install after editing `config.toml` updates trigger time in-place | SCHED-03 | UI verification needed to confirm no duplicate; programmatic `Get-ScheduledTask` count check covered by Pester smoke | Edit `config.toml`, re-run `install-schedule`, open `taskschd.msc`, confirm task count = 2 and trigger time matches new config |

---

## Validation Sign-Off

- [ ] All tasks have `<automated>` verify or Wave 0 dependencies
- [ ] Sampling continuity: no 3 consecutive tasks without automated verify
- [ ] Wave 0 covers all MISSING references
- [ ] No watch-mode flags
- [ ] Feedback latency < 15s
- [ ] `nyquist_compliant: true` set in frontmatter

**Approval:** pending
