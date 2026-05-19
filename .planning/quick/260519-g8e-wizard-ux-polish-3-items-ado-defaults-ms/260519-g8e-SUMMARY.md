---
phase: quick-260519-g8e
plan: 01
subsystem: cli.init
tags: [wizard, ux, ado, defaults, probe]
requires: []
provides:
  - WIZ-UX-01-ado-defaults
  - WIZ-UX-02-resolved-path-hint
  - WIZ-UX-03-probe-progress
affects: [cli.init, resources.config.template]
key-files:
  modified:
    - src/work_journal/cli/init.py
    - src/work_journal/resources/config/default.toml.template
    - tests/cli/test_init_wizard.py
decisions: []
metrics:
  duration_minutes: ~15
  tasks_completed: 3
  tests_added: 6
  tests_total_after: 364
  completed_date: 2026-05-19
---

# Quick Task 260519-g8e: Wizard UX Polish (3 items) Summary

Three discrete UX polish items for `work-journal init` wizard: hardcode `msazure`/`One` defaults for ADO org/project so the common case is triple-Enter, surface what `${OneDriveCommercial}` resolves to in the prompt label, and bracket the silent `_probe_ado` call with `Probing Azure DevOps (org/project)...` + ✓/✗ so the user knows why the wizard pauses.

## Tasks Completed

### Task 1: ADO prompt defaults (msazure / One) + template update — `8ece74a`

- `src/work_journal/cli/init.py`: `_prompt_ado_org` default changed `current or ""` → `current or "msazure"`; `_prompt_ado_project` default changed `current or ""` → `current or "One"`. `_prompt_ado_user_email` unchanged (no default for personal value).
- `src/work_journal/resources/config/default.toml.template`: `org = "your-ado-org"` → `org = "msazure"`; `project = "Your Project"` → `project = "One"`. Comments and `user_email = "you@example.com"` unchanged.
- `tests/cli/test_init_wizard.py`: new test `test_ado_prompts_default_to_msazure_one` uses a `_CaptureFake` that records `default` per call and returns the captured default. Verifies (a) `_prompt_ado_org()` → default `"msazure"`, (b) `_prompt_ado_project()` → `"One"`, (c) `_prompt_ado_user_email()` → `""`, (d) `current="acme"` wins over hardcoded default (D-09 reconfigure semantics preserved).

### Task 2: Resolved-path hint for journal output dir prompt label — `3354323`

- `src/work_journal/cli/init.py`: `_prompt_journal_output_dir` now computes a label hint BEFORE the prompt loop. If `default` contains literal `${...}`, expands via `os.path.expandvars`, normalizes backslashes → forward slashes (Pitfall 8), and splices `" [resolves to: <path>]"` (or `" [resolves to: <unset>]"` when expansion leaves the token in place) before the trailing `:` from `_label()`. If no `${...}` in default, no hint. Return value unchanged — literal template still preserved (Pitfall 4).
- `tests/cli/test_init_wizard.py`: 3 new tests
  - `test_journal_dir_label_shows_resolved_path_when_var_set`: sets `OneDriveCommercial` to a tmp_path subdir; captures label; asserts hint contains the resolved absolute path; asserts return value is still the literal `${OneDriveCommercial}/work-journal`.
  - `test_journal_dir_label_shows_unset_marker_when_var_unset`: `monkeypatch.delenv("OneDriveCommercial", raising=False)`; first call captures `[resolves to: <unset>]` in label; existing unset-var guard rejects literal template; second call returns absolute existing path.
  - `test_journal_dir_label_omits_hint_when_no_var_reference`: passes `current=<absolute path>` so default has no `${...}`; asserts `"[resolves to:"` absent from label.

### Task 3: ADO probe progress indicator (stderr bracketing _probe_ado) — `1356ff0`

- `src/work_journal/cli/init.py`: `_prompt_ado_with_probe` now bracket-prints around the `_probe_ado(org)` call:
  - Pre-probe: `print(f"Probing Azure DevOps ({org}/{project})...", file=sys.stderr, flush=True)`
  - Success: `print("  ✓ reachable", file=sys.stderr, flush=True)` before the existing `log.info("init.ado_probe_ok", ...)`.
  - Failure: `print(f"  ✗ {e}", file=sys.stderr, flush=True)` as the first line of the `except (httpx.HTTPError, AuthExpired)` block, BEFORE the existing `last_err = e` assignment. The existing `\nADO probe failed (attempt N/M): ...\nRe-prompting...` block is preserved verbatim (distinct purpose: carries attempt counter + remediation hint).
