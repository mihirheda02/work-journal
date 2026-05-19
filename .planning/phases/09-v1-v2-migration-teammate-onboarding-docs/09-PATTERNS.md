# Phase 9: v1→v2 Migration + Teammate Onboarding Docs — Pattern Map

**Mapped:** 2026-05-19
**Files analyzed:** 12 new/modified
**Analogs found:** 11 / 12 (PowerShell orchestrator has no direct in-repo analog — closest is the deleted v1 `scripts/install.ps1` and the existing `scripts/run-daily.ps1` for header conventions)

---

## File Classification

| New/Modified File | Role | Data Flow | Closest Analog | Match Quality |
|-------------------|------|-----------|----------------|---------------|
| `src/work_journal/migrate/__init__.py` (NEW, package init) | package init | n/a | `src/work_journal/state/__init__.py` shape | role-match |
| `src/work_journal/migrate/detect.py` (NEW, probe v1 signals) | pure-logic helper | read env+fs+subprocess → return dataclass | `src/work_journal/auth/az_token.py` (subprocess+parse) + `src/work_journal/state/store.py` (filesystem probe) | role-match |
| `src/work_journal/migrate/emit.py` (NEW, render+write TOML) | I/O writer | dict → TOML string → atomic file write | `src/work_journal/cli/init.py` `_render_toml` + `_write_config_atomic` (lines 73-197) | **exact** |
| `src/work_journal/config.py` (MOD, wire `migrate_v1_if_needed` into `load()`) | loader (composition root) | pre-check before `ConfigMissing` raise | self (line 167-183 is the splice point) | exact (modify in place) |
| `src/work_journal/cli/__init__.py` (MOD, optional — only if migration hooks at composition root instead of inside `Config.load()`) | dispatcher | argparse → subcommand call | self (line 200-294) | exact |
| `scripts/onboard.ps1` (NEW) | orchestrator script | sequential 7-step bail-on-fail | `scripts/run-daily.ps1` (header conventions) + git history of v1 `scripts/install.ps1` (sequence shape) | partial — no current step-orchestrator `.ps1` in repo |
| `README.md` (MOD, full rewrite) | docs | n/a | current `README.md` (content source-of-truth) | exact for content; tone needs D-08 shift |
| `docs/REFERENCE.md` (NEW, deeper doc) | docs | n/a | current `README.md` lines 38-103 (manual commands, troubleshooting, inspecting state) | role-match (content lift + redistribute) |
| `tests/unit/migrate/conftest.py` (NEW) | test fixtures | n/a | `tests/conftest.py` (global fixtures, `tmp_state_dir`, `fake_onedrive`) | exact |
| `tests/unit/migrate/test_detect.py` (NEW) | unit test | probe outcomes → log/return assertions | `tests/cli/test_init_wizard.py` (FakeQuestionary monkeypatch pattern) | role-match |
| `tests/unit/migrate/test_write.py` (NEW) | unit test | render+write → round-trip Config.load | `tests/cli/test_init_wizard.py::test_wizard_happy_path_writes_expected_toml` (line 137+) | **exact** |
| `tests/unit/migrate/test_idempotent.py` + `test_log.py` (NEW) | unit test | call twice → assert one log line | `tests/cli/test_init_wizard.py` + `caplog` / `structlog.testing.capture_logs` | role-match |
| `tests/test_config.py` (MOD, add `test_load_invokes_migration_before_missing_raise`) | unit test | mock migration helper, assert call order | self (line 76-82 — existing `ConfigMissing` test) | exact |

---

## Pattern Assignments

### `src/work_journal/migrate/emit.py` (I/O writer, dict → TOML → atomic file write)

**Analog:** `src/work_journal/cli/init.py` lines 73-197

This is the **highest-fidelity reuse**: the research recommends extracting the same `_render_toml` / `_q` / `_b` / `_write_config_atomic` / `_cleanup_stale_tmps` helpers (or importing them) so init-emitted and migration-emitted TOML are byte-identical.

