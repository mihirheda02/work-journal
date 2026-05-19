# Phase 9: v1→v2 Migration + Teammate Onboarding Docs - Research

**Researched:** 2026-05-19
**Domain:** Implicit in-process config migration + teammate-facing PowerShell orchestrator + doc redistribution
**Confidence:** HIGH (every claim grounded in already-read repo source; no external library research needed — `## Project Constraints` rules out new deps)

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions
- **D-01:** Distribution via GitHub Release (`mihirheda/work-journal`). Each release attaches `work_journal-<version>-py3-none-any.whl` + `onboard.ps1`.
- **D-02:** Manual release flow — `python -m build` + `gh release create vX.Y.Z dist/*.whl scripts/onboard.ps1`. Document the exact command in `docs/REFERENCE.md` "Cutting a release." No CI.
- **D-03:** Teammate acquires assets via (Path A) `gh release download --repo mihirheda/work-journal --pattern '*.whl' --pattern 'onboard.ps1'` or (Path B) browser to `https://github.com/mihirheda/work-journal/releases/latest`. Both paths documented in README.
- **D-04:** `onboard.ps1` is dead-simple — same-directory glob via `Get-ChildItem -Path $PSScriptRoot -Filter 'work_journal-*.whl'`. Fail fast on zero/multiple wheels. No GitHub API calls.
- **D-05:** Step order is locked (7 steps): `pipx install` → `az login` (verify `az account show`) → `Get-Command copilot` → `work-journal init` → `work-journal doctor` → `Install-Module BurntToast -Scope CurrentUser -Force -AcceptLicense` → `work-journal install-schedule`. Each step prints `==> Step N/7: <name>` on entry, `✓ Step N done` on success. Bail-on-first-failure with named remediation. Final `==> Onboarding complete` summary line preferred.
- **D-06:** Teammate-only README. NO "Migrating from v1" section, NO single-user disclaimers, NO Mihir framing. Full rewrite from scratch.
- **D-07:** Minimum-viable README (project pitch, prerequisites, onboarding, daily-use, 4 SC-named common errors, uninstall) + linked deeper doc at `docs/REFERENCE.md` (manual commands, broader troubleshooting, state/logs inspection, optional ergonomics, "Cutting a release").
- **D-08:** Tone — neutral, second-person ("you" / "the operator" / "the teammate"). No first-person. Journal-credibility-via-non-inflation message stays.

### Claude's Discretion
- **Migration trigger surface:** Recommendation = run inside `Config.load()` (or thin wrapper at every CLI composition root). Implicit pre-check; no new top-level subcommand.
- **Inference & missing-field fallback:** Best-effort fill, then route-to-init for gaps. `ado.org` ← `WORK_JOURNAL_ADO_ORG`; `ado.user_email` ← `az account show --query user.name -o tsv`; `ado.project` ← `.env` parse (raise `ConfigMissing` if absent — remediate to `work-journal init`); `claude/copilot.enabled+sessions_path` ← presence of `~/.claude/projects/` and `~/.copilot/session-state/`; `journal.output_dir` ← `${OneDriveCommercial}/work-journal` if env present; `journal.timezone` ← default (tzlocal); `schedule.daily_time` ← `(Get-ScheduledTask -TaskPath '\WorkJournal\' -TaskName Daily).Triggers.StartBoundary` parsed, else `17:30`; `catchup.window_days` ← schema default 7.
- **Log-line format for MIG-05:** Single `event="migrate.completed"` with all fields named + `inferred_from=[...]` source list. Also `migrate.no_v1_signals`, `migrate.already_v2`, `migrate.partial`.
- **`onboard.ps1` location:** `scripts/onboard.ps1` (top-level).
- **Deeper doc filename:** `docs/REFERENCE.md`.
- **Pre-release smoke:** Not blocking for v2.0.0; Mihir's own cutover IS the first smoke.

### Deferred Ideas (OUT OF SCOPE)
- Release-build GitHub Action on tag push.
- `work-journal migrate` standalone subcommand.
- `--dry-run` flag on migration.
- Migration that writes to `%APPDATA%` (Roaming) — revised D-03 says Local.
- `migrate-from-v1` cheat-sheet doc for Mihir specifically.
- Cross-tenant teammate onboarding.
- README localization / i18n.
- CHANGELOG.md.
- Pinning the release wheel SHA in `onboard.ps1`.
- `onboard.ps1 --check`.
</user_constraints>

<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| PKG-06 | README documents teammate onboarding flow (download → `pipx install` → `init` → `install-schedule`) + common-errors troubleshooting | §README + docs/REFERENCE.md Outline; §scripts/onboard.ps1 Shape (the orchestrator IS the onboarding flow) |
| MIG-01 | On first v2 run with no `config.toml`, CLI detects v1 install (state file in `%LOCALAPPDATA%/work-journal/state.json` or `.env` in known v1 location) and offers in-place migration | §Migration Detection Algorithm; §Config.load() Integration |
| MIG-02 | Migration reads env vars + `.env` + v1 state, writes populated `config.toml` to `%APPDATA%/work-journal/` without re-asking | §Migration Detection Algorithm (inference table); §Pydantic Schema Constraints (TOML emission) |
| MIG-03 | Migration preserves existing `state.json` (watermarks, last_successful_run, processed_session_ids) | §Migration Detection Algorithm (read-only on state.json; only `state/store.py` writes it) |
| MIG-04 | Migration is a no-op when no v1 install is detected — clean teammate install proceeds directly to `init` wizard | §Migration Detection Algorithm (decision tree top); §Test Strategy (no-v1-signals test) |
| MIG-05 | Migration emits an explicit log line summarizing what it migrated | §Migration Detection Algorithm (event taxonomy); §Risks (cardinality) |
</phase_requirements>

## Project Constraints (from CLAUDE.md)

- No new Python deps. Stack is locked at `msal`, `msal-extensions`, `httpx`, `tenacity`, `structlog`, `platformdirs`, `tzlocal`, `pydantic`, `hatchling`. `tomllib` (stdlib, 3.12+) is the only TOML reader. **There is no TOML *writer* in stdlib** — emission strategy below works around this.
- Windows-only.
- Manual release (no CI).
- Sync everywhere; no asyncio.
- `subprocess.run` with `shell=False` for `az` / `powershell.exe`.
- `WorkJournalError` hierarchy is the only failure surface; raw stack traces are forbidden in user-facing output.
- One log line per migration run (MIG-05).

## Summary

Phase 9 has two distinct workstreams that share zero implementation surface:

