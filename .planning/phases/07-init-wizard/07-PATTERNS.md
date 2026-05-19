# Phase 7: Init Wizard - Pattern Map

**Mapped:** 2026-05-18
**Files analyzed:** 7 (5 source + 2 test)
**Analogs found:** 7 / 7

## File Classification

| New/Modified File | Role | Data Flow | Closest Analog | Match Quality |
|-------------------|------|-----------|----------------|---------------|
| `src/work_journal/cli/init.py` | CLI subcommand (interactive wizard) | request-response (stdin/stdout + file write) | `src/work_journal/cli/bootstrap.py` (interactive probe + state write) + `src/work_journal/cli/doctor.py` (TOML hand-render + per-field validation) | exact (composite) |
| `src/work_journal/cli/__init__.py` | CLI dispatch (modify) | event-driven (argparse routing) | self — existing subparser registrations for `doctor`, `fetch`, `dry-run` | exact |
| `src/work_journal/resources/config/__init__.py` | package marker | n/a | `src/work_journal/resources/scripts/__init__.py` (empty marker for importlib.resources) | exact |
| `src/work_journal/resources/config/default.toml.template` | static resource template | file-I/O (read via importlib.resources, write verbatim) | `src/work_journal/resources/scripts/run-daily.ps1.template` (placeholder-bearing template loaded by importlib.resources) | exact |
| `pyproject.toml` | config (modify) | n/a | self — existing `[project.dependencies]` entries | exact |
| `tests/cli/test_init_wizard.py` | test (unit + integration) | request-response | `tests/cli/test_doctor_effective_config.py` (config-driven CLI test with monkeypatched tmp_state_dir) | exact |
| `tests/cli/test_init_template_schema_parity.py` | test (schema drift gate) | transform (pydantic introspection) | `tests/test_resources.py` (importlib.resources test pattern) | role-match |

## Pattern Assignments

### `src/work_journal/cli/init.py` (CLI subcommand, request-response)

**Primary analog:** `src/work_journal/cli/bootstrap.py`
**Secondary analog:** `src/work_journal/cli/doctor.py`

**Module docstring pattern** (`bootstrap.py:1-10`):
```python
"""`work-journal bootstrap`: validate az session + cache Notes-to-Self chatId.

Implements CLI-01. We don't run an OAuth flow ...
"""
from __future__ import annotations

import httpx

from work_journal import auth, state
from work_journal.config import Config
from work_journal.obs import get_logger

log = get_logger(__name__)
```
Apply: docstring states the CLI command + which requirement (INIT-01..06), `from __future__ import annotations`, `log = get_logger(__name__)`.

**ADO probe constants** (`bootstrap.py:22-24` / re-used `doctor.py:40-43`):
```python
ADO_PROBE_URL_TEMPLATE = "https://dev.azure.com/{org}/_apis/connectionData?api-version=7.1-preview.1"
PROBE_TIMEOUT_SEC = 15.0
```
**Wizard MUST import these (not redefine).** Research §Pitfall 3: api-version `7.1-preview.1` is load-bearing for strict tenants. Import from `work_journal.cli.bootstrap`.

**ADO probe call shape** (`bootstrap.py:43-68`):
```python
ado_token = auth.get_token(auth.ADO_RESOURCE)
ado_url = ADO_PROBE_URL_TEMPLATE.format(org=cfg.ado.org)
r = httpx.get(
    ado_url,
    headers={"Authorization": f"Bearer {ado_token}"},
    timeout=PROBE_TIMEOUT_SEC,
)
r.raise_for_status()
```
Wizard's `_probe_ado(org)` mirrors this exactly; wraps with retry loop (cap 3 per D-04).