**Render helpers to copy verbatim** (`cli/init.py:73-80`):

```python
def _q(v: Any) -> str:
    """Quote a value for TOML output; forward-slash for Windows (Pitfall 8)."""
    return '"' + str(v).replace("\\", "/") + '"'


def _b(v: bool) -> str:
    return "true" if v else "false"
```

**`_render_toml` field-naming contract** (`cli/init.py:82-146`) — migration MUST populate the same `answers` dict shape:

```python
# Keys consumed from `answers`:
#   ado_org, ado_project, ado_user_email
#   claude_enabled, claude_sessions_path (only when enabled)
#   copilot_enabled, copilot_sessions_path (only when enabled)
#   journal_output_dir (literal template — Pitfall 4)
#   journal_timezone (non-empty IANA string)
#   schedule_daily_time
#   catchup_window_days (int)
```

**Atomic write pattern** (`cli/init.py:164-197`):

```python
def _write_config_atomic(rendered_toml: str, *, validate: bool = True) -> Path:
    target = default_config_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    _cleanup_stale_tmps(target)
    tmp = target.with_name(f"{target.name}.tmp.{os.getpid()}")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(rendered_toml)
        f.flush()
        os.fsync(f.fileno())
    if validate:
        try:
            Config.load(path=tmp)
        except Exception:
            try:
                tmp.unlink()
            except OSError:
                pass
            raise
    os.replace(str(tmp), str(target))
    return target
```

**Pitfall 4 reminder** (`cli/init.py:135-137`): write `journal.output_dir` as the LITERAL `${OneDriveCommercial}/work-journal` template string, never the env-resolved absolute path.

**Logging convention** (`cli/init.py:47`): `log = get_logger(__name__)` at module scope; migration uses `event="migrate.completed"` etc.

---

### `src/work_journal/migrate/detect.py` (pure-logic helper, probe env+fs+subprocess)

**Analog 1 — subprocess shell-out pattern:** `src/work_journal/auth/az_token.py` lines 75-106

```python
def _fetch_token(az_path: str, resource: str) -> _CachedToken:
    try:
        proc = subprocess.run(
            [az_path, "account", "get-access-token", "--resource", resource, "--output", "json"],
            capture_output=True,
            text=True,
            timeout=TOKEN_REQUEST_TIMEOUT_SEC,
            check=False,
            encoding="utf-8",
        )
    except subprocess.TimeoutExpired as e:
        raise AuthExpired(f"`az account get-access-token` timed out after {TOKEN_REQUEST_TIMEOUT_SEC}s") from e

    if proc.returncode != 0:
        stderr = (proc.stderr or "").strip()
        if "az login" in stderr.lower() or "AADSTS" in stderr:
            raise AuthExpired(f"az login required: {stderr}")
        raise AuthExpired(f"`az account get-access-token` exit={proc.returncode}: {stderr}")
```

Apply this shape to `az account show --query user.name -o tsv` for `ado.user_email` inference. Use `timeout=10` per research §Security `subprocess.run` mitigation. On `TimeoutExpired`/non-zero, add `"ado.user_email"` to `missing_fields` (do NOT raise — migration is best-effort).

**Analog 2 — PowerShell shell-out:** `src/work_journal/cli/install_schedule.py` lines 90-124

```python
def _ps_invoke(script_path: Path, args: list[str]) -> str:
    proc = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script_path),
            *args,
        ],
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
```

Adapt for `-Command "(Get-ScheduledTask -TaskPath '\WorkJournal\' -TaskName Daily -ErrorAction SilentlyContinue).Triggers[0].StartBoundary"` (use `-Command`, not `-File`). On non-zero or empty stdout, fall back to default `"17:30"` (never block — research §probe table row 5).

**Analog 3 — filesystem probe + platformdirs:** `src/work_journal/state/store.py` lines 16-26

