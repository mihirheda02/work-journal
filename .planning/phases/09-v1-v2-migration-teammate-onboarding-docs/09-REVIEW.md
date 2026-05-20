---
phase: 09-v1-v2-migration-teammate-onboarding-docs
reviewed: 2026-05-19T00:00:00Z
depth: standard
files_reviewed: 13
files_reviewed_list:
  - src/work_journal/migrate/__init__.py
  - src/work_journal/migrate/detect.py
  - src/work_journal/migrate/emit.py
  - src/work_journal/migrate/orchestrate.py
  - src/work_journal/config.py
  - src/work_journal/cli/init.py
  - scripts/onboard.ps1
  - tests/migrate/conftest.py
  - tests/migrate/test_detect.py
  - tests/migrate/test_idempotent.py
  - tests/migrate/test_log.py
  - tests/migrate/test_write.py
  - tests/test_config.py
findings:
  critical: 1
  warning: 6
  info: 4
  total: 11
fixed:
  critical: 1
  warning: 6
  info: 0
status: clean
---

# Phase 9: Code Review Report

**Reviewed:** 2026-05-19
**Depth:** standard
**Files Reviewed:** 13
**Status:** clean (all Critical + Warning findings fixed 2026-05-19; see 09-REVIEW-FIX.md)

## Fix status

| Finding | Status | Commit |
|---|---|---|
| CR-01 | fixed | 6804a5f |
| WR-01 | fixed | 04bb1cc |
| WR-02 | fixed | 4f5ca89 |
| WR-03 | fixed | 31428d6 |
| WR-04 | fixed | 430a68a |
| WR-05 | fixed | ec22ad4 |
| WR-06 | fixed | 0b3db98 |
| IN-01..IN-04 | deferred (Info-tier; out of scope for fix pass) | — |

## Summary

Phase 9 lands a small, well-contained migration package plus a teammate-facing onboarding orchestrator. The core architecture (detect → infer → emit, with a shared TOML renderer borrowed from `cli/init.py`) is sound; the two-stage idempotency gate (`_MIGRATION_ATTEMPTED` flag + `target.exists()`) correctly survives Wizard re-entry via the `Config.load(path=tmp)` validation gate. Security envelopes around subprocess (`shell=False`, list-argv, 10s timeouts) and `.env` parsing (allow-list + regex key shape, never mutates `os.environ`) are paranoid in the right way.

That said, two correctness issues are sharp enough to fix before ship:

1. The `_render_toml` re-entrant call during `init` emits a misleading `migrate.already_v2` log line pointing at the wizard's temp file — this pollutes the MIG-05 event taxonomy and will confuse forensic log reads.
2. `onboard.ps1` step 1 never runs `pipx ensurepath`, so on a fresh machine the `work-journal` shim is not yet on PATH when step 4 (`work-journal init`) executes — guaranteed mid-onboarding failure.

A handful of dead branches, partial-success log gaps, fragile `Path.cwd()` reliance, and one onboard.ps1 step-3 hostile contract round out the warning list.

## Critical Issues

### CR-01: onboard.ps1 never runs `pipx ensurepath` — `work-journal` shim missing from PATH in steps 4-7 on fresh machines

