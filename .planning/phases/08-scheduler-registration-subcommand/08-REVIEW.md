---
phase: 08-scheduler-registration-subcommand
reviewed: 2026-05-19T00:00:00Z
depth: standard
files_reviewed: 16
files_reviewed_list:
  - scripts/tests/install-tasks.Tests.ps1
  - scripts/tests/Uninstall.Tests.ps1
  - scripts/tests/Wrappers.Tests.ps1
  - src/work_journal/cli/__init__.py
  - src/work_journal/cli/install_schedule.py
  - src/work_journal/cli/uninstall_schedule.py
  - src/work_journal/resources/scripts/assert-tasks.ps1
  - src/work_journal/resources/scripts/install-tasks.ps1
  - src/work_journal/resources/scripts/run-daily.ps1.template
  - src/work_journal/resources/scripts/run-heartbeat.ps1.template
  - src/work_journal/resources/scripts/uninstall-tasks.ps1
  - tests/conftest.py
  - tests/test_install_schedule.py
  - tests/test_resources.py
  - tests/test_resources_packaging.py
  - tests/test_uninstall_schedule.py
findings:
  critical: 0
  warning: 5
  info: 4
  total: 9
status: issues_found
---

# Phase 8: Code Review Report

**Reviewed:** 2026-05-19
**Depth:** standard
**Files Reviewed:** 16
**Status:** issues_found

## Summary

Phase 8 adds two CLI subcommands (`install-schedule` / `uninstall-schedule`) that compose over five packaged PowerShell resources to register/remove the Daily and Heartbeat Windows Scheduled Tasks under `\WorkJournal\`. The implementation is generally sound: argv is list-form (no shell), `subprocess.run` uses `check=False` with explicit stderr surfacing into `WorkJournalError`, paths flow through `platformdirs.user_data_dir(..., appauthor=False)` matching the rest of the project, templates are loaded via `importlib.resources` (cwd-independent), and atomic temp+`os.replace` is used for the rendered wrappers.

No critical bugs found, but there are several real correctness concerns around (a) PowerShell single-quote injection in template substitution, (b) `subprocess.run` UTF-8 decoding of PowerShell stdout/stderr which is not necessarily UTF-8 encoded on output, and (c) the uninstall script's success accounting that can over-report removals. Several quality issues and test heuristics are also flagged.

## Warnings

### WR-01: PowerShell single-quote injection in rendered wrappers via `_render_template`

**File:** `src/work_journal/cli/install_schedule.py:67-87` (substitution); `src/work_journal/resources/scripts/run-daily.ps1.template:15-16`; `src/work_journal/resources/scripts/run-heartbeat.ps1.template:18-20`

**Issue:** `_render_template` performs `body.replace("{{" + key + "}}", val)` with `val` coming from `shutil.which("work-journal")` and `str(Path(shutil.which("copilot")).parent)`. The substitution lands inside single-quoted PowerShell strings, e.g. `& '{{WORK_JOURNAL_EXE}}' run` and `$env:PATH = '{{COPILOT_DIR}};' + $env:PATH`. PowerShell single-quoted strings have no escape mechanism other than doubling the quote (`''`). If the resolved path contains an apostrophe (legal on Windows in usernames, folder names, and `C:\Users\O'Brien\…`), the resulting wrapper breaks at parse time and — worse — turns the trailing fragment into executable PS. While not a typical attack surface (the path comes from `shutil.which` on a trusted PATH), this is fragile.

**Fix:** Escape single quotes in the substituted values before injecting them into single-quoted PS strings:
```python
def _ps_single_quote_escape(s: str) -> str:
    return s.replace("'", "''")

# in _render_template, after building subs:
subs_escaped = {k: _ps_single_quote_escape(v) for k, v in subs.items()}
```
Alternatively, validate paths reject `'` in pre-flight and raise `WorkJournalError`.

### WR-02: `subprocess.run(encoding="utf-8")` can `UnicodeDecodeError` on PowerShell output

**File:** `src/work_journal/cli/install_schedule.py:103-116`; `src/work_journal/cli/uninstall_schedule.py:43-56`