```python
def default_state_path() -> Path:
    # NOTE: Resolve via the module attribute (not `from platformdirs import user_data_dir`)
    # so test fixtures that monkeypatch `platformdirs.user_data_dir` take effect.
    return Path(platformdirs.user_data_dir("work-journal", appauthor=False)) / STATE_FILENAME
```

**Critical convention:** access `platformdirs.user_data_dir` and `platformdirs.user_config_dir` via the module attribute so `tests/conftest.py:tmp_state_dir` monkeypatches take effect.

**Analog 4 — legacy doubled-path detection (no mutation):** `src/work_journal/state/store.py` lines 29-50 — model for detecting both `…/work-journal/state.json` AND `…/work-journal/work-journal/state.json`. **MIG-03: detect ONLY, never move/rewrite state.json.**

---

### `src/work_journal/config.py` (MOD — wire `migrate_v1_if_needed` into `load()`)

**Analog:** self, lines 167-183 (the `load()` function).

**Splice point** (insert between line 177 and line 178):

```python
def load(path: Path | None = None) -> Config:
    target = path if path is not None else default_config_path()
    # NEW: migration pre-check. Module-level _MIGRATION_ATTEMPTED guard
    # inside the helper guarantees exactly-once per process (research §risks).
    from work_journal.migrate import migrate_v1_if_needed
    migrate_v1_if_needed(target)
    if not target.exists():
        raise ConfigMissing(
            f"config.toml not found at {target}. "
            f"Run `work-journal init` to create one."
        )
    ...
```

**Why lazy import:** matches the pattern at `config.py:211` (`import tzlocal` lazy inside `load()`) so test monkeypatching at `work_journal.migrate.<name>` takes effect AND so a broken migration module doesn't break `Config` import for unrelated callers.

---

### `scripts/onboard.ps1` (NEW — 7-step orchestrator)

**Analog 1 — file header + ErrorActionPreference + invocation contract:** `scripts/run-daily.ps1` lines 1-14

```powershell
# scripts\run-daily.ps1 -- Daily-run Task Scheduler wrapper ...
#
# Invocation contract:
#   Task Scheduler -> powershell.exe -NoProfile -ExecutionPolicy Bypass -File <this>
#   This script    -> python.exe -m work_journal run  ...
#
# Exit code: passes through $LASTEXITCODE ...

$ErrorActionPreference = 'Stop'
```

Apply the same header style (script purpose, invocation contract, exit code semantics) to `onboard.ps1`. Set `$ErrorActionPreference = 'Stop'` at the top so non-terminating errors become terminating (caught by per-step `try/catch`).

**Analog 2 — exit-code propagation pattern:** `scripts/run-daily.ps1` lines 27-32

```powershell
& "$repoRoot\.venv\Scripts\python.exe" -m work_journal run
$rc = $LASTEXITCODE
...
exit $rc
```

Apply to each step that shells to a native binary (`pipx`, `az`, `work-journal`). Use `& <cmd>; if ($LASTEXITCODE -ne 0) { Write-StepFail N "..." }`.

**Analog 3 — full skeleton from research:** `.planning/phases/09-v1-v2-migration-teammate-onboarding-docs/09-RESEARCH.md` §"scripts/onboard.ps1 Shape" (lines 257-349). Treat the research skeleton as the authoritative starting shape; planner refines step messages.

**Analog 4 — D-04 same-directory wheel glob:**

```powershell
$wheels = @(Get-ChildItem -Path $PSScriptRoot -Filter 'work_journal-*.whl')
if ($wheels.Count -eq 0) {
    Write-StepFail 1 "No work_journal-*.whl found beside onboard.ps1. ..."
}
if ($wheels.Count -gt 1) {
    Write-StepFail 1 "Multiple wheels found in $PSScriptRoot. ..."
}
```

**No analog in repo for a step-orchestrator `.ps1`** — the deleted v1 `scripts/install.ps1` (per Phase 8 D-D4) was the closest. If reference helpful, consult `git show <pre-phase-8-commit>:scripts/install.ps1` for sequence-shape inspiration only — content semantics are fully redefined by Phase 8 D-D1 + Phase 9 D-05.

