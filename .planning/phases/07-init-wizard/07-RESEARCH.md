# Phase 7: Init Wizard - Research

**Researched:** 2026-05-18
**Domain:** Interactive CLI wizard (questionary) + atomic TOML writer that round-trips through Phase 6 pydantic schema
**Confidence:** HIGH (questionary API verified upstream; ADO probe + atomic-write + APPDATA resolution all already in-repo and reusable verbatim)

## Summary

Phase 7 is a thin wizard layer on top of already-built primitives. Phase 6 owns the validation contract (`Config.load()` is the round-trip target). `cli/doctor.py`, `cli/bootstrap.py`, `state/store.py`, and `journal/writer.py` collectively provide: the ADO `connectionData` probe shape, the `platformdirs(appauthor=False)` APPDATA resolution, and the canonical atomic temp+`os.replace` pattern. The wizard composes these — it should not invent new variants.

The one genuinely new dependency surface is `questionary` (2.1.1, Aug 2025; pulls in `prompt_toolkit`). The critical landmine is its two-method API: **`.ask()` swallows Ctrl-C and returns `None`**, while **`.unsafe_ask()` raises `KeyboardInterrupt`**. D-15 says Ctrl-C must produce an explicit "Aborted, no config written" + non-zero exit, so the wizard MUST use `.unsafe_ask()` consistently and wrap the whole walk in a single `try/except KeyboardInterrupt`. Using `.ask()` would silently return `None` mid-wizard and fail later with confusing pydantic validation errors instead of the clean abort message D-15 mandates.

**Primary recommendation:** Build `cli/init.py` as a linear sequence of small `_prompt_*` helpers that each call `.unsafe_ask()`. Accumulate answers into a plain `dict[str, Any]`, render to TOML by hand (no `tomli_w` — `doctor._format_effective_config` already proves the hand-render pattern works and avoids a dep). Final-stage gate: temp-write the rendered TOML, call `Config.load(path=temp_path)`, and only on success do `os.replace` to the real target. ADO probe reuses `bootstrap.py:55-67` verbatim (same `connectionData` URL, same `auth.get_token`, same 15s timeout).

## User Constraints (from CONTEXT.md)

### Locked Decisions

**D-01..D-03 — Prompt library + UX shell**
- Use `questionary` (pulls in `prompt_toolkit`); add to `pyproject.toml` runtime deps.
- Mixed widget style: `questionary.select` for boolean / finite-set; `questionary.text` for free-text. No `select` for high-cardinality (tz, schedule time).
- Default styling — no custom `Style` object.

**D-04..D-08 — Validation behavior**
- ADO probe failure → in-loop re-prompt (cap 3 retries; final retry exits to "run `az login` manually"). Probe: `az account get-access-token --resource 499b84ac-1321-427f-aa17-267ca6975798/.default` + `GET https://dev.azure.com/{org}/_apis/connectionData?api-version=7.1-preview.1`.
- `journal.output_dir` stores literal `${OneDriveCommercial}/work-journal` template; resolve once to validate, store templated.
- If resolved journal dir missing → prompt `Create [path]? (Y/n)` (default yes); mkdir if yes, else re-prompt.
- Always ask `Do you use Claude Code? (y/n)` and `Do you use Copilot CLI? (y/n)` explicitly; defaults `~/.claude/projects/` and `~/.copilot/session-state/`. If "no" → write `enabled = false`, omit `sessions_path`.
- Timezone default `tzlocal.get_localzone_name()`; validate via `zoneinfo.ZoneInfo(value)`; re-prompt on failure (no fuzzy-match).

**D-09..D-11 — --reconfigure semantics**
- Show `[current: <value>]` in prompt label; `default=` carries the literal current value.
- Per-source `enabled` re-asked; flipping y→n writes `enabled = false` and SKIPS path prompt; do NOT strip the previous `sessions_path` from disk (leave inert).
- Validate every field on every reconfigure run.

**D-12..D-16 — --write-default + atomic write + abort**
- Template at `src/work_journal/resources/config/default.toml.template`, loaded via `importlib.resources`.
- Unit test asserts template covers every required pydantic field (schema-template drift gate).
- Wizard accumulates all answers in memory, writes ONCE to `.tmp` + `Path.replace()` after all validation passes.
- Ctrl-C → `Aborted, no config written` + non-zero exit. No draft.
- At start: silent `mkdir -p` of `%APPDATA%/work-journal/` + unlink stale `config.toml.tmp`.

### Claude's Discretion
- Exact order of source-enable prompts (keep INIT-01 order unless awkward in practice).
- Whether to print final "Here's what will be written" summary block + `Proceed? (Y/n)`. Recommended.
- Where to source well-known default session paths (prefer reuse if existing helper; else hardcode `Path.home() / ".claude/projects"`, `Path.home() / ".copilot/session-state"`).
- ADO probe retry cap exact value (D-04 says 3; adjust after smoke).
- `--non-interactive` failure-fast flag — out of scope unless test ergonomics force it.

### Deferred Ideas (OUT OF SCOPE)
- v1→v2 migration on first run (Phase 9).
- `--non-interactive` flag for CI.
- Fuzzy-matching similar IANA names on tz parse failure.
- `work-journal config show` / `config path` subcommand.
- Interactive editing of existing config without re-walking the wizard.

## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| INIT-01 | `work-journal init` interactive wizard prompts in order: ADO org/project/email → Claude enabled+path → Copilot enabled+path → journal output → IANA tz → schedule time → catchup window. | `questionary.text` + `questionary.select` + linear `_prompt_*` helpers in `cli/init.py`. Order locked by D-01..D-08. |
| INIT-02 | Wizard sets per-source `enabled` flags explicitly; disabled sources are skipped silently at runtime. | Round-trips through Phase 6 `ConfigClaude.enabled` / `ConfigCopilot.enabled` (already implemented in `config.py:50-83`). |
| INIT-03 | Wizard validates each input before proceeding: paths exist or can be created, ADO probe succeeds, timezone parses. | Reuse `bootstrap.py:55-67` probe; `zoneinfo.ZoneInfo()`; `Path.exists()` + `os.access(os.W_OK)`; D-06 mkdir on miss. |
| INIT-04 | Wizard writes `config.toml` atomically (temp + `os.replace`); never leaves a partial file. | Mirror `state/store.py:78-89` and `journal/writer.py:119-127` exactly. |
| INIT-05 | `work-journal init --write-default` writes a commented template the user edits; `doctor` validates. | `importlib.resources.files("work_journal.resources.config").joinpath("default.toml.template").read_text()` → atomic write to APPDATA. |
| INIT-06 | Re-running `init` with existing config is non-destructive no-op with "use `init --reconfigure`" message; `--reconfigure` walks wizard with current values pre-filled. | Check `default_config_path().exists()` before walking; `--reconfigure` loads current `Config.load()`, threads values into `default=` args + `[current: X]` label. |

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|--------------|----------------|-----------|
| Interactive prompting | CLI (cli/init.py) | — | New surface; one module. |
| Per-field validation (paths, tz, ADO probe) | CLI (cli/init.py helpers) | Config loader (final gate) | Wizard does friendly per-step validation in-loop; final `Config.load()` is the authoritative gate. |
| TOML rendering | CLI (cli/init.py) | — | Hand-rendered (no `tomli_w` dep, per Phase 6 D-13 precedent). |
| Atomic write | CLI (cli/init.py) | — | Reuses temp+`os.replace` pattern; no new abstraction. |
| Template-as-resource loading | resources/config + importlib.resources | — | Mirrors Phase 6 D-07/D-08 PS template + Copilot prompt mechanism. |
| ADO probe | auth + httpx (existing) | cli/init.py caller | Wizard imports `auth.get_token(auth.ADO_RESOURCE)` and re-uses bootstrap probe URL template. |
| Config schema | config.py (Phase 6, frozen) | — | Wizard does NOT extend or modify the schema. |

## Standard Stack

### Core (already in pyproject.toml)
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| `pydantic` | >=2.0,<3.0 | Final-gate validation via `Config.load()` | Already the Phase 6 schema target. Wizard is upstream of the validator, not parallel to it. |
| `platformdirs` | 4.9.6 | Resolve `%APPDATA%/work-journal/` for config.toml | Already used in `config.py:32-40` (`default_config_path()`); wizard imports `default_config_path()` directly. |
| `tzlocal` | >=5.2 | Default value for `journal.timezone` prompt | Already a runtime dep (Phase 4). Use `tzlocal.get_localzone_name()` — returns IANA string. |
| `httpx` | 0.28.1 | ADO `connectionData` probe | Already used by `bootstrap.py` and `doctor.py`; reuse same call shape. |
| `importlib.resources` | stdlib | Load `default.toml.template` | Already proven by `resources/scripts/run-daily.ps1.template` pattern. |

### NEW dependency (D-01)
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| `questionary` | **2.1.1** (Aug 28, 2025) | Interactive prompts with validators, defaults, select widgets | De-facto Python interactive-prompt library in 2025/2026. Maintained, typed, ~1 transitive dep (`prompt_toolkit`). Verified via PyPI registry. `[VERIFIED: pypi.org/pypi/questionary]` |

