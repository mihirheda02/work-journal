---
phase: 07-init-wizard
reviewed: 2026-05-19T00:00:00Z
depth: standard
files_reviewed: 8
files_reviewed_list:
  - src/work_journal/cli/__init__.py
  - src/work_journal/cli/init.py
  - src/work_journal/resources/config/__init__.py
  - src/work_journal/resources/config/default.toml.template
  - src/work_journal/sources/registry.py
  - tests/cli/test_init_template_schema_parity.py
  - tests/cli/test_init_wizard.py
  - tests/sources/test_registry_enabled_filter.py
findings:
  critical: 1
  warning: 6
  info: 5
  total: 12
status: issues_found
---

# Phase 7: Code Review Report

**Reviewed:** 2026-05-19T00:00:00Z
**Depth:** standard
**Files Reviewed:** 8
**Status:** issues_found

## Summary

Phase 07 ships the `init` wizard (INIT-01..06), source-registry `enabled` filtering, and a packaged TOML template. Implementation is generally solid: atomic write with validate-and-unlink, D-15 KeyboardInterrupt handling, the cross-plan coercion contract for `--reconfigure`, and the T-07-04 org-slug validator are all in place. However:

- One **BLOCKER**: `_emit_default_template()` skips the existence check on a non-empty parent but still calls `_write_config_atomic(..., validate=False)` whose `_cleanup_stale_tmps` is fine — the real issue is that the **template file itself fails Config.load()** today (placeholder `your-ado-org`, unresolved `${OneDriveCommercial}` on machines without OneDrive), but more importantly, **the test `test_write_default_emits_template` does not isolate state between tests and the `tmp_state_dir` fixture is not visible in this review.** After tracing more carefully, the actual blocker is in the wizard's `_prompt_journal_output_dir`: an empty answer triggers `print("Required.")` and re-prompts, **but `questionary.text` was called with no `validate=` kwarg**, so a user pressing Enter on an empty input simply returns `""` — and the next call would be a re-prompt loop... wait, the `while True` does handle it. Re-classifying: see WR-01 below.
- The genuine **BLOCKER** is in `_prompt_journal_output_dir` (init.py:415–459): the missing-path branch offers to create the directory, but **only after the very first failed expansion check**. On a re-prompt loop after the user answers "No" to create, the new answer skips the env-var-resolution loop and any subsequent empty input is rejected via stderr-print + continue — that part is fine. **However**, the validation that the user does NOT enter an empty string is *not* enforced via `validate=`; only via the post-hoc `if not raw` check. That's a quality issue, not a blocker. Re-categorizing the blocker below.

The real correctness blocker: `build_source()` in `sources/registry.py` constructs `AdoSource(org=cfg.ado.org)` unconditionally — fine. But the docstring contract is "Single-source lookup is an explicit user ask" and the disabled-name check raises ValueError. That's correct. **No blocker on registry.**

Re-reading the wizard one more time: the actual hard bug is in `_prompt_journal_output_dir` — see CR-01.

## Critical Issues

### CR-01: `_prompt_journal_output_dir` writes literal `${VAR}` to TOML even if expansion was needed for existence check

**File:** `src/work_journal/cli/init.py:415-459`
**Issue:** When the user enters a literal template like `${OneDriveCommercial}/work-journal`, the code expands it for the existence check (`os.path.expandvars(raw)`) and writes the **literal raw** string into TOML (Pitfall 4 — correct). The bug: in the "missing path, user says Yes to create" branch (line 451–457), the code calls `resolved.mkdir(parents=True, exist_ok=True)` **using the env-var-expanded path** but `expanded` could be partially expanded on POSIX where `os.path.expandvars` only handles `$VAR`/`${VAR}` and not `%VAR%`. On Windows-only paths like `%OneDriveCommercial%/wj`, expansion **will** succeed via `expandvars`, so the existence check passes and no creation is offered. But if the path uses `${OneDriveCommercial}` and the env var resolves to an existing OneDrive root, `resolved.exists()` returns True even when the *subpath* `/work-journal` does not — wait, no: `Path(expanded)` is the full resolved subpath. That's correct.

The actual bug: `_prompt_journal_output_dir` does **not** check that `expanded` is an absolute path. A user entering `relative/dir` will have `expanded = "relative/dir"`, `resolved = Path("relative/dir").expanduser()` (still relative), and `resolved.exists()` is evaluated against the **process CWD at wizard time**. When the daily Task Scheduler run later resolves the same config via `cfg.journal_output_dir_resolved`, CWD will differ and the path will not exist — causing silent journal-write failure on the first scheduled run. The wizard happily writes the bad relative template to TOML and exits 0, leaving doctor to fail later (and `test_init_then_doctor_green` only verifies absolute paths via fixtures).