1. **Migration (Python).** A small helper module (recommend `migrate/detect.py` + `migrate/emit.py` — two files, ~250 LOC total) called from inside `config.load()` BEFORE its `ConfigMissing` raise. The helper (a) checks the target config path; if present, log `migrate.already_v2` and return; (b) probes the 7 v1 signals listed in CONTEXT `<canonical_refs>`; (c) if zero signals → log `migrate.no_v1_signals`, return (the original `ConfigMissing` then fires, routing teammate to `init`); (d) if any signals → infer fields, hand-render `config.toml` via the same string-template approach `cli/init.py:_render_toml` already uses (do NOT add `tomli_w`), write atomically via the established temp+replace pattern, log `migrate.completed` or `migrate.partial`. State.json is never touched. Idempotency comes for free — second invocation hits the `already_v2` branch.

2. **Onboarding docs + orchestrator.** Three new files (`scripts/onboard.ps1`, rewritten `README.md`, new `docs/REFERENCE.md`) plus a delete-and-rewrite pass on the existing README. The orchestrator is ~80 lines of PowerShell that wraps the 7 Phase-8/9-locked steps in `try/catch` blocks; lint-only validation (PSScriptAnalyzer), no execution test pre-ship.

**Primary recommendation:** Implement migration as `Config.load()` pre-check (not standalone subcommand). Implement onboarding via three artifacts: rewritten `README.md`, new `docs/REFERENCE.md`, new `scripts/onboard.ps1`. Use a shared in-package render function (`migrate/emit.py` calls into the same template logic as `cli/init.py`) to eliminate schema drift between init-emitted and migration-emitted TOML.

## Migration Detection Algorithm

```python
# Called from Config.load() BEFORE the `if not target.exists(): raise ConfigMissing(...)` check.
# Returns None; side-effects only: writes config.toml when applicable + emits one log line.

def migrate_v1_if_needed(target: Path) -> None:
    log = get_logger("migrate")

    # Idempotency gate 1: process-local. Avoid re-running inside the same CLI invocation
    # if Config.load() is called twice (e.g., init wizard's _write_config_atomic final-gate
    # re-loads). See §Config.load() Integration / Risks.
    if _MIGRATION_ATTEMPTED:  # module-level bool
        return
    _MIGRATION_ATTEMPTED = True

    # Idempotency gate 2: on-disk. If v2 config already exists, no-op.
    if target.exists():
        log.info("migrate.already_v2", config_path=str(target))
        return

    signals = _probe_v1_signals()
    if not signals.any():
        log.info("migrate.no_v1_signals")
        return  # caller (Config.load) raises ConfigMissing → routes to `init`

    inferred, missing = _infer_fields(signals)

    if missing:
        # Best-effort partial: write what we have only if the schema's required fields
        # are all filled; otherwise skip the write and route to init with named remediation.
        if _schema_required_fields_satisfied(inferred):
            _write_config_atomic(_render_toml(inferred), target)
            log.info(
                "migrate.partial",
                config_path=str(target),
                missing_fields=missing,
                remediation="work-journal init --reconfigure",
                **_flatten_for_log(inferred),
            )
        else:
            log.info(
                "migrate.partial",
                missing_fields=missing,
                remediation="work-journal init",
            )
        return

    _write_config_atomic(_render_toml(inferred), target)
    log.info(
        "migrate.completed",
        config_path=str(target),
        inferred_from=sorted(signals.sources),
        **_flatten_for_log(inferred),
    )
```

### Probe order (v1 signals)

