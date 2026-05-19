---
phase: 9
slug: v1-v2-migration-teammate-onboarding-docs
status: draft
nyquist_compliant: false
wave_0_complete: false
created: 2026-05-19
---

# Phase 9 — Validation Strategy

> Per-phase validation contract for feedback sampling during execution.

---

## Test Infrastructure

| Property | Value |
|----------|-------|
| **Framework** | pytest 8.x (Python) + PSScriptAnalyzer (PowerShell) |
| **Config file** | `pyproject.toml` (`[tool.pytest.ini_options]`) |
| **Quick run command** | `pytest tests/unit/migrate -x --tb=short` |
| **Full suite command** | `pytest tests/ -x && pwsh -Command "Invoke-ScriptAnalyzer -Path scripts/onboard.ps1 -Severity Warning"` |
| **Estimated runtime** | ~10 seconds (unit) + ~5 seconds (PSScriptAnalyzer) |

---

## Sampling Rate

- **After every task commit:** Run `pytest tests/unit/migrate -x --tb=short`
- **After every plan wave:** Run full suite
- **Before `/gsd-verify-work`:** Full suite green + Mihir cutover smoke (manual)
- **Max feedback latency:** ~15 seconds

---

## Per-Task Verification Map

| Task ID | Plan | Wave | Requirement | Threat Ref | Secure Behavior | Test Type | Automated Command | File Exists | Status |
|---------|------|------|-------------|------------|-----------------|-----------|-------------------|-------------|--------|
| 09-XX-YY | TBD | TBD | PKG-06, MIG-01..05 | — | — | unit + manual | populated by planner per task | ❌ W0 | ⬜ pending |

*Populated by gsd-planner during plan generation. Status: ⬜ pending · ✅ green · ❌ red · ⚠️ flaky*

---

## Wave 0 Requirements

- [ ] `tests/unit/migrate/__init__.py` — package marker
- [ ] `tests/unit/migrate/conftest.py` — shared fixtures (`tmp_localappdata`, `mock_az_account_show`, `mock_get_scheduledtask`, `mock_onedrive_env`)
- [ ] `tests/unit/migrate/test_detect.py` — stubs for MIG-01, MIG-02, MIG-04 (v1 signal detection + no-op routing)
- [ ] `tests/unit/migrate/test_write.py` — stubs for MIG-01, MIG-03 (config.toml emission + state.json untouched)
- [ ] `tests/unit/migrate/test_idempotent.py` — stubs for MIG-02 (re-run no-op when v2 config present)
- [ ] `tests/unit/migrate/test_log.py` — stubs for MIG-05 (one log line per run, namespace assertions)

*Pattern: matches existing `tests/unit/{module}/test_{behavior}.py` convention from Phases 6-8.*

---

## Manual-Only Verifications

| Behavior | Requirement | Why Manual | Test Instructions |
|----------|-------------|------------|-------------------|
| Mihir's actual v1→v2 cutover end-to-end | MIG-01..05 (real-world smoke) | Requires real `%LOCALAPPDATA%`, real ADO org, real Task Scheduler state, real OneDrive — cannot reproduce in CI fixtures | Run the 6-step cutover sequence from CONTEXT.md `<specifics>` "Pre-release Mihir cutover sequence"; verify `work-journal doctor` green and next daily fires |
| Teammate clean-install end-to-end (Roadmap SC #4) | PKG-06 | Requires fresh Windows box with no v1 state — cannot fixture | Use a clean Windows VM or fresh user profile; `gh release download` → `.\onboard.ps1`; time the flow; verify <15 min and a journal entry appears next day |
| README common-errors copy review | Roadmap SC #4 | Editorial judgment, not code assertion | Mihir reads the rewritten README + docs/REFERENCE.md cold; confirms 4 SC-named errors are present, copy is teammate-tone, no first-person leakage |
| `onboard.ps1` step ordering matches Phase 8 D-D1 | D-05 | Cannot execute in CI (PowerShell + corp deps) | Mihir reads scripts/onboard.ps1; confirms 7 steps in the locked order with named-remediation strings |

---

## Validation Sign-Off

- [ ] All tasks have `<automated>` verify or Wave 0 dependencies
- [ ] Sampling continuity: no 3 consecutive tasks without automated verify
- [ ] Wave 0 covers all MISSING references
- [ ] No watch-mode flags
- [ ] Feedback latency < 15s
- [ ] `nyquist_compliant: true` set in frontmatter once planner fills the per-task map

**Approval:** pending