**Indirect:** `prompt_toolkit>=3.0.36` (questionary's only runtime dep — adds ~1.5MB on disk; acceptable for a one-shot wizard).

**Installation:**
```bash
# Add to [project.dependencies] in pyproject.toml:
"questionary>=2.1,<3.0",
```

**Version verification — DONE:**
- `questionary` 2.1.1 — released 2025-08-28, requires Python >=3.9 (we're on 3.12). `[VERIFIED: PyPI JSON, fetched 2026-05-18]`

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| `questionary` | `prompt_toolkit` directly | Lower-level; wizard would re-implement select/text/confirm widgets and validator loops. Adds ~50 LOC for zero capability gain. Rejected per D-01. |
| `questionary` | `click.prompt` + `inquirer` | `click` we don't have (would conflict with existing argparse dispatch); `inquirer` is unmaintained (last release 2023). Rejected. |
| `questionary` | Hand-rolled `input()` loops | Defensible but loses the validator-loop ergonomics and the `select` widget. D-01 explicitly chose questionary. |
| `tomli_w` for write-out | Hand-rendered TOML string | Hand-render is already the Phase 6 D-13 precedent (`doctor._format_effective_config`). Avoids new dep. The wizard's TOML is small + flat — hand-render is ~30 LOC. |

## Architecture Patterns

### System Architecture Diagram

```
User shell
    |
    v
work-journal init [--write-default | --reconfigure]   (argparse dispatch in cli/__init__.py)
    |
    v
cmd_init (cli/init.py)
    |
    +-- if --write-default --> _emit_default_template --> importlib.resources --> atomic write --> exit
    |
    +-- if existing config and not --reconfigure --> print "use --reconfigure" --> exit 0
    |
    +-- mkdir APPDATA + unlink stale .tmp                      [D-16]
    |
    +-- load current config (if --reconfigure)                 [D-09]
    |
    +-- LINEAR PROMPT SEQUENCE (each helper uses .unsafe_ask())
    |     _prompt_ado_org_project_email
    |       \-- ADO probe loop (cap 3) --> auth.get_token + httpx GET connectionData
    |     _prompt_claude_enabled --> _prompt_claude_path (if enabled)
    |     _prompt_copilot_enabled --> _prompt_copilot_path (if enabled)
    |     _prompt_journal_output_dir --> resolve ${VAR}, mkdir-if-missing prompt
    |     _prompt_timezone --> ZoneInfo() parse
    |     _prompt_schedule_time --> HH:MM regex
    |     _prompt_catchup_days --> int range [1, 7]
    |
    +-- _render_toml(answers)                                  [hand-render, mirror doctor._format_effective_config]
    |
    +-- write to {config_path}.tmp.{pid}
    |
    +-- FINAL GATE: Config.load(path=tmp)                      [authoritative validation]
    |
    +-- (optional) print summary + Proceed? (Y/n) confirm      [Claude's Discretion]
    |
    +-- os.replace(tmp, config_path)                           [D-14]
    |
    +-- print "Config written to <path>. Run `work-journal doctor` to verify."
    |
    v
exit 0

EXCEPTION PATHS:
    KeyboardInterrupt --> print "Aborted, no config written" --> sys.exit(1)   [D-15]
    Any pydantic validation error at final gate --> unlink tmp, print field path, re-prompt loop or abort
    WorkJournalError --> propagates to cli/__init__.py:231 (notify ladder)
```

### Recommended Project Structure

```
src/work_journal/
├── cli/
│   ├── __init__.py            # MODIFY: add `init` subparser + dispatch arm
│   └── init.py                # NEW: wizard module (entry: cmd_init)
└── resources/
    └── config/                # NEW directory
        ├── __init__.py        # NEW: empty marker (importlib.resources needs it)
        └── default.toml.template  # NEW: D-12 commented template

tests/
└── cli/
    ├── test_init_wizard.py    # NEW: unit + integration tests (monkeypatch questionary)
    └── test_init_template_schema_parity.py  # NEW: D-13 drift gate
```

### Pattern 1: Questionary helper that uses unsafe_ask + validator

**What:** Each prompt step is a small helper returning the validated value. All use `.unsafe_ask()` so Ctrl-C raises `KeyboardInterrupt` cleanly to the top-level `cmd_init` handler (D-15).

**When to use:** Every prompt in the wizard.

**Example:**
```python
# src/work_journal/cli/init.py
import questionary  # lazy-imported at module top is fine; or inside cmd_init for test ergonomics

def _prompt_ado_org(default: str | None = None, *, current: str | None = None) -> str:
    label = "Azure DevOps organization"
    if current is not None:
        label += f" [current: {current}]"
    label += ":"

    def _validate(value: str) -> bool | str:
        v = value.strip()
        if not v:
            return "Required"
        if "/" in v or " " in v:
            return "Must be a single org slug (no slashes or spaces)"
        return True

    return questionary.text(
        label,
        default=default or current or "",
        validate=_validate,
    ).unsafe_ask().strip()
```

**Why `.unsafe_ask()` not `.ask()`:** `.ask()` swallows Ctrl-C and returns `None`. D-15 mandates a clean abort message + non-zero exit, which requires the interrupt to propagate. `.ask()` would cause silent `None` returns that fail later at pydantic validation with confusing errors.

`[CITED: questionary.readthedocs.io/en/stable/pages/advanced.html]`

### Pattern 2: ADO probe loop (D-04)

**What:** Re-prompt up to 3 times on probe failure; after 3 print the "exit and run `az login`" message and raise to abort.

**Example:**
```python
# Reuses bootstrap.py:55-67 verbatim — same URL template, same auth path, same timeout
from work_journal import auth
from work_journal.cli.bootstrap import ADO_PROBE_URL_TEMPLATE, PROBE_TIMEOUT_SEC
import httpx

MAX_ADO_PROBE_RETRIES = 3

def _probe_ado(org: str) -> None:
    """Raises httpx.HTTPStatusError on probe failure; AuthExpired if az has no session."""
    token = auth.get_token(auth.ADO_RESOURCE)  # may raise AuthExpired
    url = ADO_PROBE_URL_TEMPLATE.format(org=org)
    r = httpx.get(url, headers={"Authorization": f"Bearer {token}"}, timeout=PROBE_TIMEOUT_SEC)
    r.raise_for_status()

def _prompt_ado_with_probe(current: dict | None) -> dict:
    for attempt in range(MAX_ADO_PROBE_RETRIES):
        org = _prompt_ado_org(current=current.get("org") if current else None)
        project = _prompt_ado_project(current=current.get("project") if current else None)
        user_email = _prompt_ado_user_email(current=current.get("user_email") if current else None)
        try:
            _probe_ado(org)
            return {"org": org, "project": project, "user_email": user_email}
        except (httpx.HTTPError, AuthExpired) as e:
            remaining = MAX_ADO_PROBE_RETRIES - attempt - 1
            print(f"ADO probe failed: {e}")
            if remaining > 0:
                print(f"Try again ({remaining} attempts left). Hint: run `az login` if you haven't.")
            else:
                print("Out of retries. Run `az login` and re-run `work-journal init`.")
                raise WizardAborted("ADO probe failed after 3 attempts")
```

### Pattern 3: Atomic write to APPDATA (D-14, D-16)

**What:** Mirror `state/store.py:78-89` exactly — same pid-suffixed sibling temp + `os.replace`.

**Example:**
```python
import os
from work_journal.config import default_config_path

def _write_config_atomic(rendered_toml: str) -> Path:
    target = default_config_path()
    target.parent.mkdir(parents=True, exist_ok=True)   # D-16 silent mkdir
    # D-16: unlink any stale .tmp from a prior aborted write
    for stale in target.parent.glob(f"{target.name}.tmp.*"):
        try:
            stale.unlink()
        except OSError:
            pass
    tmp = target.with_name(f"{target.name}.tmp.{os.getpid()}")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(rendered_toml)
        f.flush()
        os.fsync(f.fileno())
    # Final gate before rename:
    Config.load(path=tmp)  # raises ConfigInvalid / MissingEnvVar if anything failed
    os.replace(tmp, target)
    return target
```

### Pattern 4: --reconfigure pre-fill via [current: X] + default=

```python
def _prompt_text_with_current(label: str, *, current: str | None, default: str | None = None,
                              validate=None) -> str:
    full_label = label
    if current is not None:
        full_label = f"{label} [current: {current}]"
    return questionary.text(
        full_label,
        default=current if current is not None else (default or ""),
        validate=validate,
    ).unsafe_ask().strip()
```

### Pattern 5: TOML hand-render (mirror doctor)

`cli/doctor.py:164-208` already shows the exact pattern: build a `list[str]` of lines, quote strings with backslash→forward-slash conversion, emit `true`/`false` for bools, omit `sessions_path` when `enabled = false`. Lift this approach directly.

### Anti-Patterns to Avoid
- **Using `.ask()` anywhere in the wizard** — silently returns `None` on Ctrl-C; breaks D-15. Always `.unsafe_ask()`.
- **Importing `from platformdirs import user_config_dir`** — defeats test fixture monkeypatching. Use `default_config_path()` from `config.py` (already does it right).
- **Calling `Config.model_validate(...)` directly on the in-memory dict** — bypasses the loader's env-var expansion (D-04) and timezone resolution. The final gate MUST be `Config.load(path=tmp_path)` which goes through `load()`.
- **Re-implementing the ADO probe with a different URL or scope** — `bootstrap.py` has the verified shape; importing the URL template + reusing `auth.ADO_RESOURCE` keeps drift to zero.
- **`from questionary import text, select`** — non-lazy module-level imports complicate test monkeypatching. Either lazy-import inside `cmd_init`, or import the `questionary` module (not its members) and reference `questionary.text(...)` so `monkeypatch.setattr("work_journal.cli.init.questionary", FakeQuestionary)` works cleanly.
- **Writing intermediate state to disk between prompts** — explicit non-goal (D-14, D-15).

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Interactive prompts with validation loops | Hand-rolled `while True: input() + validate` | `questionary.text(... validate=...)` | Re-implements widget, default rendering, cursor management. D-01 already chose this. |
| TOML writing | `tomli_w` dep | Hand-render strings (mirror `doctor._format_effective_config`) | Phase 6 precedent; small + flat config; avoids new dep. |
| APPDATA path resolution | `os.environ["APPDATA"] / "work-journal"` | `config.default_config_path()` | Already correct; honors test monkeypatching; survives non-standard profile dirs. |
| Atomic file write | Re-invent temp+rename | Lift `state/store.py:78-89` pattern verbatim | Bug-fixed across 5 phases; `os.fsync` + `os.replace` ordering matters. |
| ADO probe URL building | New `f"https://dev.azure.com/{org}/_apis/..."` | Import `bootstrap.ADO_PROBE_URL_TEMPLATE` | Drift risk vs. the bootstrap path is real (api-version `7.1-preview.1` matters for strict-tenant — see STATE.md commit `6ddfe81`). |
| Timezone validation | String regex or list-membership | `zoneinfo.ZoneInfo(value)` | stdlib; raises `ZoneInfoNotFoundError` cleanly. |
| Default tz lookup | Reading registry / `time.tzname` | `tzlocal.get_localzone_name()` | Already a dep; returns IANA string. |
| Schema-vs-template drift detection (D-13) | Hand-maintained checklist | `Config.model_fields` + recursive introspection | pydantic v2 exposes `BaseModel.model_fields: dict[str, FieldInfo]`; `FieldInfo.is_required()` and `FieldInfo.annotation` enable a single recursive helper. |

**Key insight:** The wizard is integration glue. Every primitive it needs already exists in-repo — the planner should resist the urge to "improve" any of them.

## Runtime State Inventory

Not a rename/refactor phase — skipped per protocol.

## Common Pitfalls

### Pitfall 1: questionary's `.ask()` silently swallows Ctrl-C
**What goes wrong:** Wizard prompts return `None` on Ctrl-C instead of raising; downstream code passes `None` into pydantic validators and the user sees a confusing TypeError or pydantic validation error instead of "Aborted, no config written."
**Why it happens:** questionary's documented design: `.ask()` is the "safe" form that catches `KeyboardInterrupt` and returns `None`.
**How to avoid:** Use `.unsafe_ask()` for every prompt. Wrap `cmd_init` body in `try: ... except KeyboardInterrupt: print("Aborted, no config written"); return 1`.
**Warning signs:** If a test sends Ctrl-C and the wizard advances to the next prompt instead of aborting, the code is using `.ask()`. `[CITED: questionary.readthedocs.io/en/stable/pages/advanced.html]`

### Pitfall 2: prompt_toolkit + pytest capsys interaction
**What goes wrong:** When testing the wizard with pytest's `capsys` or `capfd`, `prompt_toolkit` tries to detect a TTY and may either hang waiting for stdin or fall back to a degraded mode that doesn't fire validators.
**Why it happens:** `prompt_toolkit` calls `sys.stdin.isatty()` and `sys.stdout.isatty()` at prompt creation.
**How to avoid:** Tests should NOT exercise real `questionary.text(...)`. Instead, monkeypatch `work_journal.cli.init.questionary` to a Fake module whose `text`/`select`/`confirm` return objects with `.unsafe_ask()` methods that yield pre-scripted answers.
**Warning signs:** A test hangs in CI but passes locally — prompt_toolkit is blocking on stdin.

### Pitfall 3: ADO probe URL `api-version` drift
**What goes wrong:** Using `api-version=6.0` or omitting the preview tag → strict tenants like `msazure` reject the call with 404.
**Why it happens:** STATE.md commit `6ddfe81` documents that `connectionData` strict-tenant requires `api-version=7.1-preview.1` specifically.
**How to avoid:** Import `ADO_PROBE_URL_TEMPLATE` from `cli/bootstrap.py` (or `cli/doctor.py` — both have it). Do NOT redefine.
**Warning signs:** Probe returns 404 on a known-good org.

### Pitfall 4: `${OneDriveCommercial}` template silently expanded too early
**What goes wrong:** Wizard resolves the template for validation (D-05) and then writes the *resolved* absolute path to disk, breaking portability across machines.
**Why it happens:** Convenient temptation — you have the resolved Path in hand from validation.
**How to avoid:** Validation uses a resolved copy; the value WRITTEN to TOML is the original template string. Test: assert the on-disk `config.toml` contains literal `"${OneDriveCommercial}/work-journal"` after a wizard run on a machine with `OneDriveCommercial` set.

### Pitfall 5: Tests monkeypatching `from questionary import text` won't work
**What goes wrong:** Test does `monkeypatch.setattr("questionary.text", FakeText)` but `cli/init.py` did `from questionary import text` — the module captured a reference at import time; the patch has no effect.
**Why it happens:** Standard Python import semantics.
**How to avoid:** `import questionary` (not `from questionary import ...`) and reference `questionary.text(...)`. Then monkeypatch `work_journal.cli.init.questionary` (the module reference) or `questionary.text` directly — both work.

### Pitfall 6: `Config.load()` rejects the in-memory-rendered config because env vars aren't set on the test machine
**What goes wrong:** Test renders a config with `output_dir = "${OneDriveCommercial}/..."`; `Config.load()` on the temp file raises `MissingEnvVar` because the test runner doesn't have `OneDriveCommercial` set.
**Why it happens:** Phase 6 `load()` expands env vars before pydantic validation.
**How to avoid:** Test fixtures use the existing `fake_onedrive` conftest fixture (sets `OneDriveCommercial` to a tmp dir) OR write a resolved-path test config.

### Pitfall 7: Stale `.tmp.{pid}` from a prior aborted wizard run blocks atomic rename
**What goes wrong:** A prior wizard crashed (not Ctrl-C — actual crash) and left a `config.toml.tmp.12345` next to where the new wizard is trying to write. Modern OSes handle this fine for the rename itself, but it pollutes the directory and is confusing.
**Why it happens:** D-15 ctrl-C handler skips cleanup intentionally to keep the path simple.
**How to avoid:** D-16 explicitly says "unlink any stale `config.toml.tmp` at wizard start" — implement this as `for stale in parent.glob("config.toml.tmp.*"): try: stale.unlink() except OSError: pass`.

### Pitfall 8: Windows path forward-slash vs backslash in TOML
**What goes wrong:** A path written as `"C:\Users\mihir\..."` is invalid TOML (`\U` and `\u` are escape sequences that fail to parse).
**Why it happens:** TOML basic-strings interpret backslash escapes; Windows paths use backslashes.
**How to avoid:** When hand-rendering, normalize to forward slashes: `str(path).replace("\\", "/")`. `doctor._format_effective_config` already does this. Use the same `_q()` helper pattern.

## Code Examples

### Pydantic v2 schema introspection for D-13 drift test

```python
# tests/cli/test_init_template_schema_parity.py
import importlib.resources
import tomllib
from pydantic import BaseModel
from pydantic.fields import FieldInfo

from work_journal.config import Config


def _required_field_paths(model: type[BaseModel], prefix: str = "") -> set[str]:
    """Return dotted paths of every REQUIRED field, recursing into nested BaseModel fields."""
    paths: set[str] = set()
    for name, fi in model.model_fields.items():
        # Skip post-load resolved fields the wizard never writes:
        if name in {"journal_output_dir_resolved", "local_tz"}:
            continue
        ann = fi.annotation
        full = f"{prefix}{name}" if not prefix else f"{prefix}.{name}"
        if isinstance(ann, type) and issubclass(ann, BaseModel):
            # Recurse — but only if THIS section has no factory default
            # (factories like ConfigSchedule/ConfigCatchup mean the section
            # is optional, but its fields are still required IF the user
            # provides the section).
            paths.update(_required_field_paths(ann, full))
        else:
            if fi.is_required():
                paths.add(full)
    return paths


def test_default_template_covers_every_required_field():
    template_text = (
        importlib.resources.files("work_journal.resources.config")
        .joinpath("default.toml.template")
        .read_text(encoding="utf-8")
    )
    parsed = tomllib.loads(template_text)
    required = _required_field_paths(Config)

    def _has(path: str) -> bool:
        parts = path.split(".")
        node = parsed
        for p in parts:
            if not isinstance(node, dict) or p not in node:
                return False
            node = node[p]
        return True

    missing = [p for p in required if not _has(p)]
    assert not missing, f"default.toml.template missing required field(s): {missing}"
```

### Fake questionary for tests

```python
# tests/cli/test_init_wizard.py
from dataclasses import dataclass

@dataclass
class _ScriptedPrompt:
    answer: object
    def unsafe_ask(self):
        return self.answer

class FakeQuestionary:
    def __init__(self, answers: list):
        self._answers = iter(answers)
    def text(self, *a, **kw): return _ScriptedPrompt(next(self._answers))
    def select(self, *a, **kw): return _ScriptedPrompt(next(self._answers))
    def confirm(self, *a, **kw): return _ScriptedPrompt(next(self._answers))

def test_wizard_happy_path(tmp_state_dir, fake_onedrive, monkeypatch):
    answers = [
        "myorg", "MyProject", "test@example.com",   # ADO
        "Yes", "C:/Users/test/.claude/projects",     # Claude enabled + path
        "Yes", "C:/Users/test/.copilot/session-state",  # Copilot
        "${OneDriveCommercial}/work-journal", True,  # journal dir + create-it-confirm
        "UTC", "17:30", 7,                            # tz, schedule, catchup
        True,                                         # final "Proceed?"
    ]
    # ... monkeypatch questionary, monkeypatch _probe_ado to no-op, run cmd_init
```

### Files to add/modify

| Path | Action | Role |
|------|--------|------|
| `src/work_journal/cli/init.py` | ADD | Wizard entry point `cmd_init(run_id, *, write_default, reconfigure)`; all `_prompt_*` helpers; `_render_toml`; `_write_config_atomic`. |
| `src/work_journal/cli/__init__.py` | MODIFY | Add `init` subparser with `--write-default` (action=store_true) and `--reconfigure` (action=store_true); dispatch arm imports `cli.init.cmd_init`. |
| `src/work_journal/resources/config/__init__.py` | ADD | Empty file — required for `importlib.resources.files("work_journal.resources.config")` to work. |
| `src/work_journal/resources/config/default.toml.template` | ADD | D-12: every required field with placeholder value + `# <description>` comment above each. |
| `pyproject.toml` | MODIFY | Append `"questionary>=2.1,<3.0",` to `[project.dependencies]`. |
| `tests/cli/test_init_wizard.py` | ADD | Unit + integration tests; uses `FakeQuestionary`. |
| `tests/cli/test_init_template_schema_parity.py` | ADD | D-13 drift gate. |

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| Hand-rolled `input()` + validation loops | `questionary` widgets with `validate=` callback | Stable since ~2022 | Less code, better UX, cleaner test seams. |
| `tomli_w` for write-out | Hand-render strings (Phase 6 D-13 precedent) | Phase 6 2026-05 | Avoids new dep for tiny + flat configs. |
| `appdirs` for APPDATA | `platformdirs(appauthor=False)` | Adopted Phase 1 | `appdirs` unmaintained since 2020. |
| Sync `prompt_toolkit` directly | `questionary` wrapping `prompt_toolkit` | n/a — never used `prompt_toolkit` directly | questionary IS the wrapper. |

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | The `[current: X]` annotation idiom in the prompt label cleanly co-exists with questionary's own colorization (no clash). | Pattern 4 | Minor — text label rendering is questionary's least opinionated surface; if there's a clash, just drop the brackets. |
| A2 | `prompt_toolkit` will detect a non-TTY environment (pytest) gracefully and not hang, AS LONG AS tests monkeypatch out the real questionary. | Pitfall 2 | LOW — explicitly mitigated by the monkeypatch-the-module approach; we never let real questionary touch a non-TTY. |
| A3 | The ADO `connectionData` probe in `bootstrap.py:55-67` is the canonical and complete shape; no per-project field needs to be probed separately at wizard time. | Pattern 2 | LOW — bootstrap probes only `connectionData` (org-level), not project existence. If wizard wants project-existence proof it'd need an extra probe (`GET /{org}/_apis/projects/{project}?api-version=7.1`). Currently not in scope per D-04 (only org-level probe). |
| A4 | `tzlocal.get_localzone_name()` returns a valid IANA string on Windows without further normalization. | D-08 | LOW — already verified working in Phase 4 (see STATE.md `fetch-tz-flag` task). |

## Open Questions

1. **Should the wizard probe ADO project existence (not just org)?**
   - What we know: D-04 says probe org via `connectionData`. INIT-03 just says "ADO probe succeeds with current `az` token." Strictly satisfied by org-level probe.
   - What's unclear: Whether a typo in `project` name should be caught at wizard time or first daily run.
   - Recommendation: Stick to org-only probe per D-04. Document in remediation message: "project name is not probed; verify in https://dev.azure.com/{org}/{project}." If users hit "project not found" on first run, planner can add the second probe in a follow-up.

2. **Should `--reconfigure` ALSO support `--write-default` (override the user's edits with a fresh template)?**
   - What we know: D-12 says `--write-default` writes a commented template. D-09 says `--reconfigure` walks the wizard with pre-fill.
   - What's unclear: Composition of the two flags.
   - Recommendation: Treat as mutually exclusive (`argparse` `add_mutually_exclusive_group`). If user passes both, argparse rejects.

3. **What's the expected behavior when `--write-default` is run and a config already exists?**
   - What we know: D-12 doesn't say; INIT-05 just says "writes a commented template."
   - Recommendation: Refuse to overwrite without `--reconfigure` (mirrors INIT-06 non-destructive default). i.e., `--write-default` on existing config → "config exists, use `init --reconfigure --write-default` to overwrite." Planner can rule.

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| Python 3.12 | Runtime | ✓ | 3.12+ (per pyproject) | — |
| `az` CLI (Azure) | ADO probe (D-04) | Probed at runtime via `auth.get_token` | — | If missing: AuthExpired surfaces with "run `az login`" remediation; wizard aborts with clear message. |
| `questionary` | Wizard | ✗ (NEW dep — to add) | 2.1.1 | None — hard dep per D-01. |
| `prompt_toolkit` | Transitive of questionary | ✗ (auto-installed) | >=3.0.36 | None. |
| `tzlocal` | Default tz prompt | ✓ | >=5.2 | — |
| `platformdirs` | APPDATA resolution | ✓ | 4.9.6 | — |
| `httpx` | ADO probe | ✓ | 0.28.1 | — |

**Missing dependencies with no fallback:** `questionary` (new dep — planner adds to `pyproject.toml`).
**Missing dependencies with fallback:** None.

## Validation Architecture

### Test Framework
| Property | Value |
|----------|-------|
| Framework | `pytest>=8.0` (already in `[project.optional-dependencies].dev`) |
| Config file | `pyproject.toml` `[tool.pytest.ini_options]` (testpaths=`tests`, pythonpath=`src`) |
| Quick run command | `pytest tests/cli/test_init_wizard.py -x` |
| Full suite command | `pytest` (currently 331 tests passing per `STATE.md`) |

### Phase Requirements → Test Map

| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|--------------|
| INIT-01 | Linear prompt order; each step records into the dict | unit (FakeQuestionary scripted answers) | `pytest tests/cli/test_init_wizard.py::test_wizard_happy_path_writes_expected_toml -x` | ❌ Wave 0 |
| INIT-02 | `enabled = false` written when user answers "no" | unit | `pytest tests/cli/test_init_wizard.py::test_claude_disabled_omits_sessions_path -x` | ❌ Wave 0 |
| INIT-03 | Validator rejects bad ADO probe / bad tz / missing journal dir | unit (mock `_probe_ado` raises; pre-script the re-prompt answer) | `pytest tests/cli/test_init_wizard.py::test_ado_probe_failure_reprompts_then_aborts -x` and `::test_bad_timezone_reprompts` | ❌ Wave 0 |
| INIT-04 | Atomic write: temp file appears, then `os.replace`, never partial | integration (tmp APPDATA + assert no `.tmp` survives after success; assert sim'd crash leaves orig intact) | `pytest tests/cli/test_init_wizard.py::test_atomic_write_temp_then_replace -x` | ❌ Wave 0 |
| INIT-04 (round-trip) | Wizard output round-trips through `Config.load()` | E2E | `pytest tests/cli/test_init_wizard.py::test_wizard_output_loads_cleanly -x` | ❌ Wave 0 |
| INIT-05 | `--write-default` writes the template file verbatim to APPDATA | unit | `pytest tests/cli/test_init_wizard.py::test_write_default_emits_template -x` | ❌ Wave 0 |
| INIT-05 (drift gate / D-13) | Template covers every required pydantic field | unit | `pytest tests/cli/test_init_template_schema_parity.py -x` | ❌ Wave 0 |
| INIT-06 (no clobber) | Existing config + no `--reconfigure` → exit with hint | unit | `pytest tests/cli/test_init_wizard.py::test_existing_config_without_reconfigure_is_noop -x` | ❌ Wave 0 |
| INIT-06 (pre-fill) | `--reconfigure` shows `[current: X]` and `default=` is the current value | unit (assert label substring + that hit-enter returns current) | `pytest tests/cli/test_init_wizard.py::test_reconfigure_pre_fills_current_values -x` | ❌ Wave 0 |
| D-15 (Ctrl-C) | KeyboardInterrupt mid-wizard → "Aborted, no config written" + exit 1; no `.tmp` left | unit (FakeQuestionary raises KeyboardInterrupt on Nth prompt) | `pytest tests/cli/test_init_wizard.py::test_ctrl_c_aborts_cleanly -x` | ❌ Wave 0 |
| SC #1 (doctor green) | End-to-end: init → doctor exits 0 | E2E manual smoke (call cmd_init then cmd_doctor with seeded `OneDriveCommercial` + mocked ADO probe) | `pytest tests/cli/test_init_wizard.py::test_init_then_doctor_green -x` | ❌ Wave 0 |

### Sampling Rate
- **Per task commit:** `pytest tests/cli/test_init_wizard.py tests/cli/test_init_template_schema_parity.py -x`
- **Per wave merge:** `pytest` (full suite — currently 331 tests).
- **Phase gate:** Full suite green + manual smoke on Mihir's machine (wizard actually walked once, real `az` token, real `OneDriveCommercial`).

### Wave 0 Gaps
- [ ] `tests/cli/test_init_wizard.py` — covers INIT-01..06 + D-15
- [ ] `tests/cli/test_init_template_schema_parity.py` — covers D-13
- [ ] `FakeQuestionary` helper class (lives in `test_init_wizard.py` initially; promote to `tests/cli/_questionary_fake.py` if reused)
- [ ] No new framework install required (`pytest` already present)
- [ ] New conftest fixture: `mock_ado_probe` that monkeypatches `work_journal.cli.init._probe_ado` to a no-op (or to a parametrized raise) — keeps tests from hitting real ADO

## Project Constraints (from CLAUDE.md)

The following CLAUDE.md directives MUST be honored by the planner:

- **Python 3.12+ only** — wizard uses stdlib `tomllib` (3.11+), `zoneinfo` (3.9+), pathlib. No `tomli` polyfill.
- **Hatch build backend** — new files under `src/work_journal/` are auto-picked-up by `[tool.hatch.build.targets.wheel] packages = ["src/work_journal"]`. NO additional `[tool.hatch.build]` config needed for `resources/config/default.toml.template` (verify with `python -m build && unzip -l dist/*.whl | grep default.toml.template`).
- **Ruff for lint+format** — new module must pass `ruff check src/work_journal/cli/init.py` and `ruff format --check`.
- **pytest for tests** — new tests live under `tests/cli/`. Reuse `tmp_state_dir` and `fake_onedrive` from `conftest.py`.
- **No PowerShell for wizard runtime** — wizard is Python (matches CLAUDE.md "stronger MSAL / HTTP / JSONL ergonomics" rationale; user preference is Python > PowerShell for app logic).
- **No corp-policy violations** — wizard only writes to local APPDATA + reads user-supplied paths; no Graph data leaves the tenancy. ADO probe stays inside `dev.azure.com`.
- **GSD workflow enforcement** — all edits to `src/` happen through the GSD execute-phase pathway (planner's job, not researcher's).

## Sources

### Primary (HIGH confidence)
- **In-repo code (read in this session):**
  - `src/work_journal/config.py` — Phase 6 pydantic schema (the round-trip contract)
  - `src/work_journal/cli/doctor.py` — TOML hand-render pattern (`_format_effective_config`) and ADO probe call shape
  - `src/work_journal/cli/bootstrap.py` — canonical `ADO_PROBE_URL_TEMPLATE` (api-version `7.1-preview.1`)
  - `src/work_journal/cli/__init__.py` — argparse dispatch pattern
  - `src/work_journal/state/store.py` — atomic temp+`os.replace` pattern (lines 78-89)
  - `src/work_journal/journal/writer.py` — second atomic-write reference
  - `src/work_journal/exceptions.py` — `WorkJournalError`, `ConfigMissing`, `ConfigInvalid`, `MissingEnvVar`, `AuthExpired`
  - `src/work_journal/auth.py` — `auth.get_token`, `auth.ADO_RESOURCE`
  - `tests/conftest.py` — `tmp_state_dir`, `fake_onedrive`, `seed_config` fixtures
  - `tests/test_resources.py` — `importlib.resources` test pattern to mirror
  - `tests/cli/test_doctor_effective_config.py` — TOML-config test fixture pattern
- **PyPI JSON for `questionary`** (fetched 2026-05-18) — version 2.1.1, released 2025-08-28, requires Python >=3.9.
- **questionary docs** — `https://questionary.readthedocs.io/en/stable/pages/advanced.html` confirms `.ask()` swallows Ctrl-C and returns `None`; `.unsafe_ask()` raises `KeyboardInterrupt`. `[CITED]`
- **questionary docs** — `https://questionary.readthedocs.io/en/stable/pages/types.html` confirms `validate=callable` returning `bool | str` is the validator contract. `[CITED]`

### Secondary (MEDIUM confidence)
- Pydantic v2 introspection via `BaseModel.model_fields` — well-established API; `FieldInfo.is_required()` + `FieldInfo.annotation` are stable since 2.0.

### Tertiary (LOW confidence)
- None — all critical claims verified from in-repo code or upstream questionary docs.

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH — `questionary` 2.1.1 verified upstream; everything else is already a project dep.
- Architecture: HIGH — wizard composes existing primitives; no new patterns invented.
- Pitfalls: HIGH for #1 (Ctrl-C), #3 (ADO api-version), #4 (template-not-resolved), #5 (monkeypatching), #8 (TOML backslash) — all verified. MEDIUM for #2 (prompt_toolkit + pytest) — mitigation is to never let real questionary touch a test process.

**Research date:** 2026-05-18
**Valid until:** 2026-06-18 (30 days — questionary is stable, schema is locked, ADO probe URL is locked by Phase 1 history)