| # | Signal | Probe | Inference target | If missing → `missing_fields` entry |
|---|--------|-------|------------------|--------------------------------------|
| 1 | `%LOCALAPPDATA%/work-journal/state.json` (or doubled `…/work-journal/work-journal/state.json`) | `Path(platformdirs.user_data_dir("work-journal", appauthor=False)) / "state.json"`; also check `…/work-journal/state.json` sibling | Presence-only flag: "any signals at all" — gates `migrate.no_v1_signals` short-circuit | (presence-only, never reported missing — its absence is what triggers no-op) |
| 2 | `WORK_JOURNAL_ADO_ORG` env var | `os.environ.get("WORK_JOURNAL_ADO_ORG")` | `[ado].org` | `"ado.org"` |
| 3 | `OneDriveCommercial` env var | `os.environ.get("OneDriveCommercial")` (case-insensitive on Windows — see `config.py:154` note) | `[journal].output_dir = "${OneDriveCommercial}/work-journal"` (write the literal template, NOT the resolved path; Pitfall 4 from `cli/init.py`) | `"journal.output_dir"` (fall back to default if absent — never blocks; just routes through tzlocal-defaulted timezone instead) |
| 4 | `.env` in `Path.cwd()`, `%LOCALAPPDATA%/work-journal/`, OR (Mihir's case) the dev-install repo root | Lift v1 parser pattern from `git show ee737c1:src/work_journal/config.py` — stdlib line-by-line `KEY=VALUE` reader. Walk the 3 candidate paths in order; first hit wins. | `[ado].project` (from `WORK_JOURNAL_ADO_PROJECT` if present), `[ado].user_email` (from `WORK_JOURNAL_ADO_USER_EMAIL` if present) — but neither was ever a v1 env var, so realistically `.env` only contributes `WORK_JOURNAL_ADO_ORG` as a fallback to signal #2 | `"ado.project"`, `"ado.user_email"` |
| 5 | `\WorkJournal\Daily` registered Scheduled Task | `subprocess.run(["powershell.exe", "-NoProfile", "-Command", "(Get-ScheduledTask -TaskPath '\\WorkJournal\\' -TaskName Daily -ErrorAction SilentlyContinue).Triggers[0].StartBoundary"])`. Parse the returned ISO 8601 string (`2026-05-19T17:30:00`) — extract `HH:MM`. | `[schedule].daily_time` | `"schedule.daily_time"` (falls back to `"17:30"` — never blocks) |
| 6 | `~/.claude/projects/` directory | `(Path.home() / ".claude" / "projects").is_dir()` | `[claude].enabled = true` + `sessions_path = "~/.claude/projects"` (POSIX-style; pydantic accepts via Path coercion); if missing, `[claude].enabled = false` and omit `sessions_path` (per `ConfigClaude` validator at `config.py:61-69`) | (never missing — sets `enabled=false` instead) |
| 7 | `~/.copilot/session-state/` directory | `(Path.home() / ".copilot" / "session-state").is_dir()` | Same shape as Claude for `[copilot]` section | (never missing — sets `enabled=false` instead) |
| 8 | `az account show --query user.name -o tsv` | `subprocess.run(["az", "account", "show", "--query", "user.name", "-o", "tsv"], capture_output=True, text=True, timeout=10)` — mirror the pattern at `cli/bootstrap.py` (see §canonical_refs in CONTEXT.md) | `[ado].user_email` | `"ado.user_email"` (this is the most likely partial — corp `az` may be expired) |

### Required-fields-satisfied check (`_schema_required_fields_satisfied`)

Reading `config.py:49-89`, the schema's strictly-required, no-default fields are:
- `schema_version` (always set to `1` by emitter)
- `ado.org`, `ado.project`, `ado.user_email` (all `Field(min_length=1)`)
- `claude.enabled`, `copilot.enabled` (bool, no default → must be explicitly written)
- `journal.output_dir` (`Field(min_length=1)`)

Everything else has a schema default. So partial-write is viable iff all three `ado.*` fields are inferable AND `journal.output_dir` is inferable. If `ado.project` cannot be inferred from any `.env`, the write is skipped and the user is routed to `init`.

### Event taxonomy (MIG-05)

| Event | When | Required fields |
|-------|------|-----------------|
| `migrate.already_v2` | Target config exists | `config_path` |
| `migrate.no_v1_signals` | Target absent, zero signals found | (none) |
| `migrate.completed` | Wrote config.toml with all required fields | `config_path`, `inferred_from` (list of source tags), `ado_org`, `ado_project`, `ado_user_email`, `claude_enabled`, `copilot_enabled`, `journal_output_dir`, `schedule_time` |
| `migrate.partial` | Wrote config.toml minus optional fields, OR could not write because required fields missing | `missing_fields` (list), `remediation` (string), optionally `config_path` |

## Config.load() Integration

The migration helper hooks into `config.py:167-183` (the `load()` function), specifically between line 177 and 178:

```python
def load(path: Path | None = None) -> Config:
    target = path if path is not None else default_config_path()
    # NEW: migration pre-check. No-op when target.exists() — Config.load(path=tmp) calls
    # from cli/init.py:186 hit the no-op branch immediately.
    migrate_v1_if_needed(target)
    if not target.exists():
        raise ConfigMissing(...)
    ...
```

**Why inside `Config.load()` (not at the CLI composition root):**

- Reading `cli/__init__.py:204-266`, every subcommand dispatch is `from work_journal.cli.<cmd> import cmd_<cmd>` followed by a call that eventually loads config (subcommands that need config call `Config.load()` themselves, e.g., `cli/init.py:615` for reconfigure, `cli/install_schedule.py` per Phase 8 D-D2). Hooking at the loader covers all of them with one site.
- Single attachment point matches the Phase 6 D-12 principle ("OneDriveCommercial env var resolution happens inside config loader, not at random call sites").

**Idempotency within a single process — critical interaction with `cli/init.py:186`:**

`cli/init.py:_write_config_atomic` writes the wizard output to `<target>.tmp.<pid>`, then calls `Config.load(path=tmp)` as a final-gate validator. With the migration hook inside `load()`, that call would attempt migration against `tmp` — but the `target.exists()` guard at the top of `migrate_v1_if_needed` short-circuits because the tmp file IS already written before the validation call. Confirmed safe.

The bigger risk: `cli/__init__.py:_safe_notify` (line 297-310) calls `state.load()` on the failure path, which doesn't touch config — also safe. But if any code path called `Config.load()` twice in one process (e.g., doctor loads config to print effective config, then run does too), without an in-process guard the second call would `os.environ`-probe again, no-op via `target.exists()`, and emit a duplicate `migrate.already_v2` log line. The recommended mitigation: a module-level `_MIGRATION_ATTEMPTED: bool = False` flag flipped on first invocation (shown in the pseudocode above). This produces exactly one log line per CLI process, satisfying MIG-05's "one line per run."

**File-existence check vs. write-then-re-read race:**

The write uses the same atomic pattern as `state/store.py:78-88`:

1. `target.parent.mkdir(parents=True, exist_ok=True)`
2. Write to `target.with_name(f"{target.name}.tmp.{os.getpid()}")`, `f.flush()`, `os.fsync(f.fileno())`
3. `os.replace(tmp, target)` — atomic on Windows since 3.3.

After `migrate_v1_if_needed` returns, `Config.load()` continues to the `target.exists()` check — now `True` — proceeds to `tomllib.loads(target.read_text(...))`. The fsync + atomic rename guarantee the read sees the full file. No race.

**Ordering vs. `ConfigMissing` raise:** Migration runs FIRST. If migration writes the file, `ConfigMissing` doesn't fire. If migration doesn't write (no v1 signals, or partial-with-required-missing), `ConfigMissing` fires as before — routing to `init`.

## Pydantic Schema Constraints on Written config.toml

### Required fields (will fail validation if absent from the rendered TOML)

From `config.py:49-141`:

| Section.field | Type | Constraint | Migration inference |
|---------------|------|------------|---------------------|
| `schema_version` | int | must equal `1` (`_known_version` validator) | Hardcode `1` |
| `ado.org` | str | `min_length=1` | env var #2 |
| `ado.project` | str | `min_length=1` | `.env` parse — required, no fallback |
| `ado.user_email` | str | `min_length=1` | `az account show` |
| `claude.enabled` | bool | no default | inferred from `~/.claude/projects/` |
| `claude.sessions_path` | Path or None | required iff `enabled=true` (model_validator at config.py:61) | `~/.claude/projects` when enabled |
| `copilot.enabled` | bool | no default | inferred from `~/.copilot/session-state/` |
| `copilot.sessions_path` | Path or None | required iff `enabled=true` | `~/.copilot/session-state` when enabled |
| `journal.output_dir` | str | `min_length=1` | `${OneDriveCommercial}/work-journal` literal template |
| `journal.timezone` | str or None | optional; loader defaults via tzlocal | omit; let loader default |
| `schedule.daily_time` | str | default `"17:30"` | infer from task; else omit |
| `catchup.window_days` | int | default `7` | omit |

### Emission strategy: hand-rendered string template (mirror `cli/init.py:_render_toml`)

**TOML *writing* is not in Python 3.12 stdlib.** `tomllib` is read-only. Options:

| Option | Verdict |
|--------|---------|
| Add `tomli_w` dependency | ❌ Violates "no new Python deps" constraint |
| Use `repr()`-based emission | ❌ Python repr is not TOML-compatible (quote styles, escapes differ) |
| Hand-render via string template, mirroring `cli/init.py:_render_toml` (lines 82-146) | ✅ Dep-free, identical output shape to init's emissions, validated by re-loading via `Config.load(path=tmp)` per the existing `_write_config_atomic` pattern (`cli/init.py:184-195`) |

**Pick:** Hand-render. **Justification:** `cli/init.py` already does exactly this (`_q()`, `_b()`, `_render_toml()` at lines 73-146 produce TOML with forward-slash path normalization per Pitfall 8 + per-source enabled-bool ordering per D-07). Re-using that exact function — or extracting it to a shared module both `cli/init.py` and the new `migrate/emit.py` import from — eliminates the risk of schema drift between init-emitted and migration-emitted TOML.

**Concrete recommendation:** Extract `_render_toml`, `_q`, `_b`, `_write_config_atomic`, `_cleanup_stale_tmps` from `cli/init.py` into a new `config_io.py` module (or `migrate/emit.py` if planner prefers to keep the package shape minimal — but a single shared module is the simpler refactor). Both `cli/init.py:cmd_init` and `migrate/emit.py:write_migrated_config` import from it. The function signature is already designed for this — `_render_toml(answers: dict[str, Any], *, inert_paths=None)` takes a plain dict of normalized values, which the migration helper builds directly from inferred fields.

**Field-naming contract for the shared `_render_toml(answers)` dict:**
```python
answers = {
    "ado_org": str,
    "ado_project": str,
    "ado_user_email": str,
    "claude_enabled": bool,
    "claude_sessions_path": str,     # only if claude_enabled
    "copilot_enabled": bool,
    "copilot_sessions_path": str,    # only if copilot_enabled
    "journal_output_dir": str,       # literal template — Pitfall 4
    "journal_timezone": str,         # IANA; migration sets to tzlocal.get_localzone_name() result
    "schedule_daily_time": str,      # HH:MM
    "catchup_window_days": int,
}
```

The migration helper populates this dict from inferred values, then calls the shared renderer. Note: `journal_timezone` must be a non-empty string (the existing `_render_toml` writes `timezone = {_q(answers['journal_timezone'])}` unconditionally — passing `None` would render `timezone = "None"`). Migration must resolve it via lazy `import tzlocal; tzlocal.get_localzone_name() or "UTC"` (mirroring `cli/init.py:_prompt_timezone` at lines 510-517).

## scripts/onboard.ps1 Shape

```powershell
# scripts/onboard.ps1 — teammate onboarding orchestrator
# Run from a directory containing this script + the work_journal-*.whl release asset.
# Bails on first step failure with a named remediation. Exit code = step number that failed.

$ErrorActionPreference = 'Stop'
$script:TotalSteps = 7

function Write-Step([int]$n, [string]$name) {
    Write-Host ""
    Write-Host "==> Step $n/$($script:TotalSteps): $name" -ForegroundColor Cyan
}
function Write-StepOk([int]$n) {
    Write-Host "✓ Step $n done" -ForegroundColor Green
}
function Write-StepFail([int]$n, [string]$msg) {
    Write-Host "✗ Step $n failed: $msg" -ForegroundColor Red
    exit $n
}

# Step 1: pipx install (D-04 same-directory glob)
Write-Step 1 "pipx install"
try {
    if (-not (Get-Command pipx -ErrorAction SilentlyContinue)) {
        Write-StepFail 1 "pipx not on PATH. Install: python -m pip install --user pipx; then python -m pipx ensurepath"
    }
    $wheels = @(Get-ChildItem -Path $PSScriptRoot -Filter 'work_journal-*.whl')
    if ($wheels.Count -eq 0) {
        Write-StepFail 1 "No work_journal-*.whl found beside onboard.ps1. Download with: gh release download --repo mihirheda/work-journal --pattern '*.whl' --pattern 'onboard.ps1'"
    }
    if ($wheels.Count -gt 1) {
        Write-StepFail 1 "Multiple wheels found in $PSScriptRoot. Keep only one and retry."
    }
    & pipx install --force $wheels[0].FullName
    if ($LASTEXITCODE -ne 0) { Write-StepFail 1 "pipx install exited $LASTEXITCODE" }
} catch { Write-StepFail 1 $_.Exception.Message }
Write-StepOk 1

# Step 2: az login (verify with az account show)
Write-Step 2 "Azure CLI sign-in"
try {
    if (-not (Get-Command az -ErrorAction SilentlyContinue)) {
        Write-StepFail 2 "Azure CLI not installed. winget install Microsoft.AzureCLI"
    }
    & az account show *> $null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "  az not signed in — launching az login..." -ForegroundColor Yellow
        & az login
        if ($LASTEXITCODE -ne 0) { Write-StepFail 2 "az login failed. Run manually: az login" }
    }
} catch { Write-StepFail 2 $_.Exception.Message }
Write-StepOk 2

# Step 3: Copilot CLI presence
Write-Step 3 "GitHub Copilot CLI presence check"
if (-not (Get-Command copilot -ErrorAction SilentlyContinue)) {
    Write-StepFail 3 "copilot.exe not on PATH. Install: winget install GitHub.cli; then gh extension install github/gh-copilot"
}
Write-StepOk 3

# Step 4: work-journal init (interactive)
Write-Step 4 "work-journal init"
& work-journal init
if ($LASTEXITCODE -ne 0) { Write-StepFail 4 "init wizard reported failure (see output above)" }
Write-StepOk 4

# Step 5: work-journal doctor
Write-Step 5 "work-journal doctor"
& work-journal doctor
if ($LASTEXITCODE -ne 0) { Write-StepFail 5 "doctor found issues (per-check remediation already printed above)" }
Write-StepOk 5

# Step 6: BurntToast (PSGallery — corp-blocked named remediation per D-05)
Write-Step 6 "Install-Module BurntToast"
try {
    Install-Module BurntToast -Scope CurrentUser -Force -AcceptLicense -ErrorAction Stop
} catch {
    Write-StepFail 6 "PSGallery blocked by corp policy. Install BurntToast manually from a personal machine and copy %USERPROFILE%\Documents\PowerShell\Modules\BurntToast\ to this machine, or skip — toast is optional, the rest of the notify ladder still works."
}
Write-StepOk 6

# Step 7: work-journal install-schedule (Phase 8 subcommand)
Write-Step 7 "work-journal install-schedule"
& work-journal install-schedule
if ($LASTEXITCODE -ne 0) { Write-StepFail 7 "install-schedule failed (see output above; doctor + reconfigure may help)" }
Write-StepOk 7

# Final summary
Write-Host ""
Write-Host "==> Onboarding complete." -ForegroundColor Green
Write-Host "    Tasks registered under \WorkJournal\ in Task Scheduler."
Write-Host "    Verify with: Get-ScheduledTask -TaskPath '\WorkJournal\'"
```

**Key shape decisions baked into the skeleton:**

- `$ErrorActionPreference = 'Stop'` at top — non-terminating errors become terminating, caught by the per-step `try/catch`.
- `Get-Command <bin> -ErrorAction SilentlyContinue` for presence checks (idempotent re-run; no error if missing — we check `$null`).
- `& <cmd>; if ($LASTEXITCODE -ne 0) { ... }` — covers exit codes from native binaries that don't throw PowerShell exceptions.
- Re-run idempotency: every step is safe to re-run. `pipx install --force` overwrites; `az login` skipped if `az account show` succeeds; `init` itself is no-clobber default per Phase 7 D-10/INIT-06; `doctor` is read-only; `Install-Module -Force` overwrites; `install-schedule` does `Register-ScheduledTask -Force` per Phase 8 D-A3.
- Exit code = step number that failed (1-7). Step success = exit 0. This gives the human + future toolings a clean signal.
- Single wheel glob validation per D-04 — zero-or-multiple both fail clearly.
- BurntToast PSGallery-blocked remediation is THE corp-environment landmine — explicit message per D-05.

**What the skeleton intentionally doesn't do:**
- No `--check` / dry-run mode (deferred).
- No network retry / backoff (each step is single-attempt).
- No telemetry / heartbeat back to Mihir.
- No automatic `gh release download` self-update (D-04 explicitly forbids).

## README + docs/REFERENCE.md Outline

### `README.md` (rewritten — replaces current 104-line file)

```
# Work Journal

[1-2 line pitch — neutral tone per D-08]
[1-2 line core-value statement: outcomes-only, never inflate]

## Prerequisites
- Python 3.12+
- Azure CLI (signed in)
- GitHub Copilot CLI
- OneDrive for Business (signed in, %OneDriveCommercial% populated)
- PowerShell 5.1+
- pipx (optional — onboard.ps1 will name remediation if missing)

## Onboarding
### Path A — gh CLI (preferred)
[gh release download command + .\onboard.ps1]

### Path B — browser
[link to /releases/latest, save both to same folder, .\onboard.ps1]

## Daily use
[~5 lines: task fires automatically, where entries land, catch-up cap]

## Common errors
### `az login` required
### OneDrive not signed in (`$env:OneDriveCommercial` empty)
### Copilot CLI not on PATH
### Config validation failures (`ConfigInvalid` / `ConfigMissing` / `MissingEnvVar`)

## Uninstall
[work-journal uninstall-schedule + pipx uninstall work-journal]

## Deeper docs
For manual commands, deeper troubleshooting, and inspecting state and logs,
see [docs/REFERENCE.md](docs/REFERENCE.md).
```

### `docs/REFERENCE.md` (new — absorbs deeper v1 content)

```
# Work Journal Reference

## Manual commands
### work-journal show [YYYY-MM]
### work-journal doctor
### work-journal dry-run --date YYYY-MM-DD
### work-journal heartbeat
### work-journal run
### work-journal init --reconfigure
### work-journal init --write-default
### work-journal uninstall-schedule

## Troubleshooting (extended)
### BurntToast install failed
### Scheduled task didn't fire at the configured time
### Toast didn't show on stale heartbeat
### Pre-install bootstrap fails (pipx / venv issues)
### Scheduled task fires but no entry appears

## Inspecting state and logs
### State: %LOCALAPPDATA%\work-journal\state.json
### Logs: %LOCALAPPDATA%\work-journal\logs\
### Token cache: %USERPROFILE%\.azure\
### Journal: <OneDrive>\work-journal\YYYY\MM.md

## Optional ergonomics
### glow / bat for `work-journal show`

## Cutting a release (for the maintainer)
[D-02 verbatim command sequence:
  python -m build
  gh release create vX.Y.Z dist\*.whl scripts\onboard.ps1 --title "..." --notes "..."
]
```

### Content redistribution map (from current README.md)

| Current README section | New home | Notes |
|------------------------|----------|-------|
| Project pitch (lines 1-7) | README §header | Rewrite for D-08 tone — drop "Mihir", "for me", "Single-user tool" |
| Prerequisites (lines 9-15) | README §Prerequisites | Drop `git clone` mention; replace install.ps1 mention with onboard.ps1 |
| First-time setup (lines 17-28) | README §Onboarding | Full rewrite — D-03 gh + browser paths, NOT `pip install -e .` |
| Daily use (lines 30-36) | README §Daily use | Keep largely as-is; D-08 tone polish |
| Manual commands (lines 38-46) | REFERENCE §Manual commands | Promote to dedicated section |
| Inspecting state and logs (lines 47-52) | REFERENCE §Inspecting state and logs | As-is |
| Optional ergonomics (lines 54-64) | REFERENCE §Optional ergonomics | As-is |
| Troubleshooting (lines 66-73) | Split: 4 items → README §Common errors; rest → REFERENCE §Troubleshooting (extended) | The 4 SC-mandated items live in README per D-07 |
| Uninstall (lines 75-103) | README §Uninstall (top-line) + REFERENCE §Uninstall (manual cleanup details) | Top-line in README; destructive options in REFERENCE |

**D-08 tone-shift checklist for the rewrite:** drop every occurrence of "Mihir", "for me", "single-user tool", "future-Mihir", "your repo" (it's a wheel install — there is no repo for teammates). Replace with "you" / "the operator" / "the teammate" / "the install dir". Keep "the journal's credibility depends on never inflating" verbatim — that's PROJECT.md core-value language and universal.

## Test Strategy

### Migration tests (pytest, all unit — no real `az`, no real Task Scheduler, no real filesystem outside `tmp_path`)

| Test name | Setup | Assertion |
|-----------|-------|-----------|
| `test_migrate_no_v1_signals_is_noop` | `tmp_path` empty; `monkeypatch.delenv("WORK_JOURNAL_ADO_ORG")`; `monkeypatch.delenv("OneDriveCommercial")`; mock `Path.home()` to empty `tmp_path`; mock subprocess `powershell.exe Get-ScheduledTask` to return empty | `migrate_v1_if_needed()` returns; no file written at target; log captures one `migrate.no_v1_signals` record |
| `test_migrate_already_v2_is_noop` | Pre-create `config.toml` at target with minimal valid content | Returns immediately; log captures `migrate.already_v2`; no other migration log lines |
| `test_migrate_completed_all_signals` | `monkeypatch.setenv("WORK_JOURNAL_ADO_ORG", "msazure")`; `monkeypatch.setenv("OneDriveCommercial", "C:/od")`; mock `subprocess.run` to return `az account show` → `"foo@microsoft.com"` and `Get-ScheduledTask` → `"2026-05-19T17:30:00"`; create `~/.claude/projects` + `~/.copilot/session-state` dirs under `tmp_path` and monkeypatch `Path.home()` | File written; loadable via `Config.load(path=target)` without error; log captures `migrate.completed` with `inferred_from` containing all 6 source tags |
| `test_migrate_partial_missing_ado_project` | Set `WORK_JOURNAL_ADO_ORG` but no `.env` anywhere, `az account show` succeeds | No file written; log captures `migrate.partial` with `missing_fields=["ado.project"]` and `remediation="work-journal init"` |
| `test_migrate_idempotent_within_process` | Call `migrate_v1_if_needed(target)` twice in succession with all signals present | Second call no-ops at the `_MIGRATION_ATTEMPTED` gate; log captures exactly one `migrate.completed` record |
| `test_migrate_does_not_touch_state_json` | Pre-create `state.json` with known content; run migration with all signals | After migration, `state.json` content + mtime unchanged |
| `test_migrate_log_line_field_completeness` | All-signals path | Assert log record has every field listed in §Migration Detection Algorithm event taxonomy table |
| `test_migrate_az_subprocess_timeout` | `subprocess.run` raises `TimeoutExpired` on `az account show` | `ado.user_email` ends up in `missing_fields`; migration still produces a `migrate.partial` log line; no crash |

**Patterns to follow:**
- `tmp_path` fixture for target dir; `monkeypatch.setattr("platformdirs.user_config_dir", lambda *a, **kw: str(tmp_path))` (see `state/store.py:24` comment about resolving via module attribute).
- `monkeypatch.setenv` / `delenv` for env-var signals.
- `monkeypatch.setattr("subprocess.run", fake_run)` where `fake_run` is a small dispatcher inspecting argv to return canned `CompletedProcess` for `az` vs `powershell.exe`.
- `caplog` fixture (or structlog `capture_logs` context manager from `structlog.testing`) for log assertions.
- `monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)` for filesystem-signal tests.

### `Config.load()` integration tests (one new test in `test_config.py`)

| Test | Setup | Assertion |
|------|-------|-----------|
| `test_load_invokes_migration_before_missing_raise` | tmp_path empty (no config); patch `migrate_v1_if_needed` with a mock that writes a minimal valid config | `Config.load(path=target)` returns a Config (no `ConfigMissing`); mock called exactly once with `target` |
| `test_load_skips_migration_when_config_exists` | Pre-create config; patch `migrate_v1_if_needed` to track calls | Migration mock called once (but its real implementation would no-op); load returns successfully |

### `scripts/onboard.ps1` tests

**PSScriptAnalyzer lint as the ONLY pre-ship check.** Per the §Pre-release smoke note in CONTEXT.md Discretion items: "not blocking for v2.0.0 ship, but Mihir's own v2.0 cutover IS the first real smoke." Integration testing of the orchestrator requires a real corp Windows laptop with the full prereq chain (pipx, az, Copilot CLI, OneDrive signed in, PSGallery reachability) — not feasible in a unit-test harness, and the orchestrator's value is end-to-end glue, not per-step logic that can be mocked usefully.

Recommended lint command (one-line addition to `scripts/tests/` or a CI-less manual gate):

```powershell
Install-Module -Name PSScriptAnalyzer -Scope CurrentUser -Force
Invoke-ScriptAnalyzer -Path scripts/onboard.ps1 -Severity @('Error','Warning')
# Must return zero records.
```

**Document why integration testing is deferred:** the orchestrator's failure modes are dominated by environment state (corp policy, install state of 4 separate external tools) that no mock can faithfully simulate. Mihir's manual cutover (Discretion item: "Mihir's own v2.0 cutover IS the first real smoke") is the integration test. Any drift discovered → v2.0.1 patch.

## Validation Architecture

Per `.planning/config.json` convention — nyquist_validation assumed enabled unless explicitly false.

### Test Framework

| Property | Value |
|----------|-------|
| Framework | pytest (already in `[project.optional-dependencies].dev`) |
| Config file | `pyproject.toml` (existing `[tool.pytest.ini_options]` section) |
| Quick run command | `pytest tests/test_migrate.py -x` |
| Full suite command | `pytest -x` |

### Phase Requirements → Test Map

| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|-------------|
| PKG-06 | README documents onboarding flow + 4 common errors | manual (doc review) | `markdownlint README.md` (if available) + visual review against §README outline | ❌ Wave 0 (README rewrite) |
| MIG-01 | Detect v1 install via state.json / .env presence | unit | `pytest tests/test_migrate.py::test_migrate_completed_all_signals -x` | ❌ Wave 0 |
| MIG-02 | Read env + .env + state; write populated config.toml | unit | `pytest tests/test_migrate.py::test_migrate_completed_all_signals -x` | ❌ Wave 0 |
| MIG-03 | Preserve state.json | unit | `pytest tests/test_migrate.py::test_migrate_does_not_touch_state_json -x` | ❌ Wave 0 |
| MIG-04 | No-op when no v1 signals | unit | `pytest tests/test_migrate.py::test_migrate_no_v1_signals_is_noop -x` | ❌ Wave 0 |
| MIG-05 | Emit explicit log line summarizing migration | unit | `pytest tests/test_migrate.py::test_migrate_log_line_field_completeness -x` | ❌ Wave 0 |

### Sampling Rate

- **Per task commit:** `pytest tests/test_migrate.py -x` (under 5s on the new module alone)
- **Per wave merge:** `pytest -x` (full suite — ensures no regression in config loader, init wizard, or downstream consumers)
- **Phase gate:** Full suite green + PSScriptAnalyzer clean on `scripts/onboard.ps1` + manual README + docs/REFERENCE.md review against the §README outline before `/gsd-verify-work`

### Acceptance proof for the 5 Roadmap SC

| SC | Proof artifact | Method | Gate |
|----|----------------|--------|------|
| 1: Migration runs implicitly on first v2 subcommand | `test_load_invokes_migration_before_missing_raise` | unit | BLOCKING |
| 2: Wheel + onboard.ps1 in same GitHub release | Mihir's manual `gh release create` (D-02) | manual cutover | BLOCKING (informational pre-ship; verified during Mihir's cutover) |
| 3: Teammate can install + run from release assets alone | Mihir's full onboard.ps1 cutover from a clean temp dir | manual | BLOCKING (informational pre-ship) |
| 4: README documents 4 common errors | Visual review of rewritten README §Common errors | manual | BLOCKING |
| 5: Migration leaves state.json untouched | `test_migrate_does_not_touch_state_json` | unit | BLOCKING |

### Wave 0 Gaps

- [ ] `tests/test_migrate.py` — covers MIG-01..05 (new test file)
- [ ] `tests/test_config.py` — add `test_load_invokes_migration_before_missing_raise` + `test_load_skips_migration_when_config_exists`
- [ ] `src/work_journal/migrate/__init__.py` + `detect.py` + `emit.py` (new package)
- [ ] `src/work_journal/config_io.py` — shared TOML rendering module extracted from `cli/init.py` (alternatively keep the rendering in `cli/init.py` and have `migrate/emit.py` import from there; planner picks)
- [ ] Framework install: none — pytest + structlog already in dev deps; no new test infrastructure
- [ ] `scripts/onboard.ps1` — new PowerShell file
- [ ] `README.md` — full rewrite
- [ ] `docs/REFERENCE.md` — new file

## Risks & Landmines

### Corp env quirks (will hit real teammates)

| Quirk | Impact on Phase 9 | Mitigation |
|-------|-------------------|------------|
| PSGallery blocked (`oneget.azureedge.net`) | `Install-Module BurntToast` fails | D-05 step 6 named remediation; toast is optional (Phase 5 D-09 fallback to Event Log) — onboard.ps1 still bails clean |
| AppLocker may block unsigned `.ps1` execution | `.\onboard.ps1` fails before step 1 | Document `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned -Force` or `Unblock-File .\onboard.ps1` in README §Onboarding troubleshooting (Path B specifically — files downloaded via browser carry the Zone.Identifier ADS) |
| pipx not installed | Step 1 fails | Already in D-05 named remediation |
| `gh` not installed/authed | Path A onboarding fails before step 1 even runs | Path B (browser) explicitly documented per D-03 — teammates without `gh` use Path B |
| `az` token expired silently | `az account show` succeeds with cached identity but token-refresh fails later in `work-journal doctor` | Step 2 calls `az account show` not `az account get-access-token`; doctor's ADO probe at step 5 catches the real auth state |

### Schema drift between migration-emitted and init-emitted config.toml

**Risk:** Two TOML emitters (one in `cli/init.py`, one in new `migrate/emit.py`) drift over time as Phase 6 schema evolves. A migration-written config could validate today but become invalid after a schema field is added in v2.1.

**Mitigation:** Single shared emitter. Extract `_render_toml` / `_q` / `_b` / `_write_config_atomic` / `_cleanup_stale_tmps` from `cli/init.py` into `config_io.py`. Both call sites import from there. The `Config.load(path=tmp)` final-gate validation in `_write_config_atomic` (currently at `cli/init.py:184-195`) catches schema mismatches at write time on both code paths.

### Log-line cardinality (MIG-05 risk)

**Risk:** MIG-05 mandates "one log line summarizing what it migrated" — easy to accidentally emit one log per probe step ("checked env var", "checked .env", "checked task scheduler", ...) which buries the summary.

**Mitigation:** The detect helper returns a single `signals` dataclass; the emit helper logs exactly once at the end. Module-level `_MIGRATION_ATTEMPTED` flag (see §Config.load() Integration) guarantees one log per CLI process even if `Config.load()` is called multiple times. Probe-internal logs use `log.debug(...)` (not `info`) so default INFO-level production logs see exactly one record.

### Same-process Config.load() re-entry

**Risk:** `cli/init.py:_write_config_atomic` calls `Config.load(path=tmp)` as a final-gate validator. With the migration hook in `load()`, the validator call would re-enter `migrate_v1_if_needed(tmp)`.

**Verified safe — but document the chain:**
1. Wizard writes wizard output to `<target>.tmp.<pid>`.
2. Calls `Config.load(path=tmp)` for validation.
3. `migrate_v1_if_needed(tmp)` enters.
4. Module-level `_MIGRATION_ATTEMPTED` flag is `False` on a fresh `init` run (wizard didn't trigger migration first).
5. `target.exists()` check: `tmp` exists (wizard just wrote it). Returns `migrate.already_v2` log, flag flipped True.
6. `load()` continues normally.

**The subtle case:** if `init` runs AFTER `migrate_v1_if_needed` already ran (e.g., a hypothetical future call path that loads config, then re-inits), the `_MIGRATION_ATTEMPTED` flag short-circuits the second call. Cleaner.

**The truly subtle case:** `cli/init.py:_load_current_for_reconfigure` (line 580+) calls `Config.load()` once to read current values. That call WILL trigger migration if `_MIGRATION_ATTEMPTED` is False — but `target.exists()` is True (we're reconfiguring, so config is present), so the no-op `already_v2` path fires. Then the wizard writes new content and final-gates with `Config.load(path=tmp)` — flag already True, no-op. Confirmed safe.

### Config.load() is NOT cached / singleton'd

Reading `config.py:144-228`: every `Config.load()` call does a fresh file read + pydantic validation. No `@lru_cache`, no module-level instance. This means:
- Multiple `Config.load()` calls in one process = multiple file reads (small cost; not a correctness issue).
- The migration helper's `target.exists()` check sees the latest filesystem state (no stale cache to invalidate).
- The `_MIGRATION_ATTEMPTED` flag is the ONLY in-process guard against duplicate migration runs.

**Action item for planner:** if a future phase introduces config caching, the `_MIGRATION_ATTEMPTED` flag stays correct (it's process-scoped, not load-scoped) — but the cache layer should be set up AFTER the migration pre-check, not before.

### `.env` parser security (lift from v1 verbatim)

**Risk:** Lifting v1's stdlib `.env` parser without re-auditing. The pre-Phase-6 `load_dotenv_if_present` (per `git show ee737c1:src/work_journal/config.py`, referenced in CONTEXT.md `<canonical_refs>`) processes untrusted file content from disk locations including `cwd`.

**Mitigation:** Only parse for the specific keys we care about (`WORK_JOURNAL_ADO_ORG`, `WORK_JOURNAL_ADO_PROJECT`, `WORK_JOURNAL_ADO_USER_EMAIL`); ignore everything else. Don't `os.environ.update(...)` — read into a local dict. Skip lines that don't match `^[A-Z_][A-Z0-9_]*=.*$`. This is paranoid but free.

### `onboard.ps1` ↔ Phase 8 `install-schedule` step-7 contract

`install-schedule` (Phase 8) is a `WorkJournalError`-emitting Python subcommand. Its non-zero exit codes route through `cli/__init__.py:279-287` (EXIT_GENERIC_ERROR = 1). The onboard.ps1 step 7 `if ($LASTEXITCODE -ne 0)` check catches this and surfaces the underlying error to the teammate. No contract change needed — Phase 8 already produces human-readable stderr per Phase 8 D-D3.

## Assumptions Log

> All decisions for Phase 9 are already locked in CONTEXT.md (D-01 through D-08) and the canonical references are verified-in-source. The recommendations in this research are derived from CONTEXT.md + already-read repo code, not from training-data assumptions.

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | `tomli_w` is not in the locked dep set and adding it violates the "no new Python deps" constraint | Pydantic Schema Constraints | Low — if the planner decides `tomli_w` is worth the dep, the recommended hand-render strategy still works as an alternative |
| A2 | The v1 `.env` parser pattern at `git show ee737c1:src/work_journal/config.py` only contributed `WORK_JOURNAL_ADO_ORG` (not project / user_email) — based on CONTEXT.md `<canonical_refs>` wording "the only v1 env var" | Migration Detection Algorithm probe #4 | If v1 also wrote `WORK_JOURNAL_ADO_PROJECT` to `.env`, the inference broadens (better outcome — more `migrate.completed`, fewer `migrate.partial`) |
| A3 | `subprocess.run(["powershell.exe", ...])` for `Get-ScheduledTask` works without elevation when reading from `\WorkJournal\` (a user-context folder) | Migration Detection Algorithm probe #5 | If elevation is required, the probe returns empty → falls back to `17:30` default → migration still succeeds, just without inferred schedule time |
| A4 | The `_MIGRATION_ATTEMPTED` module-level flag survives across multiple `Config.load()` calls in the same Python interpreter (it does — module-level state persists) | Config.load() Integration | None — verified by Python semantics |

## Open Questions

1. **Should `migrate/emit.py` import the renderer from `cli/init.py`, or should the renderer move to a neutral `config_io.py` module?**
   - What we know: `cli/init.py:_render_toml` is already module-private. Both options work.
   - What's unclear: planner preference for refactor scope.
   - Recommendation: extract to `config_io.py` — same diff size, cleaner dependency direction (CLI depends on config IO, not the other way around).

2. **Does `docs/REFERENCE.md` need a "v1 → v2 manual recovery" section for Mihir, or does the conversation-only path (per D-06) cover it?**
   - What we know: D-06 says Mihir's cutover is a conversation, not a doc.
   - What's unclear: whether some breadcrumb in `docs/REFERENCE.md` (e.g., "if a teammate had a v1 install on this laptop, the migration helper handles it automatically — verify with `work-journal doctor`") is worth one paragraph.
   - Recommendation: add one paragraph under §Inspecting state and logs ("If you previously ran a v1 install, the v2 first-run reads `state.json` watermarks unchanged — verify with `work-journal heartbeat` returning 0"). Doesn't violate D-06 (it's teammate-facing, not Mihir-specific).

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| Python 3.12+ | All migration code | ✓ (per CLAUDE.md stack) | 3.12.x | — |
| `pytest` | Migration tests | ✓ (dev deps) | per pyproject.toml | — |
| `structlog` | MIG-05 log emission | ✓ (runtime dep) | 25.5.0 | — |
| `platformdirs` | Path resolution | ✓ (runtime dep) | 4.9.6 | — |
| `pydantic` | Config validation | ✓ (runtime dep) | 2.x | — |
| `tzlocal` | `journal_timezone` default | ✓ (runtime dep) | per pyproject.toml | hardcode `"UTC"` |
| `powershell.exe` | Task Scheduler probe | ✓ (Windows-only target) | 5.1+ | inference of `schedule.daily_time` skipped → default `"17:30"` |
| `az` CLI | `ado.user_email` inference | ✓ (Phase 9 prereq) | per `az --version` | inference skipped → `migrate.partial` with `missing_fields=["ado.user_email"]` |
| `pipx` | Teammate onboarding only | ✗ (may not be on teammate machine) | — | `onboard.ps1` step 1 named remediation: `python -m pip install --user pipx` |
| `gh` CLI | Onboarding Path A only | ✗ (may not be on teammate machine) | — | Path B (browser download) per D-03 |
| `BurntToast` PSGallery module | Toast notifications | ✗ (PSGallery corp-blocked common) | — | D-05 step 6 named remediation; toast is optional |
| `PSScriptAnalyzer` | onboard.ps1 lint pre-ship | ✗ (developer-side only) | — | `Install-Module PSScriptAnalyzer -Scope CurrentUser -Force` — one-time |

**Missing dependencies with no fallback:** None.

**Missing dependencies with fallback:** All teammate-side dependencies have explicit fallbacks documented in either onboard.ps1 step messages or README §Onboarding.

## Security Domain

> `security_enforcement` is not explicitly set in `.planning/config.json` (no config currently); applying default = enabled.

### Applicable ASVS Categories

| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V2 Authentication | yes (transitive — migration shells out to `az account show` which uses cached Entra refresh token) | Use cached `az` token via subprocess; no token handling in Python code |
| V3 Session Management | no | No sessions — daily job, no web surface |
| V4 Access Control | no | Single-user tool; file ACLs are OS-level (`%LOCALAPPDATA%` is per-user) |
| V5 Input Validation | yes | `.env` parser MUST validate key shape and ignore non-matching lines (see Risks §`.env` parser security); pydantic schema validates all written TOML values |
| V6 Cryptography | no | No new crypto — token cache is `az`-owned (DPAPI via Azure CLI) |

### Known Threat Patterns for this stack

| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| Untrusted `.env` file injects unexpected env-shaped tokens | Tampering | Read into local dict, only extract known keys, regex-validate `^[A-Z_][A-Z0-9_]*=.*$` |
| `subprocess.run(["powershell.exe", ...])` with derived strings | Injection | Use list-form args (no `shell=True`); never interpolate user input into command string (only constant strings + paths from `importlib.resources`) — same pattern as `cli/install_schedule.py` (Phase 8) and `cli/bootstrap.py` |
| `subprocess.run(["az", "account", "show", ...])` waits indefinitely | DoS-self | Explicit `timeout=10` on every subprocess call |
| Migration writes config.toml that fails Config.load validation | Data integrity | Reuse `_write_config_atomic`'s `validate=True` final-gate (unlink tmp on validation failure, never produce a corrupted target file) |
| `~/.claude/projects` path may be a symlink to an attacker location | Tampering (low likelihood — user owns their home dir) | Single-user tool, host security model = OS user; not in threat model |
| `onboard.ps1` unsigned execution on a corp-locked machine | Tampering / AppLocker | Document `Unblock-File` remediation in README §Onboarding; signing the script is deferred (no code-signing certificate in scope for v2.0) |

## Sources

### Primary (HIGH confidence)
- `.planning/phases/09-v1-v2-migration-teammate-onboarding-docs/09-CONTEXT.md` — all D-01..D-08 + Discretion items
- `.planning/REQUIREMENTS.md` — PKG-06, MIG-01..MIG-05 verbatim
- `src/work_journal/config.py` (lines 1-228) — pydantic schema, `Config.load()` entry, exception raise sites
- `src/work_journal/cli/init.py` (lines 1-772) — `_render_toml`, `_write_config_atomic`, `_cleanup_stale_tmps`, `_load_current_for_reconfigure` patterns to extract/mirror
- `src/work_journal/state/store.py` (lines 1-89) — atomic write pattern, `_migrate_legacy_doubled_path` precedent for read-only-on-state migration
- `src/work_journal/exceptions.py` — `WorkJournalError` hierarchy, `ConfigMissing` raise contract
- `src/work_journal/cli/__init__.py` (lines 1-315) — composition root dispatch, `_safe_notify` handler
- `src/work_journal/obs/logging.py` — `event="..."` namespace convention
- `README.md` (lines 1-104) — content to redistribute per D-07
- `.planning/phases/08-scheduler-registration-subcommand/08-CONTEXT.md` — D-D1 step sequence, D-D4 v1 script deletions, D-D3 exit-code surface
- `.planning/phases/06-wheel-portable-config-foundation/06-CONTEXT.md` — D-03..D-06, D-11 schema constraints

### Secondary (MEDIUM confidence)
- v1 `.env` parser pattern (referenced as `git show ee737c1:src/work_journal/config.py` per CONTEXT.md — not re-fetched in this research session; lift verbatim with the security guards in §Risks)

### Tertiary (LOW confidence)
- None — all claims grounded in already-read repo source

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH — fully constrained by CLAUDE.md + Phase 6 D-03..D-06; no new deps allowed
- Architecture (migration trigger / TOML emission / log-line shape): HIGH — every recommendation maps to a verified file/line/decision
- Pitfalls (corp env, PSGallery, .env injection, subprocess injection): HIGH — directly grounded in Phase 5 D-10 + Phase 8 D-D1 + already-read code

**Research date:** 2026-05-19
**Valid until:** 2026-06-19 (30 days — codebase is stable, no fast-moving externals)