- Uses literal Unicode `✓` (U+2713) and `✗` (U+2717); no encoding declaration needed (file already uses `from __future__ import annotations` and is UTF-8). No new dependency; no spinner.
- `tests/cli/test_init_wizard.py`: 2 new tests
  - `test_ado_probe_progress_success`: monkeypatched no-op probe; asserts `"Probing Azure DevOps (myorg/MyProject)..."` AND `"✓ reachable"` in `capsys.err`.
  - `test_ado_probe_progress_failure_then_success`: counter-based fake probe that raises `httpx.HTTPError("simulated 502")` first call, succeeds second; asserts both `"✗ simulated 502"` and `"✓ reachable"` in stderr; `call_count == 2`.

## Deviations from Plan

None. Plan executed exactly as written.

## Verification

- Task 1 gate: `pytest tests/cli/test_init_wizard.py::test_ado_prompts_default_to_msazure_one tests/cli/test_init_template_schema_parity.py` → green (D-13 parity gate intact).
- Task 2 gate: `pytest tests/cli/test_init_wizard.py -k "journal_dir_label or journal_output_dir_rejects_relative_path or journal_dir_missing"` → 6/6 green.
- Task 3 gate: `pytest tests/cli/test_init_wizard.py -k "ado_probe"` → 3/3 green (including pre-existing `test_ado_probe_failure_reprompts_then_aborts`).
- Plan-level: `pytest tests/cli/test_init_wizard.py tests/cli/test_init_template_schema_parity.py -q` → 28 passed.
- Full suite: `pytest tests/ -q` → **364 passed, 1 warning** (pre-existing structlog `format_exc_info` warning in `test_doctor_local_tz_failure_surfaces_remediation`, unrelated to this task).

## Success Criteria

- [x] `_prompt_ado_org` / `_prompt_ado_project` default to `"msazure"` / `"One"` when `current is None`
- [x] `_prompt_ado_user_email` still has no default
- [x] `default.toml.template` ships `org = "msazure"`, `project = "One"`
- [x] D-13 parity gate (`test_default_template_covers_every_required_field`) still green
- [x] `_prompt_journal_output_dir` label includes `[resolves to: <path>]` when `${VAR}` expands, `[resolves to: <unset>]` when unset, no hint otherwise
- [x] Returned value unchanged (literal template string preserved per Pitfall 4)
- [x] `_prompt_ado_with_probe` prints "Probing..." pre-probe + ✓/✗ post-probe to stderr
- [x] 6 new tests added (1 + 3 + 2), all green
- [x] No new runtime dependencies
- [x] No changes to retry-cap logic, atomic-write logic, render-toml logic, or any prompt return value

## Notes / Unexpected Interactions

- Test 2a needed an in-test re-monkeypatch of `OneDriveCommercial` to a writable tmp_path subtree because the documented constant `C:/Users/test/OneDrive - Acme/work-journal` is not creatable on the developer machine and the existence check would have failed before the label was captured. Resolved by pointing the env var at `tmp_path / "OneDrive - Acme"` and pre-creating the `work-journal` subdir.
- Windows console encoding: `pytest` capsys captures the underlying Python string regardless of console codepage, so Unicode ✓/✗ in stderr render cleanly under test. Python 3.12 on Win11 defaults stderr to UTF-8 (PEP 686), so production interactive runs are also clean. No `PYTHONIOENCODING` override needed.

## Self-Check: PASSED

Files:
- `src/work_journal/cli/init.py`: FOUND (modified)
- `src/work_journal/resources/config/default.toml.template`: FOUND (modified)
- `tests/cli/test_init_wizard.py`: FOUND (modified, +6 tests)

Commits:
- `8ece74a` — Task 1: feat(260519-g8e): default ADO org/project to msazure/One
- `3354323` — Task 2: feat(260519-g8e): show resolved path hint in journal-dir prompt label
- `1356ff0` — Task 3: feat(260519-g8e): add ADO probe progress indicator (stderr)