**TOML hand-render pattern** (`doctor.py:164-208` — the canonical pattern per Phase 6 D-13):
```python
def _format_effective_config(cfg: Config) -> str:
    def _q(p) -> str:
        # Quote a path / string for TOML output; forward-slash for readability on Windows.
        return '"' + str(p).replace("\\", "/") + '"'

    def _b(v: bool) -> str:
        return "true" if v else "false"

    lines: list[str] = []
    lines.append(f"schema_version = {cfg.schema_version}")
    lines.append("")
    lines.append("[ado]")
    lines.append(f"org = {_q(cfg.ado.org)}")
    lines.append(f"project = {_q(cfg.ado.project)}")
    lines.append(f"user_email = {_q(cfg.ado.user_email)}")
    lines.append("")
    lines.append("[claude]")
    lines.append(f"enabled = {_b(cfg.claude.enabled)}")
    if cfg.claude.sessions_path is not None:
        lines.append(f"sessions_path = {_q(cfg.claude.sessions_path)}")
    # ... copilot, journal, schedule, catchup ...
    return "\n".join(lines)
```
**Wizard's `_render_toml(answers: dict)` lifts this verbatim**, including the `_q` (forward-slash normalization for Windows backslash — Pitfall 8) and `_b` helpers. Difference: wizard renders from a `dict` rather than a `Config`; the `${OneDriveCommercial}/work-journal` literal template string MUST be emitted unresolved (Pitfall 4).

**Top-level exception handling** (`bootstrap.py:27-32` — NO local try/except for WorkJournalError subclasses):
```python
def cmd_bootstrap(run_id: str) -> int:
    # Plan 06-04: no local try/except for ConfigMissing/ConfigInvalid/MissingEnvVar.
    # Let them propagate to cli/__init__.py:231-235 (WorkJournalError branch)
    # so the failure-notify ladder fires.
    cfg = Config.load()
```
Wizard's `cmd_init`: let `ConfigInvalid`/`MissingEnvVar` from the final `Config.load(path=tmp)` gate propagate. The ONE local handler is for `KeyboardInterrupt` (D-15):
```python
try:
    # ... whole wizard walk ...
except KeyboardInterrupt:
    print("Aborted, no config written", file=sys.stderr)
    return 1
```

---

### `src/work_journal/cli/init.py` — atomic write helper (D-14, D-16)

**Analog:** `src/work_journal/state/store.py` (lines 78-89)

**Atomic temp+os.replace pattern** (`state/store.py:78-89`):
```python
def save(state: RunState, path: Path | None = None) -> None:
    """Atomically persist state. Same temp+os.replace pattern as journal writer (STATE-08)."""
    target = path if path is not None else default_state_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f"{STATE_FILENAME}.tmp.{os.getpid()}")
    payload = state.model_dump_json(indent=2)
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(payload)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, target)
```
Wizard's `_write_config_atomic(rendered_toml: str)` mirrors this exactly. Differences per D-16 + Research §Pattern 3:
1. Pre-write `mkdir(parents=True, exist_ok=True)` on `default_config_path().parent` (silent, no prompt)
2. Pre-write `glob("config.toml.tmp.*")` and unlink any stale tmp from a prior aborted run
3. After fsync, INSERT a `Config.load(path=tmp)` gate BEFORE `os.replace` — this is the wizard-specific addition (final pydantic validation against the temp file)

**Reference variant** (`journal/writer.py:119-127`) — second proof of the same pattern:
```python
tmp = month_md.with_name(f"{month_md.name}.tmp.{os.getpid()}")
# UTF-8 NO BOM (encoding="utf-8" - never the BOM-emitting variant), LF endings (newline="\n")
with open(tmp, "w", encoding="utf-8", newline="\n") as f:
    f.write(new_content)
    f.flush()
    os.fsync(f.fileno())
# os.replace is atomic ON SAME VOLUME - tmp must be sibling, not in %TEMP%
os.replace(tmp, month_md)
```
Note the `newline="\n"` (force LF) and `encoding="utf-8"` (no BOM) — same flags for `config.toml`.

---

### `src/work_journal/cli/init.py` — APPDATA path resolution

**Analog:** `src/work_journal/config.py:32-40` (`default_config_path()`)