**File:** `scripts/onboard.ps1:34-49`
**Issue:** Step 1 does `pipx install --force <wheel>`. On a machine where `pipx` was *just* installed (the named remediation in step 1's failure message tells the user to run `python -m pip install --user pipx; then python -m pipx ensurepath`), but more importantly: even when `pipx` IS already on PATH, the location pipx writes shims into (`%USERPROFILE%\.local\bin` on Windows when using `--user`, or `%LOCALAPPDATA%\Programs\Python\PythonXX\Scripts` depending on install mode) is **not added to the current PowerShell session's `$env:Path`** unless the user has previously run `pipx ensurepath` AND opened a new shell. The orchestrator then calls `& work-journal init` at step 4. Result: `CommandNotFoundException` for every fresh-machine teammate.

This is the script's primary value proposition — a single `.\onboard.ps1` invocation that "just works" — and it will fail on every machine that didn't already have `work-journal` installed once before.

**Fix:** After step 1's `pipx install`, re-resolve the shim path and prepend it to the current session's PATH so steps 4-7 can find it. Minimal patch:

```powershell
& pipx install --force $wheels[0].FullName
if ($LASTEXITCODE -ne 0) { Write-StepFail 1 "pipx install exited $LASTEXITCODE" }

# pipx writes shims into a per-user dir that may not be on the parent shell's
# PATH yet. Run ensurepath (persists for future shells) AND prepend the bin
# dir to the current session so subsequent steps can resolve `work-journal`.
& pipx ensurepath 2>$null
$pipxBin = (& pipx environment --value PIPX_BIN_DIR 2>$null)
if ($pipxBin -and (Test-Path $pipxBin)) {
    if (-not ($env:Path -split ';' | Where-Object { $_ -eq $pipxBin })) {
        $env:Path = "$pipxBin;$env:Path"
    }
}
if (-not (Get-Command work-journal -ErrorAction SilentlyContinue)) {
    Write-StepFail 1 "work-journal shim not found after pipx install. Open a new PowerShell and re-run .\onboard.ps1, or run: pipx ensurepath; then restart PowerShell."
}
```

## Warnings

### WR-01: Wizard's `_write_config_atomic` validation gate emits a misleading `migrate.already_v2` log line for the temp file

**File:** `src/work_journal/migrate/orchestrate.py:74-76` (combined with `src/work_journal/cli/init.py:184-186`)
**Issue:** `_write_config_atomic` calls `Config.load(path=tmp)` as a final-gate validator. With the migration splice in `config.load()`, this triggers `migrate_v1_if_needed(tmp)`. On a fresh `work-journal init` run (no prior migration in process), gate 1 (`_MIGRATION_ATTEMPTED`) is False → set to True; gate 2 (`tmp.exists()`) is True because the wizard just wrote it → the orchestrator emits `migrate.already_v2 config_path=<...>.tmp.<pid>`.

This is functionally a no-op (correct behavior), but the MIG-05 event taxonomy says `migrate.already_v2` means "a valid v2 config already exists at the target path." Logging it against a `.tmp.<pid>` path makes greppable log forensics ("when did this user's v2 config first appear?") unreliable, and it consumes the per-process event slot, masking a real `migrate.no_v1_signals` or `migrate.completed` that would have fired had `Config.load()` been called on the real target later in the same process.

**Fix:** Either (a) skip the migration splice when `Config.load` is called with an explicit `path` argument that differs from `default_config_path()` (init's tmp-validation case is the canonical example), or (b) guard the call site at `_write_config_atomic` with a context manager that sets `_MIGRATION_ATTEMPTED = True` before calling and restores it after, so the validation path doesn't burn the per-process slot.

```python
# Option (a) — config.py:load()
def load(path: Path | None = None) -> Config:
    target = path if path is not None else default_config_path()
    # Only run the v1→v2 pre-check on the canonical config path. Tests and
    # the wizard's own .tmp.<pid> validation gate pass explicit paths and
    # must not trip the migration event taxonomy.
    if path is None:
        from work_journal.migrate import migrate_v1_if_needed
        migrate_v1_if_needed(target)
    ...
```

Note that option (a) requires updating `tests/test_config.py::test_load_invokes_migration_before_missing_raise` and `test_load_skips_real_migration_when_config_exists` to call `load()` without an explicit `path` argument.

### WR-02: `onboard.ps1` step 3 has hostile error contract — Get-Command returning $null does not throw

**File:** `scripts/onboard.ps1:67-73`
**Issue:** The whole step body is wrapped in `try { ... } catch { Write-StepFail 3 $_.Exception.Message }`. With `$ErrorActionPreference = 'Stop'`, the inner `Get-Command copilot -ErrorAction SilentlyContinue` returns `$null` (does NOT throw — `-ErrorAction SilentlyContinue` overrides the preference). The `if (-not $null)` branch fires `Write-StepFail 3` which calls `exit 3`. That `exit` IS caught by the surrounding `try/catch`?  No — `exit` terminates the script before the catch. But other PowerShell exceptions (e.g., a `PipelineStoppedException` on Ctrl+C, or a transient error on Get-Command itself bypassing SilentlyContinue) would land in the catch block and overwrite the original named remediation with a generic `$_.Exception.Message`, losing the actionable "winget install GitHub.cli" hint.

This isn't a crash, but it's a UX regression vs. step 1's style (which checks pipx presence outside the try/catch).

**Fix:** Move the presence check outside the try/catch, matching the step-1 pattern. The try/catch is only useful for steps that actually invoke external native commands.

```powershell
Write-Step 3 'GitHub Copilot CLI presence check'
if (-not (Get-Command copilot -ErrorAction SilentlyContinue)) {
    Write-StepFail 3 'copilot.exe not on PATH. Install: winget install GitHub.cli; then gh extension install github/gh-copilot'
}
Write-StepOk 3
```

### WR-03: `_probe_dotenv` walks `Path.cwd()` and `Path.cwd().parent` — `.env` shadowing from arbitrary directories

**File:** `src/work_journal/migrate/detect.py:227-235`
**Issue:** The probe scans `Path.cwd() / ".env"` first, then `Path.cwd().parent / ".env"` as the third candidate. On any system where a teammate happens to be `cd`'d into a directory containing a `.env` (extremely common — every Python/Node project root tends to have one), the first migration run will pick up that file's `WORK_JOURNAL_ADO_PROJECT` / `WORK_JOURNAL_ADO_ORG` / `WORK_JOURNAL_ADO_USER_EMAIL` values if present. Worse, on a clean teammate install, the script doesn't *need* the cwd `.env` at all (no v1 install), and a malicious `.env` planted in a shared writable directory would silently steer `ado.org` (potentially pointing the user's tool at an attacker-controlled ADO org for any subsequent `ado.user_email`-based attacks).

The allow-list (`_DOTENV_KEYS`) prevents leakage of arbitrary keys, but the three keys it DOES accept are exactly the ones that determine where the tool sends queries.

The threat is bounded: `target.exists()` short-circuits subsequent runs, and `MissingEnvVar` would surface if expansion failed. But "first-run hijack on Mihir's dev-install cwd" is real, and "first-run hijack on a teammate cwd that happens to contain a `.env`" is plausible.

**Fix:** Drop the `Path.cwd()` and `Path.cwd().parent` candidates entirely. The CONTEXT spec for v1 says `.env` only ever lived in either the v1 install dir (`%LOCALAPPDATA%/work-journal/.env`) or the dev-install repo root (Mihir's specific case). For Mihir's one-shot cutover, document the manual step to copy his repo `.env` into `%LOCALAPPDATA%/work-journal/` BEFORE running v2. This eliminates the cwd-attack surface entirely:

```python
def _probe_dotenv() -> dict[str, str]:
    candidates = [
        Path(platformdirs.user_data_dir("work-journal", appauthor=False)) / ".env",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return _parse_env_file(candidate)
    return {}
```

If the cwd-walk is genuinely required for Mihir's case, gate it behind an env var like `WORK_JOURNAL_MIGRATE_DOTENV_FROM_CWD=1` so the default secure path holds for teammates.

### WR-04: `infer_fields` produces dead `migrate.partial` branch in orchestrator (`missing` non-empty but `required_fields_satisfied(missing)` True is logically impossible)

**File:** `src/work_journal/migrate/emit.py:91-123` + `src/work_journal/migrate/orchestrate.py:124-130`
**Issue:** `infer_fields` only ever appends to `missing` the four strings `"ado.org"`, `"ado.project"`, `"ado.user_email"`, and `"journal.output_dir"`. `_REQUIRED_FIELD_PATHS` is exactly that set. So `required_fields_satisfied(missing) == not (_REQUIRED_FIELD_PATHS & set(missing))` is True if and only if `missing` is empty.

The orchestrator's post-write branch:

```python
if missing:
    log.info("migrate.partial", missing_fields=missing, remediation="work-journal init --reconfigure", **common_fields)
else:
    log.info("migrate.completed", **common_fields)
```

The `if missing:` branch is dead code today. This isn't a bug per se, but the comment above it explicitly anticipates "only OPTIONAL fields are missing" — that scenario never materializes because no optional field is ever added to `missing` by the current `infer_fields`.

**Fix:** Either (a) add the genuinely-optional fields that may be inferred-but-missing to `missing` (e.g., `"schedule.daily_time"` when the scheduled-task probe returns `None` AND the user has a v1 install — telling them "I defaulted to 17:30, change with reconfigure") so the partial branch becomes live, or (b) delete the dead branch and the `--reconfigure` remediation pathway in the orchestrator. Option (a) provides genuine MIG-05 value; option (b) reduces accidental complexity.

### WR-05: `write_migrated_config` ignores its `target` parameter for actual write, only uses it as post-hoc sanity check

**File:** `src/work_journal/migrate/emit.py:158-203`
**Issue:** The function signature `write_migrated_config(answers, target: Path)` implies `target` is the write destination. In fact, `_write_config_atomic` (imported from `cli/init.py`) hardcodes its destination as `default_config_path()`, and `write_migrated_config` only uses `target` as an after-the-fact sanity check (`if path != target: raise RuntimeError`).

This makes the function genuinely unusable with any non-default target — including in any future test that wants to write to a `tmp_path`-derived path. Tests work today only because the `tmp_state_dir` fixture monkeypatches `platformdirs.user_config_dir` so `default_config_path()` happens to equal the test's target.

If a future caller (e.g., a `--target` flag, a unit test that doesn't go through the platformdirs monkeypatch) passes an explicit `target`, the function will silently write to the WRONG location and then raise `RuntimeError` after the fact — leaving a stray config.toml at `default_config_path()` AND failing.

**Fix:** Either (a) remove the `target` parameter entirely (be explicit that this function only ever writes to `default_config_path()` — make the orchestrator call site simpler), or (b) plumb `target` through to `_write_config_atomic` so the function honors its signature. Option (a) matches existing behavior with less surface area; option (b) is more flexible. Recommend (a):

```python
def write_migrated_config(answers: dict[str, Any]) -> Path:
    """Atomically render answers to TOML and write to default_config_path()."""
    ...
    rendered = _render_toml(answers)
    return _write_config_atomic(rendered, validate=True)
```

And update orchestrator: `write_migrated_config(answers)` (drop the `target` arg).

### WR-06: `_probe_dotenv` swallows malformed file content silently — first-time-migration debugging is opaque

**File:** `src/work_journal/migrate/detect.py:185-216`
**Issue:** `_parse_env_file` silently drops lines that don't match the regex, lines whose key isn't in `_DOTENV_KEYS`, and returns `{}` on any `OSError`. There's no log emission at any level — not even `log.debug`. A teammate (or Mihir) puzzling over "why didn't migration pick up my `WORK_JOURNAL_ADO_PROJECT`?" has no signal: did the file exist? Was it readable? Was the line shape rejected? Was the key not in the allow-list?

For MIG-05's "explicit log line summarizing what it migrated" intent, the absence of any negative signal is itself a defect.

**Fix:** Emit `log.debug("migrate.probe.dotenv", path=str(path), keys_found=sorted(result.keys()))` after the parse (success or empty). Optionally `log.debug("migrate.probe.dotenv.unreadable", path=str(path), error=str(e))` in the `except OSError` arm. Default INFO-level production logs see nothing extra; verbose debugging gets the answer.

## Info

### IN-01: `MigrationSources.any()` shadows builtin `any`

**File:** `src/work_journal/migrate/detect.py:125-140`
**Issue:** Calling a method `.any()` on a dataclass that contains a `bool` field (`has_state_json`) is mildly confusing — `dataclass.any` reads as "does ANY field have a truthy value" but the actual semantics are bespoke (`has_state_json OR ado_org is not None OR ...`). Future readers may assume it delegates to Python's `any(astuple(self))` and add a new field without updating the method.

**Fix:** Rename to `has_any_signal()` to make the predicate intent explicit, and document that adding a new field to `MigrationSources` MUST also update this method. Or use `dataclasses.fields(self)` + a generator to make the method field-list-driven so additions are automatic.

### IN-02: `_probe_session_path` returns Path object that includes `~` in its docstring but resolves to absolute path

**File:** `src/work_journal/migrate/detect.py:170-178`
**Issue:** Docstring says "Returns the resolved Path iff the directory exists" but the function just does `Path.home() / rel` without `.resolve()`. The returned path is absolute (because `Path.home()` is absolute) but not symlink-resolved. The downstream `emit.py:115` does `str(sources.claude_sessions_path)`, which on Windows can produce paths with mixed slash style if home contains junctions. Minor; the renderer's `_q` normalizes `\` → `/` so it's masked.

**Fix:** Either call `.resolve(strict=True)` (and let the exception flow through to no-op the probe) for true canonical paths, or update the docstring to say "absolute (not necessarily canonical)."

### IN-03: README.md and docs/REFERENCE.md not loaded — doc accuracy review deferred

**File:** `README.md`, `docs/REFERENCE.md`
**Issue:** Per review scope guidance ("docs review — fewer concerns, mainly tone/accuracy"), these files were not deep-reviewed. The frontmatter still lists `README.md` as in-scope, but no findings are recorded against it. Visual / human review per PKG-06 SC #4 is the gate, not this automated review.

**Fix:** None — informational. Treat as out-of-scope for this pass; PKG-06 acceptance per Roadmap SC #4 is "Visual review of rewritten README §Common errors."

### IN-04: `orchestrate.py` uses module-attribute mutation pattern (`_detect._MIGRATION_ATTEMPTED = True`) — works but unusual

**File:** `src/work_journal/migrate/orchestrate.py:67-69`
**Issue:** The module docstring carefully explains why `_detect._MIGRATION_ATTEMPTED = True` is used instead of `from .detect import _MIGRATION_ATTEMPTED; _MIGRATION_ATTEMPTED = True`. This is correct Python semantics. However, accessing a single-underscore "module-private" symbol from another module is a convention violation that linters (ruff `SLF001`) will flag.

**Fix:** Either (a) make the flag explicitly public (rename to `MIGRATION_ATTEMPTED` and document it as the in-process gate), or (b) wrap the mutation in a public `detect.mark_migration_attempted()` / `detect.is_migration_attempted()` pair. Option (b) reads better at the call site and survives a ruff `SLF001` upgrade. The current code works; this is style.

---

_Reviewed: 2026-05-19_
_Reviewer: Claude (gsd-code-reviewer)_
_Depth: standard_