---

### `README.md` (MOD — full rewrite per D-06/D-07/D-08)

**Analog:** self, lines 1-104 — content source-of-truth for what existed; redistribute per the research §"Content redistribution map" table.

**Tone-shift checklist (D-08):**
- Drop every "Mihir" / "for me" / "single-user tool" / "future-Mihir" / "your repo" occurrence (lines 3, 7 of current README).
- Replace with "you" / "the operator" / "the teammate" / "the install dir".
- Keep verbatim: "Each daily entry must reflect real outcomes and substantive contributions — never activity-as-output theater. If a day was light, the entry is light (or empty); the journal's credibility depends on never inflating." (line 5 — PROJECT.md core-value language).

**Structure to write (from research §README outline lines 371-407):** project pitch → Prerequisites → Onboarding (Path A `gh` + Path B browser) → Daily use → Common errors (4 SC-named) → Uninstall → Deeper docs link.

---

### `docs/REFERENCE.md` (NEW — deeper doc)

**Analog:** current `README.md` lines 38-103 (Manual commands, Inspecting state, Optional ergonomics, Troubleshooting, Uninstall manual cleanup). Lift content largely as-is, with D-08 tone polish.

**Structure to write (from research §`docs/REFERENCE.md` outline lines 411-445):** Manual commands → Troubleshooting (extended) → Inspecting state and logs → Optional ergonomics → Cutting a release.

**"Cutting a release" block** — verbatim from CONTEXT.md `<specifics>`:

```powershell
python -m build
gh release create v2.0.0 dist\*.whl scripts\onboard.ps1 `
  --title "v2.0.0 — packaged + portable" `
  --notes "Install: see README §Onboarding"
```

---

### `tests/unit/migrate/conftest.py` (NEW — test fixtures)

**Analog:** `tests/conftest.py` lines 11-95

```python
@pytest.fixture
def tmp_state_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    data_dir = tmp_path / "appdata"
    log_dir = tmp_path / "logs"
    config_dir = tmp_path / "config"
    data_dir.mkdir(parents=True, exist_ok=True)
    log_dir.mkdir(parents=True, exist_ok=True)
    config_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("platformdirs.user_data_dir", lambda *a, **kw: str(data_dir))
    monkeypatch.setattr("platformdirs.user_log_dir", lambda *a, **kw: str(log_dir))
    monkeypatch.setattr("platformdirs.user_config_dir", lambda *a, **kw: str(config_dir))
    return tmp_path


@pytest.fixture
def fake_onedrive(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    od = tmp_path / "OneDrive_Commercial"
    od.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("OneDriveCommercial", str(od))
    return od
```

`tests/unit/migrate/conftest.py` should re-use these via `pytest_plugins = ["tests.conftest"]` OR rely on the auto-discovered root conftest. **Additional migrate-specific fixtures needed:**

- `fake_v1_state_json(tmp_state_dir)` — pre-create `<data_dir>/state.json` to trigger MIG-01 signal.
- `fake_home(tmp_path, monkeypatch)` — `monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)` for `~/.claude/projects` + `~/.copilot/session-state` filesystem probes.
- `fake_subprocess(monkeypatch)` — small dispatcher inspecting argv: routes `az ...` to canned `CompletedProcess(returncode=0, stdout="foo@microsoft.com\n")`, routes `powershell.exe ... Get-ScheduledTask` to canned `CompletedProcess(returncode=0, stdout="2026-05-19T17:30:00\n")`. Patch via `monkeypatch.setattr("work_journal.migrate.detect.subprocess.run", fake_run)` (module-attribute path per the `fake_pipx_paths` convention in root conftest lines 124-148).

---

### `tests/unit/migrate/test_write.py` (NEW — render+write round-trip)

**Analog:** `tests/cli/test_init_wizard.py` lines 137-160