```python
def default_config_path() -> Path:
    """Return %APPDATA%/work-journal/config.toml (Roaming AppData — D-03).

    `appauthor=False` suppresses platformdirs' Windows default of doubling
    the directory (`<appname>/<appname>`).
    """
    return Path(platformdirs.user_config_dir("work-journal", appauthor=False)) / CONFIG_FILENAME
```
**Wizard MUST import `default_config_path` from `work_journal.config` — do not call `platformdirs` directly** (Research §Anti-Patterns: defeats `tmp_state_dir` fixture monkeypatching).

---

### `src/work_journal/cli/init.py` — template-as-resource loading (D-12)

**Analog:** importlib.resources usage already established for PS templates. Pattern:
```python
import importlib.resources

template_text = (
    importlib.resources.files("work_journal.resources.config")
    .joinpath("default.toml.template")
    .read_text(encoding="utf-8")
)
```
Required: `src/work_journal/resources/config/__init__.py` empty marker file (mirrors `src/work_journal/resources/scripts/__init__.py`).

---

### `src/work_journal/cli/init.py` — questionary prompt helpers (NEW pattern, per Research)

**No in-repo analog** — `questionary` is a new dep. Follow Research §Pattern 1 verbatim. Key rules from Research:
- `import questionary` (module-level), NOT `from questionary import text` — preserves test monkeypatchability (Pitfall 5)
- ALWAYS use `.unsafe_ask()`, NEVER `.ask()` (Pitfall 1 — `.ask()` silently swallows Ctrl-C)
- `[current: X]` annotation goes in the prompt LABEL; `default=current` is the actual default value (D-09 + Research Pattern 4)

```python
def _prompt_ado_org(current: str | None = None) -> str:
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

    return questionary.text(label, default=current or "", validate=_validate).unsafe_ask().strip()
```

---

### `src/work_journal/cli/__init__.py` (modify — argparse dispatch)

**Analog:** self. Mirror the existing `doctor` subparser block (`cli/__init__.py:45-58`):
```python
d = sub.add_parser(
    "doctor",
    help="Health report: token cache, OneDrive, Copilot CLI, state, last-run age",
)
d.add_argument(
    "--test-notify",
    action="store_true",
    help="Fire a test Teams Notes-to-Self message via the notify ladder",
)
```
New `init` block (per Research Open Q 2 recommendation — mutually exclusive flags):
```python
i = sub.add_parser("init", help="Interactive wizard for config.toml (INIT-01..06)")
grp = i.add_mutually_exclusive_group()
grp.add_argument("--write-default", action="store_true",
                 help="Write commented template to %APPDATA%/work-journal/config.toml")
grp.add_argument("--reconfigure", action="store_true",
                 help="Re-walk wizard with current values pre-filled")
```

**Dispatch arm** (mirror `cli/__init__.py:179-186`):
```python
if args.cmd == "doctor":
    from work_journal.cli.doctor import cmd_doctor
    return cmd_doctor(run_id=run_id, test_notify=args.test_notify, as_json=args.json)
```
New arm:
```python
if args.cmd == "init":
    from work_journal.cli.init import cmd_init
    return cmd_init(run_id=run_id, write_default=args.write_default, reconfigure=args.reconfigure)
```

**Add `"init"` to `INTERACTIVE_SUBCOMMANDS`** (`cli/__init__.py:23`) — wizard prompts on stdin, so logging should follow interactive mode:
```python
INTERACTIVE_SUBCOMMANDS = frozenset({"bootstrap", "doctor", "init"})
```

---

### `src/work_journal/resources/config/__init__.py` (new — empty marker)

**Analog:** none needed beyond an empty file. Mirrors `src/work_journal/resources/scripts/__init__.py`. Required by `importlib.resources.files("work_journal.resources.config")`.

---

### `src/work_journal/resources/config/default.toml.template` (new)