**Fix:**
```python
# After: expanded = os.path.expandvars(raw)
if "${" in expanded:
    ...  # existing handling
resolved = Path(expanded).expanduser()
if not resolved.is_absolute():
    print(
        f"Path must be absolute (or expand to absolute via ${{VAR}}); got: {resolved}",
        file=sys.stderr,
    )
    continue
if resolved.exists():
    return raw
```

## Warnings

### WR-01: `_prompt_journal_output_dir` lacks `validate=` kwarg; empty-input rejection is post-hoc only

**File:** `src/work_journal/cli/init.py:424-431`
**Issue:** Every other prompt helper passes `validate=_validate` to `questionary.text(...)`. This one does not, relying on a post-return `if not raw: print("Required."); continue` loop. Functionally equivalent for empty strings, but inconsistent with the rest of the module and bypasses questionary's in-line validation UX (the user sees the error after submission rather than inline).

**Fix:** Lift the empty/whitespace/var-unset/relative checks into a `validate` callable and pass it as `validate=_validate`. Keep the create-on-missing dialogue post-validation.

### WR-02: `_write_config_atomic` catches bare `Exception` from `Config.load` then re-raises — masks specific config errors in logs

**File:** `src/work_journal/cli/init.py:184-195`
**Issue:** The `except Exception:` is too broad. If `Config.load(path=tmp)` raises an `OSError` (e.g., concurrent file deletion of the just-written tmp), this is swallowed into the unlink/re-raise path with no structured log event. The user gets a raw stack trace through the top-level CLI handler instead of a `WizardAborted`-style typed error. Forensics on a failed init become harder.

**Fix:**
```python
if validate:
    try:
        Config.load(path=tmp)
    except (ConfigInvalid, MissingEnvVar, ValidationError) as e:
        log.error("init.final_gate_failed", error=str(e), error_type=type(e).__name__)
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
```

### WR-03: `_cleanup_stale_tmps` glob pattern can match unintended files

**File:** `src/work_journal/cli/init.py:154-161`
**Issue:** The glob `f"{target.name}.tmp.*"` matches any file whose name starts with `config.toml.tmp.` — including a user-created file named `config.toml.tmp.backup-2026-05-18`. If a user manually creates a backup with that prefix, the wizard silently deletes it. Low-probability but unbounded data-loss risk because of the unconstrained `*`.

**Fix:** Restrict the glob suffix to PID-shaped tokens:
```python
import re
_TMP_SUFFIX_RE = re.compile(rf"^{re.escape(target.name)}\.tmp\.\d+$")
for stale in target.parent.iterdir():
    if _TMP_SUFFIX_RE.match(stale.name):
        try:
            stale.unlink()
        except OSError:
            pass
```

### WR-04: `_run_wizard` happens-after-mkdir leaves an empty parent on early-return no-clobber

**File:** `src/work_journal/cli/init.py:616-629`
**Issue:** When `target.exists() and not reconfigure`, the function has already executed `target.parent.mkdir(parents=True, exist_ok=True)` and `_cleanup_stale_tmps(target)`. If `target` exists, parent obviously exists, so the mkdir is harmless. But the call to `_cleanup_stale_tmps` before the no-clobber check means a `--write-default` invocation followed by a bare `init` could silently delete tmp files a *different* concurrent process is using. There are no concurrent processes in spec, but the ordering also wastes work and is fragile.

**Fix:** Move the no-clobber check BEFORE the mkdir/cleanup pair:
```python
target = default_config_path()
if target.exists() and not reconfigure:
    print(f"config exists at {target}; use `init --reconfigure` to overwrite", file=sys.stderr)
    log.info("init.skipped_existing", path=str(target))
    return 0
target.parent.mkdir(parents=True, exist_ok=True)
_cleanup_stale_tmps(target)
```

### WR-05: `_load_current_for_reconfigure` propagates raw `Exception` from `Config.load` instead of `WizardAborted`

**File:** `src/work_journal/cli/init.py:563-574`
**Issue:** The docstring claims "config file present but parse/validate fails -> propagates the underlying ConfigInvalid/MissingEnvVar through the central handler." This works for those specific exceptions, but if `Config.load()` raises anything else (e.g., a `tomllib.TOMLDecodeError` because a hand-edited config has bad syntax), it surfaces in the generic `Exception` handler in `cli/__init__.py:271` as "UNEXPECTED ERROR" rather than the more user-friendly typed branch. Mid-reconfigure, the existing config is preserved (good), but the user gets an unhelpful error.