```python
def test_wizard_happy_path_writes_expected_toml(
    tmp_state_dir: Path,
    fake_onedrive: Path,
    mock_ado_probe: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """INIT-01 + INIT-04: 9 prompts in order; written config round-trips."""
    (fake_onedrive / "work-journal").mkdir(parents=True, exist_ok=True)
    ...
    rc = cmd_init("run", write_default=False, reconfigure=False)
    assert rc == 0
    target = default_config_path()
    assert target.exists(), "config.toml should be written"
    raw = tomllib.loads(target.read_text(encoding="utf-8"))
    assert raw["schema_version"] == 1
```

Mirror for migration: after `migrate_v1_if_needed(target)` runs with all signals mocked, `target.exists() is True`, `Config.load(path=target)` returns a valid `Config` without raising. Use `_VALID_TOML_TEMPLATE`-style assertions on the parsed `raw` dict to verify Pitfall 4 (literal `${OneDriveCommercial}` template survives).

---

### `tests/unit/migrate/test_log.py` (NEW — MIG-05 log-line completeness)

**Analog log-capture pattern:** standard pytest `caplog` (already used in `tests/test_config.py` etc.) OR `structlog.testing.capture_logs` context manager.

```python
from structlog.testing import capture_logs

def test_migrate_log_line_field_completeness(tmp_state_dir, fake_onedrive, fake_v1_state_json, fake_subprocess):
    with capture_logs() as logs:
        migrate_v1_if_needed(default_config_path())
    completed = [r for r in logs if r["event"] == "migrate.completed"]
    assert len(completed) == 1, f"Expected exactly one migrate.completed; got {logs}"
    rec = completed[0]
    for field in ("config_path", "inferred_from", "ado_org", "ado_project",
                  "ado_user_email", "claude_enabled", "copilot_enabled",
                  "journal_output_dir", "schedule_time"):
        assert field in rec, f"missing field {field} in {rec}"
```

---

### `tests/unit/migrate/test_idempotent.py` (NEW)

**Pattern:** call `migrate_v1_if_needed(target)` twice in same process. Use `_MIGRATION_ATTEMPTED` module-level flag reset between tests via `monkeypatch.setattr("work_journal.migrate.detect._MIGRATION_ATTEMPTED", False)` in a fixture (research §Config.load() Integration).

**Assertions:** second call → no second `migrate.completed` log; second call → `_write_config_atomic` not invoked again (count via `monkeypatch` spy on the function attribute).

---

### `tests/test_config.py` (MOD — add 2 tests)

**Analog:** self, line 76-82.

```python
def test_load_raises_ConfigMissing_when_no_file(tmp_state_dir: Path):
    path = default_config_path()
    assert not path.exists()
    with pytest.raises(ConfigMissing):
        load(path=path)
```

**New tests to add** (per research §Test Strategy §Config.load() integration tests):

```python
def test_load_invokes_migration_before_missing_raise(tmp_state_dir, monkeypatch):
    """Migration helper is called once with target path before ConfigMissing fires."""
    calls: list[Path] = []
    def fake_migrate(p: Path) -> None:
        calls.append(p)
    monkeypatch.setattr("work_journal.migrate.migrate_v1_if_needed", fake_migrate)
    with pytest.raises(ConfigMissing):
        load(path=default_config_path())
    assert calls == [default_config_path()]


def test_load_skips_real_migration_when_config_exists(tmp_state_dir, seed_config):
    """When config exists, migration's target.exists() short-circuits to no-op."""
    cfg = load(path=seed_config)
    assert cfg.schema_version == 1
```

---

## Shared Patterns

### Structured logging — `event="..."` namespace
**Source:** `src/work_journal/obs/logging.py` (whole file) + `src/work_journal/cli/init.py:47` (`log = get_logger(__name__)`).
**Apply to:** `migrate/detect.py`, `migrate/emit.py`.