**Analog:** `src/work_journal/resources/scripts/run-daily.ps1.template` (placeholder-bearing static resource, lines 1-30):
```
# scripts\run-daily.ps1 -- Daily-run Task Scheduler wrapper (rendered from .template by install.ps1).
#
# D-03 (05-CONTEXT.md): ...
$repoRoot = '{{REPO_ROOT}}'
$copilotDir = '{{COPILOT_DIR}}'
```
Pattern: leading `#` comment block explaining purpose + placeholder-typed body. For `default.toml.template`, the "placeholders" are user-edit-me values (`org = "your-ado-org"`); no runtime substitution — the user edits this file by hand after `--write-default` writes it verbatim. Each field has a `# <description>` comment immediately above it.

Source the field list + types from `config.py:43-120`:
- `schema_version = 1`
- `[ado]`: `org`, `project`, `user_email` (all `str`, `min_length=1`)
- `[claude]`: `enabled: bool`, `sessions_path: Path | None`
- `[copilot]`: same as claude
- `[journal]`: `output_dir: str` (with `${OneDriveCommercial}` template default), `timezone: str | None`
- `[schedule]`: `daily_time = "17:30"` (default)
- `[catchup]`: `window_days = 7` (default)

---

### `tests/cli/test_init_wizard.py` (new — test)

**Analog:** `tests/cli/test_doctor_effective_config.py`

**Fixture/setup pattern** (`test_doctor_effective_config.py:31-80`):
```python
_FULL_CONFIG_TEMPLATE = """\
schema_version = 1

[ado]
org = "myorg"
...
"""

def _write_config(tmp_state_dir: Path, *, output_dir=None, claude_enabled=False, ...) -> Path:
    if output_dir is None:
        output_dir = tmp_state_dir / "OneDrive_Commercial" / "work-journal"
        output_dir.mkdir(parents=True, exist_ok=True)
    config_path = tmp_state_dir / "config" / "config.toml"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    text = _FULL_CONFIG_TEMPLATE.format(...)
    config_path.write_text(text, encoding="utf-8")
    return config_path
```
Apply: similar helper for `--reconfigure` tests (pre-seed an existing `config.toml`).

**Reused conftest fixtures** (from `tests/conftest.py`):
- `tmp_state_dir` (lines 11-28) — monkeypatches `platformdirs.user_data_dir` / `user_log_dir` / `user_config_dir` to `tmp_path` subdirs. **Use this for every wizard test.**
- `fake_onedrive` (lines 88-94) — sets `OneDriveCommercial` env var to a tmp dir. **Required** when wizard renders `${OneDriveCommercial}/...` then runs `Config.load()` gate (Pitfall 6).

**`FakeQuestionary` test helper** (NEW — per Research §Code Examples):
```python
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
```
Inject via `monkeypatch.setattr("work_journal.cli.init.questionary", FakeQuestionary(answers))`.

**Mock ADO probe** — monkeypatch `work_journal.cli.init._probe_ado` to no-op (or to raise `httpx.HTTPError` for failure-path tests). Keeps tests off the network.

---

### `tests/cli/test_init_template_schema_parity.py` (new — D-13 drift gate)

**Analog:** `tests/test_resources.py` (importlib.resources test pattern, role-match only).
**Primary source:** Research §Code Examples §"Pydantic v2 schema introspection for D-13 drift test" — lift verbatim. Walks `Config.model_fields` recursively, skips post-load resolved fields (`journal_output_dir_resolved`, `local_tz`), and asserts every required field appears in the parsed template TOML.

## Shared Patterns

### Pattern A: APPDATA path resolution
**Source:** `config.py:32-40` (`default_config_path()`)
**Apply to:** `cli/init.py` (config write target), `tests/cli/test_init_wizard.py` (verify written path)
```python
from work_journal.config import default_config_path
target = default_config_path()  # honors tmp_state_dir monkeypatching
```

