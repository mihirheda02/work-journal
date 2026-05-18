# Phase 6: Wheel & Portable Config Foundation - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in CONTEXT.md — this log preserves the alternatives considered.

**Date:** 2026-05-18
**Phase:** 6-wheel-portable-config-foundation
**Areas discussed:** Cutover for existing v1 install, journal.output_dir representation, PowerShell template packaging, Per-source disable contract

---

## Cutover for existing v1 install

| Option | Description | Selected |
|--------|-------------|----------|
| Hard-require config.toml | Phase 6 ships with no env-var fallback. Mihir hand-writes `%APPDATA%/work-journal/config.toml` before next daily run; `ConfigMissing` until he does. | ✓ |
| Env-var fallback shim | Keep `WORK_JOURNAL_ADO_ORG` + `.env` reading as a transitional shim until Phase 9's migrator ships. | |

**User's choice:** Hand-write one.
**Notes:** Avoids dual-source validator surface and a shim that Phase 9 would rip out anyway. Cutover-clean approach.

---

## journal.output_dir representation

| Option | Description | Selected |
|--------|-------------|----------|
| Env-var template only | Always `${OneDriveCommercial}/work-journal`-style; loader expands. | |
| Resolved absolute path only | Init wizard expands at write time; config holds raw path. | |
| Accept both | Loader detects `${VAR}` and expands (with `MissingEnvVar(var_name)` if unresolved); otherwise treats as absolute path. | ✓ |

**User's choice:** Accept both.
**Notes:** Flexibility for hand-written configs (template form is portable across machines) plus survivability when the env var disappears (`MissingEnvVar` is named, not generic).

---

## PowerShell template packaging

| Option | Description | Selected |
|--------|-------------|----------|
| `importlib.resources` from inside the package | Move `*.ps1.template` into `src/work_journal/resources/scripts/`; load via `importlib.resources.files(...)`; render at install-schedule time to `%LOCALAPPDATA%/work-journal/scripts/`. | ✓ |
| Inline as Python string constants | Template content lives in `work_journal/scheduler/templates.py` as string constants. No `importlib.resources` plumbing. | |
| Keep at `scripts/` as wheel data_files | Ship outside the package via wheel `data_files`; discover via `sys.prefix`. | |

**User's choice:** Package as importlib.resources (recommended).
**Notes:** Canonical PKG-03 answer. Hatch picks up the package data automatically once moved under `src/work_journal/`. Phase 8's `install-schedule` will use the same loader pattern.

---

## Per-source disable contract

| Option | Description | Selected |
|--------|-------------|----------|
| Explicit `enabled: bool` required | Each toggleable section requires the flag. `[ado]` has no flag (always-on). `enabled = true` + missing path → `ConfigInvalid`. | ✓ |
| Implicit from section presence | Absent `[claude]` = disabled; present = enabled. | |
| Hybrid (default-true when present) | `enabled` field optional, defaults to true when section present. | |

**User's choice:** Explicit `enabled: bool` (Claude's recommendation, confirmed).
**Notes:** Matches Phase 7 SC #3 ("the resulting config sets `claude.enabled = false`"). Simplifies Phase 9 migration to a one-liner (probe path → write `enabled = path_exists`). Hand-edit toggle is one boolean flip, not section surgery. ADO stays asymmetric (no `enabled`) to mirror its load-bearing role.

---

## Claude's Discretion

- Exact pydantic model layout (single BaseModel vs nested submodels) — recommended nested for cleaner pydantic v2 validation error paths.
- Default field values: `catchup.window_days = 7`, `schedule.daily_time = "17:30"`, `journal.timezone` defaults to `tzlocal.get_localzone()` IANA name if absent.
- Whether to expose `work-journal config show` / `config path` subcommands — deferred (doctor already prints effective config).
- Exact wheel-install integration test mechanism — planner picks lowest-moving-parts approach.

## Deferred Ideas

- `hatch-vcs` git-tag-driven versioning (D-09 trade-off; release flow change out of scope for v2.0).
- `work-journal config show` / `config path` subcommands.
- Env-var fallback shim for the v1 cutover (explicitly rejected per D-01).