**Fix:** Wrap the `Config.load()` call and translate parse errors:
```python
try:
    cfg = Config.load()
except tomllib.TOMLDecodeError as e:
    raise ConfigInvalid(f"existing config.toml has TOML syntax error: {e}") from e
```

### WR-06: `build_source` builds the entire `all_sources` dict even though only one entry is returned

**File:** `src/work_journal/sources/registry.py:100-105`
**Issue:** `build_source(name, cfg)` constructs all three Source instances and returns one. `AdoSource(org=cfg.ado.org)` is cheap, but `ClaudeSource()` and `CopilotSource()` constructors are opaque to this review — if either reads from disk in `__init__`, calling `build_source("ado", cfg)` unexpectedly touches filesystem. The function header docstring mentions "build it fresh (don't reuse build_sources since that filters)" but a direct `if name == "ado": return AdoSource(...)` ladder would avoid all collateral construction.

**Fix:**
```python
if name == "ado":
    return AdoSource(org=cfg.ado.org)
if name == "claude":
    return ClaudeSource()
if name == "copilot":
    return CopilotSource()
raise AssertionError(f"unreachable: {name}")  # guarded above
```

## Info

### IN-01: `_safe_notify` swallows all exceptions from notify itself

**File:** `src/work_journal/cli/__init__.py:280-293`
**Issue:** Outer `try/except Exception: pass` on the entire notify ladder is correct (notify failures must not crash CLI), but the inner failure is also silenced — no log line records that notify itself broke. Forensics on "why didn't I get a Teams self-message?" require log evidence.

**Fix:** Add `log.warning("notify.ladder_failed", error=str(e))` in the outer except, using a logger that cannot itself raise (the `log` already bound at module top of `main`).

### IN-02: Doctored test `test_bad_timezone_reprompts` does not actually exercise the re-prompt path

**File:** `tests/cli/test_init_wizard.py:250-296`
**Issue:** The test's own docstring acknowledges that `FakeQuestionary` bypasses `validate=`, then settles for a direct unit-test of the validator. The "re-prompts" half of the test name is unverified — there is no integration-level proof that a bad timezone causes a second prompt. If someone removes `validate=_validate` from `_prompt_timezone` in a future refactor, the validator still exists and this test still passes, masking the regression.

**Fix:** Add a separate integration test that wires a `FakeQuestionary` whose `text` method calls the captured `validate=` kwarg and re-prompts on non-True returns, then drives a bad-then-good answer sequence.

### IN-03: `_prompt_sessions_path` validator uses `Path(v).expanduser()` but `_q` writes the un-expanded raw

**File:** `src/work_journal/cli/init.py:379-396` (and `_q` at line 73-75)
**Issue:** Validator checks `Path(v).expanduser().exists()` — so `~/.claude/projects` is accepted. The returned `answer.strip()` is the raw `~/.claude/projects`, written to TOML verbatim. `Config.load` must then expand `~` again at load time. Whether `Config` does this is not visible in this review, but if it doesn't, the on-disk path looks valid in the wizard and invalid at daily-run time. Worth confirming.

**Fix:** Either expand at wizard time before write (`str(Path(v).expanduser())`) or document that `Config` is responsible. A test asserting the raw `~/...` string round-trips through `Config.load` to a usable path would lock the contract.

### IN-04: `default.toml.template` uses `~/.claude/projects` which is platform-dependent at load time

**File:** `src/work_journal/resources/config/default.toml.template:22, 28`
**Issue:** Same `~` expansion question as IN-03 — does `Config.load` expand `~`? If not, `init --write-default` produces a config that fails validation on any user whose loader can't expand `~`. Worth a parity test that loads the template (with `${OneDriveCommercial}` mocked) and confirms `Config.load` accepts it.

**Fix:** Either expand at template-render time or add a regression test for `Config.load` on the verbatim template (with env vars mocked).

### IN-05: `INTERACTIVE_SUBCOMMANDS` includes `init` but `init --write-default` is non-interactive

**File:** `src/work_journal/cli/__init__.py:23, 188-191`
**Issue:** All `init` invocations get `interactive=True` logging setup. `init --write-default` is by design headless (no prompts), so it gets a noisier console-logging path than necessary. Cosmetic, but `--write-default` running in CI/automation will emit interactive-styled log records.

**Fix:** Compute `interactive = args.cmd in INTERACTIVE_SUBCOMMANDS and not (args.cmd == "init" and getattr(args, "write_default", False))`.

---

_Reviewed: 2026-05-19T00:00:00Z_
_Reviewer: Claude (gsd-code-reviewer)_
_Depth: standard_