### Pattern B: Atomic temp + os.replace
**Source:** `state/store.py:78-89` (canonical), `journal/writer.py:119-127` (second proof)
**Apply to:** `cli/init.py._write_config_atomic`
```python
tmp = target.with_name(f"{target.name}.tmp.{os.getpid()}")
with open(tmp, "w", encoding="utf-8", newline="\n") as f:
    f.write(payload)
    f.flush()
    os.fsync(f.fileno())
os.replace(tmp, target)
```

### Pattern C: TOML hand-render (no `tomli_w` dep)
**Source:** `cli/doctor.py:164-208` (`_format_effective_config`)
**Apply to:** `cli/init.py._render_toml`
- `_q(v)`: forward-slash conversion for Windows paths (Pitfall 8)
- `_b(v)`: lowercase `true`/`false`
- Omit `sessions_path` when `enabled = false` (D-07 + Phase 6 D-05)
- Emit `output_dir` as the literal template string (Pitfall 4 — never the resolved path)

### Pattern D: ADO probe (URL + timeout + auth)
**Source:** `cli/bootstrap.py:23-24, 43-68` (canonical) — same constants reused in `cli/doctor.py:40-43`
**Apply to:** `cli/init.py._probe_ado`
```python
from work_journal.cli.bootstrap import ADO_PROBE_URL_TEMPLATE, PROBE_TIMEOUT_SEC
from work_journal import auth

token = auth.get_token(auth.ADO_RESOURCE)
r = httpx.get(ADO_PROBE_URL_TEMPLATE.format(org=org),
              headers={"Authorization": f"Bearer {token}"},
              timeout=PROBE_TIMEOUT_SEC)
r.raise_for_status()
```
**Import, do not redefine** (Pitfall 3).

### Pattern E: CLI top-level exception contract
**Source:** `cli/bootstrap.py:27-32` (docstring + Plan 06-04 comment) + `cli/__init__.py:219-244` (the central handler)
**Apply to:** `cli/init.py.cmd_init`
- Do NOT wrap `Config.load(path=tmp)` in try/except — let `ConfigInvalid` / `MissingEnvVar` propagate to the central `WorkJournalError` handler so the notify ladder fires
- DO wrap the prompt-walk in `try: ... except KeyboardInterrupt: print("Aborted, no config written", file=sys.stderr); return 1` (D-15)

### Pattern F: Lazy import for test monkeypatchability
**Source:** `config.py:204-207` (lazy `import tzlocal`)
```python
if not tz_name:
    import tzlocal
    local_tz = tzlocal.get_localzone()
```
**Apply to:** `cli/init.py` — keep `import questionary` at module top (so tests can `monkeypatch.setattr("work_journal.cli.init.questionary", FakeQuestionary)`) BUT do NOT do `from questionary import text` (Pitfall 5).

### Pattern G: Test fixture composition
**Source:** `tests/conftest.py:11-28` (`tmp_state_dir`), `tests/conftest.py:88-94` (`fake_onedrive`)
**Apply to:** every wizard test
- `tmp_state_dir` for APPDATA isolation (always)
- `fake_onedrive` whenever the wizard run renders a `${OneDriveCommercial}/...` value and runs the `Config.load()` gate (most happy-path tests)

## No Analog Found

| File | Role | Data Flow | Reason |
|------|------|-----------|--------|
| (none) | — | — | All seven files map cleanly. `questionary` is a new library, but the *usage pattern* (lazy-imported module + scripted-fake test pattern) is well-defined in Research §Pattern 1 + §Pitfall 5. |

## Metadata

**Analog search scope:** `src/work_journal/cli/`, `src/work_journal/state/`, `src/work_journal/journal/`, `src/work_journal/resources/`, `tests/cli/`, `tests/conftest.py`
**Files scanned:** ~12 (cli/__init__.py, cli/bootstrap.py, cli/doctor.py, config.py, exceptions.py, state/store.py, journal/writer.py, resources/scripts/run-daily.ps1.template, conftest.py, test_doctor_effective_config.py, listings of resources/ and tests/cli/)
**Pattern extraction date:** 2026-05-18