```python
from work_journal.obs import get_logger
log = get_logger(__name__)
log.info("migrate.completed", config_path=str(target), ado_org=..., inferred_from=[...])
```

**Convention:** namespace = `migrate.<verb>`. Verbs from research §event taxonomy: `invoked`, `already_v2`, `no_v1_signals`, `partial`, `completed`. Probe-internal steps use `log.debug(...)` so default INFO-level captures exactly one summary line per MIG-05.

### WorkJournalError hierarchy — failure routing
**Source:** `src/work_journal/exceptions.py` (whole file).
**Apply to:** any migration-path raise. Migration's required-field-missing case should raise nothing — it logs `migrate.partial` and lets `ConfigMissing` fire naturally from `Config.load()`. Migration's subprocess/IO crashes go through the central handler at `cli/__init__.py:279-287` automatically.

### Atomic temp+`os.replace()` write
**Source:** `src/work_journal/state/store.py:78-88` AND `src/work_journal/cli/init.py:164-197`.
**Apply to:** `migrate/emit.py` `_write_config_atomic`. Use the init.py version (it includes the `Config.load(path=tmp)` final-gate validator which is critical — migration must NEVER produce a config that fails its own schema).

### `platformdirs` module-attribute access (test seam)
**Source:** `src/work_journal/state/store.py:24-26` + `src/work_journal/config.py:44-46` + `src/work_journal/cli/install_schedule.py:64`.
**Apply to:** `migrate/detect.py` filesystem probes.

```python
# CORRECT — survives test monkeypatch
return Path(platformdirs.user_data_dir("work-journal", appauthor=False)) / "state.json"

# WRONG — breaks test fixtures
from platformdirs import user_data_dir
return Path(user_data_dir("work-journal", appauthor=False)) / "state.json"
```

### `subprocess.run` conventions
**Source:** `src/work_journal/auth/az_token.py:75-94` (Python binary) AND `src/work_journal/cli/install_schedule.py:103-116` (PowerShell).
**Apply to:** `migrate/detect.py` for `az account show` and `powershell.exe Get-ScheduledTask`.

Required flags: `capture_output=True`, `encoding="utf-8"`, `check=False`, explicit `timeout=10`, list-form argv (NEVER `shell=True`).

### Lazy imports for monkeypatchability
**Source:** `src/work_journal/config.py:211` (`import tzlocal` inside `load()`) and `src/work_journal/cli/init.py:513` (`import tzlocal` inside `_prompt_timezone`).
**Apply to:** `config.py`'s `load()` should `from work_journal.migrate import migrate_v1_if_needed` lazily inside the function body, NOT at module top.

### `.env` parser — security envelope
**Source:** v1 parser at `git show ee737c1:src/work_journal/config.py` (historical — not in current tree).
**Apply to:** `migrate/detect.py`'s `.env` probe. **Mitigation per research §Risks:** only extract `WORK_JOURNAL_ADO_ORG` / `WORK_JOURNAL_ADO_PROJECT` / `WORK_JOURNAL_ADO_USER_EMAIL`; ignore all other keys; read into local dict (never `os.environ.update`); skip lines not matching `^[A-Z_][A-Z0-9_]*=.*$`.

---

## No Analog Found

| File | Role | Data Flow | Reason |
|------|------|-----------|--------|
| `scripts/onboard.ps1` | step orchestrator | sequential bail-on-fail | No step-orchestrator `.ps1` currently in repo (`scripts/run-daily.ps1` / `run-heartbeat.ps1` are single-action wrappers; v1 `scripts/install.ps1` was deleted in Phase 8 D-D4). Use the research §"scripts/onboard.ps1 Shape" skeleton (lines 257-349) as authoritative. Header conventions copy from `scripts/run-daily.ps1`. |

---

## Metadata

**Analog search scope:** `src/work_journal/`, `scripts/`, `tests/`, `README.md`
**Files scanned:** 9 source files read; ~6 globs run
**Pattern extraction date:** 2026-05-19