**Issue:** Both `_ps_invoke` calls pass `encoding="utf-8"` with the default `errors="strict"`. By default `powershell.exe` writes stdout/stderr in the console output code page (typically cp1252 on US-EN Windows; cp437 on some) — NOT UTF-8 unless `[Console]::OutputEncoding` is set or `chcp 65001` has been run. Any non-ASCII byte in PS output (a smart quote in an error message, a username with a diacritic, or PS 5.x's BOM-prefixed error formatting) will raise `UnicodeDecodeError` from inside `subprocess.run`, bypassing the WorkJournalError envelope entirely and presenting an opaque traceback to the user. This contradicts the comment "Windows default cp1252 mangles unicode in PS stderr" — passing `encoding="utf-8"` doesn't decode cp1252-encoded bytes correctly, it raises.

**Fix:** Either (a) use `errors="replace"`:
```python
proc = subprocess.run(
    [...],
    capture_output=True,
    encoding="utf-8",
    errors="replace",
    check=False,
)
```
or (b) prepend `[Console]::OutputEncoding = [System.Text.Encoding]::UTF8;` via `-Command` wrapping, or (c) decode bytes manually with a cp1252 fallback. Option (a) is the smallest safe fix.

### WR-03: `uninstall-tasks.ps1` counts removals before confirming success

**File:** `src/work_journal/resources/scripts/uninstall-tasks.ps1:19-28`

**Issue:** With `$ErrorActionPreference = 'Continue'` (line 19), `Unregister-ScheduledTask` (line 24) can emit non-terminating errors (e.g. access denied, COM glitch) and execution falls through to `$removed++` and `Write-Output "  removed \WorkJournal\$name"` regardless. The user is told the task was removed when in fact it may still be present. Downstream `assert-tasks.ps1` would catch this on a re-install, but the uninstall report itself becomes misleading.

**Fix:** Capture the error and only increment on success:
```powershell
$existing = Get-ScheduledTask -TaskPath '\WorkJournal\' -TaskName $name -ErrorAction SilentlyContinue
if ($existing) {
    Unregister-ScheduledTask -TaskPath '\WorkJournal\' -TaskName $name -Confirm:$false -ErrorAction SilentlyContinue -ErrorVariable unregErr
    if (-not $unregErr) {
        Write-Output "  removed \WorkJournal\$name"
        $removed++
    } else {
        Write-Warning "Failed to remove \WorkJournal\$name : $unregErr"
    }
}
```

### WR-04: No rollback on partial install — Daily registers, Heartbeat fails, system left half-configured

**File:** `src/work_journal/cli/install_schedule.py:180-205`

**Issue:** `cmd_install_schedule` registers the Daily task, then the Heartbeat task, then asserts. If the second `_ps_invoke` (Heartbeat) raises `WorkJournalError`, the Daily task is left registered. The post-install assertion at step 5 will then also fail on a re-attempt that itself fails (e.g. config has been broken in the meantime). The user sees an error but the system is in a partially-configured state; this couples poorly with the failure-notify ladder (the user gets a Teams DM saying "install failed" but the Daily task is silently still running on schedule).

**Fix:** Either (a) wrap the two registers + assert in a try/except that invokes the uninstall logic on failure, or (b) document that re-running `install-schedule` is the recovery path and have the doctor/heartbeat subcommands detect the half-configured state. At minimum, log a clear `install_schedule.partial_state` event when the second register fails so log greppability matches reality.

### WR-05: `assert-tasks.ps1` enum-to-string comparison for `LogonType` is fragile

**File:** `src/work_journal/resources/scripts/assert-tasks.ps1:23-25`

**Issue:** `$t.Principal.LogonType -ne 'Interactive'` compares a `Microsoft.PowerShell.Cmdletization.GeneratedTypes.ScheduledTask.LogonTypeEnum` value against a bare string. PowerShell's type coercion usually makes this work, but the same enum has been observed to round-trip as its integer value (3) when the task was created via certain COM paths, and the string comparison would then `-ne` against `'Interactive'` and throw spuriously. The same concern applies less strongly to `UserId` comparisons since `Principal.UserId` is genuinely a string.

**Fix:** Coerce both sides:
```powershell
if ([string]$t.Principal.LogonType -ne 'Interactive') { ... }
```
or compare via the enum's `Value__`/name explicitly.

## Info

### IN-01: `_render_template` silently accepts missing substitution keys

**File:** `src/work_journal/cli/install_schedule.py:79-80`

**Issue:** If a template ships a new `{{TOKEN}}` and the `subs` dict from `cmd_install_schedule` is not updated, `body.replace` silently leaves the literal placeholder text in the rendered wrapper, which then fails opaquely at Task Scheduler run-time (PS tries to execute `& '{{NEW_TOKEN}}' run`). A grep for residual `{{...}}` after substitution would catch this at install time.

**Fix:** After substitution, scan for any leftover `{{[A-Z_]+}}` and raise `WorkJournalError` if found.

### IN-02: `cli/__init__.py:262` line reference in install_schedule.py docstring is stale

**File:** `src/work_journal/cli/install_schedule.py:137`

**Issue:** Docstring says "propagate to cli/__init__.py:262" but the actual `WorkJournalError` handler block in `cli/__init__.py` starts around line 279. Comment will drift further as the file changes. Prefer a symbolic reference ("the central `WorkJournalError` handler in `main`") over line numbers.

**Fix:** Drop the line number; reference the handler by name.

### IN-03: Code duplication of `_ps_invoke` between install_schedule.py and uninstall_schedule.py

**File:** `src/work_journal/cli/install_schedule.py:90-124`; `src/work_journal/cli/uninstall_schedule.py:30-62`

**Issue:** The two `_ps_invoke` functions are byte-identical other than the docstring. The justification in `uninstall_schedule.py:31-41` (test seam for `subprocess.run` monkeypatching) is real, but the duplication means a fix to one (e.g. WR-02 above) must be applied twice. A shared helper that the two modules wrap with a thin local function that calls `subprocess.run` from their own namespace would keep the test seam intact and dedupe the logic.

**Fix:** Extract the body into `work_journal.cli._ps_runner._invoke_ps(cmd: list[str]) -> CompletedProcess` (no subprocess.run wrapping, just the wrapper logic) and have each module's local `_ps_invoke` do `proc = subprocess.run(cmd, ...)` then call the shared post-processor.

### IN-04: `test_sched_04_uninstall_script_uses_silently_continue` `if`-count heuristic is too loose

**File:** `tests/test_uninstall_schedule.py:129-138`

**Issue:** The test asserts `if_count >= unreg_count` to verify every `Unregister-ScheduledTask` is gated by an `if`. A regression that adds an unconditional `Unregister-ScheduledTask` plus an unrelated `if` statement elsewhere would still pass. A stricter check would parse the source and confirm each `Unregister-ScheduledTask` token is lexically inside an `if (...) { ... }` block, or simply assert `re.search(r"if\s*\([^)]*\$existing[^)]*\)\s*\{[^}]*Unregister-ScheduledTask", code, re.DOTALL)` to pin the actual conditional shape used today.

**Fix:** Tighten the regex to pin the conditional shape used in `uninstall-tasks.ps1`.

---

_Reviewed: 2026-05-19_
_Reviewer: Claude (gsd-code-reviewer)_
_Depth: standard_
