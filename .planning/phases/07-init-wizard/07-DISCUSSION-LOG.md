# Phase 7: Init Wizard - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in CONTEXT.md — this log preserves the alternatives considered.

**Date:** 2026-05-18
**Phase:** 7-Init Wizard
**Areas discussed:** Prompt library + UX shell, Validation + auto-detect fallback UX, --reconfigure pre-fill UX, --write-default + atomic/abort semantics

---

## Prompt library + UX shell

### Q1: Which prompt approach for the wizard UI?

| Option | Description | Selected |
|--------|-------------|----------|
| stdlib input() only | Zero new deps. Hand-roll loops; ~5–10 lines per prompt. | |
| questionary | `prompt_toolkit` under the hood. Arrow-key select, auto re-prompt loops, default rendering. Adds 2 deps. | ✓ |
| rich.prompt | `rich.prompt.Prompt`/`Confirm`. Built-in re-prompt; no arrow-key select. Lighter than questionary. | |

**User's choice:** questionary

### Q2: questionary widget mix?

| Option | Description | Selected |
|--------|-------------|----------|
| Mixed: select for booleans, text for the rest | `select` for y/n enables; `text` for ADO org/email/paths/tz/time. | ✓ |
| Text-only (no arrow-key widgets) | Avoid TTY edge cases on Windows Terminal / VS Code terminal / piped stdin. | |
| Heavy select — minimize free-typing | `select` for finite sets too (tz, schedule time, catchup days). | |

**User's choice:** Mixed: select for booleans, text for the rest

### Q3: Visual styling?

| Option | Description | Selected |
|--------|-------------|----------|
| Use questionary defaults | Cyan question marks, green checkmarks, grey defaults. | ✓ |
| Custom minimal style | Define a small `Style` object so we don't drift with upstream defaults. | |
| No styling (plain text) | Strip colors entirely; matters if output ever gets captured. | |

**User's choice:** Use questionary defaults

---

## Validation + auto-detect fallback UX

### Q1: ADO probe failure during wizard?

| Option | Description | Selected |
|--------|-------------|----------|
| Re-prompt loop — fail until probe succeeds | Print remediation naming `az login`; stay in wizard. | ✓ |
| Warn + offer to defer to `doctor` | Allow finishing offline. | |
| Hard-fail — exit, no retry inside wizard | Wizard exits non-zero; user re-runs after fixing `az`. | |

**User's choice:** Re-prompt loop — fail until probe succeeds
**Notes:** Captured a cap of 3 retries before suggesting external `az login` fix to avoid infinite loops.

### Q2: `journal.output_dir` default form?

| Option | Description | Selected |
|--------|-------------|----------|
| Default the `${OneDriveCommercial}/work-journal` template | Write the literal template string; runtime loader expands per D-04. | ✓ |
| Resolve and write absolute path | Removes indirection at the cost of portability. | |
| Always prompt, no default | User types or pastes. | |

**User's choice:** Default the `${OneDriveCommercial}/work-journal` template

### Q3: Missing journal dir?

| Option | Description | Selected |
|--------|-------------|----------|
| Offer to create (default yes) | `mkdir -p` after `(Y/n)` prompt. | ✓ |
| Auto-create silently | No prompt. | |
| Require pre-existing dir | Re-prompt and let the user create externally. | |

**User's choice:** Offer to create (default yes)

### Q4: Claude/Copilot enable + path auto-detect?

| Option | Description | Selected |
|--------|-------------|----------|
| Smart per-source: probe well-known paths | Default `enabled=Y/N` based on path existence. | |
| Always ask y/n, auto-default only the path | y/n first, then path with well-known default. | ✓ |
| No auto-detection — always ask explicitly | Plain prompts, max keystrokes. | |

**User's choice:** Always ask y/n, auto-default only the path

---

## --reconfigure pre-fill UX

### Q1: How are existing values shown?

| Option | Description | Selected |
|--------|-------------|----------|
| [current: X] — enter keeps, type replaces | Unix-prompt convention; works cleanly with questionary `default=`. | ✓ |
| Pre-fill input buffer (editable) | Form-field style; some users find this disorienting. | |
| Print config first, prompt fresh | No per-field defaults; user references printout. | |

**User's choice:** [current: X] — enter keeps, type replaces

### Q2: Per-source enable y/n on reconfigure?

| Option | Description | Selected |
|--------|-------------|----------|
| Re-ask y/n; flip writes enabled=false, keep old path in file | Minimal diff; old path stays inert per Phase 6 D-05. | ✓ |
| Re-ask y/n; flip prompts to also strip path | Same but with an additional cleanup prompt. | |
| Skip y/n on reconfigure — only re-prompt paths | Less friction for "paths moved" case. | |

**User's choice:** Re-ask y/n; flip writes enabled=false, keep old path in file

### Q3: Validate kept-as-is values on reconfigure?

| Option | Description | Selected |
|--------|-------------|----------|
| Always validate every field | Catches drift since last init. | ✓ |
| Validate only changed fields | Faster but stale values surface only via `doctor`. | |
| Always validate high-risk fields only | Paths + ADO; skip trivial typed fields. | |

**User's choice:** Always validate every field

---

## --write-default + atomic/abort semantics

### Q1: `--write-default` template source?

| Option | Description | Selected |
|--------|-------------|----------|
| Static file in importlib.resources | Human-edited, version-controlled. | |
| Generated from pydantic schema at runtime | Auto-sync; awkward to read. | |
| Static file + drift-guard unit test | Static template + CI test asserting schema parity. | ✓ |

**User's choice:** Claude picked — "Static file + drift-guard unit test". User responded "you pick".

### Q2: Atomic write + Ctrl-C / abort behavior?

| Option | Description | Selected |
|--------|-------------|----------|
| Discard on abort; single atomic write at end | All-in-memory accumulation, temp+replace once. Stale `.tmp` cleaned at start. | ✓ |
| Discard by default; offer draft save | Adds resume code path. | |
| Incremental section writes | Survives crashes; adds complexity. | |

**User's choice:** Claude picked — "Discard on abort; single atomic write at end". User responded "you pick".

---

## Claude's Discretion

- Exact order of source-enable prompts (keep INIT-01 stated order unless awkward).
- Whether to print a final "Here's what will be written" TOML-shaped summary + `Proceed? (Y/n)` confirm before the actual write. (Recommended in CONTEXT.md.)
- Where to source the well-known sessions-path defaults (`Path.home()` vs an existing helper).
- ADO probe retry cap value (3 is the current pick).
- Whether to add a `--non-interactive` flag for CI — defer unless the planner discovers a test ergonomics need.

## Deferred Ideas

- v1→v2 migration on first wizard run — explicitly Phase 9's job.
- `--non-interactive` flag for CI.
- Fuzzy-match similar IANA timezone names on parse failure.
- `work-journal config show` / `config path` subcommand (deferred from Phase 6, still deferred).
- Interactive editing of an existing config.toml without re-walking the wizard.
