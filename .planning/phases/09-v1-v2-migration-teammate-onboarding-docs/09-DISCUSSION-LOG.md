# Phase 9: v1→v2 Migration + Teammate Onboarding Docs - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in CONTEXT.md — this log preserves the alternatives considered.

**Date:** 2026-05-19
**Phase:** 09-v1-v2-migration-teammate-onboarding-docs
**Areas discussed:** onboard.ps1 + wheel distribution, README rewrite scope & tone
**Areas deferred to Claude's discretion:** Migration trigger surface, Inference & missing-field fallback, Mihir's dev-install cutover

---

## Area selection

| Option | Description | Selected |
|--------|-------------|----------|
| Migration trigger + Mihir's cutover | Which subcommands fire v1-detect→migrate, plus pip-uninstall-vs-shadow sequence | |
| Inference & missing-field fallback | How to fill ado.project / user_email / source paths / schedule time without re-asking | |
| onboard.ps1 + wheel distribution | Where teammates get the wheel and orchestrator | ✓ |
| README rewrite scope & tone | Rewrite vs add-section vs split; teammate vs Mihir tone | ✓ |

**User's choice:** "onboard.ps1 + wheel distribution, README rewrite scope & tone"

---

## onboard.ps1 + wheel distribution

### Q1: How does a teammate get the wheel and onboard.ps1?

| Option | Description | Selected |
|--------|-------------|----------|
| GitHub Release with wheel + onboard.ps1 attached | Mihir publishes a release with both files; teammate downloads from release page or via `gh release download`. No git clone needed. | ✓ |
| Repo clone — onboard.ps1 in scripts/ | Teammate `git clone`s; onboard.ps1 in repo's `scripts/`. Simpler to author; teammates carry full repo. | |
| Shared OneDrive / manual file drop | Mihir drops files in shared folder, sends link. No version control. | |

**User's choice:** "GitHub Release with wheel + onboard.ps1 attached"

---

### Q2: How does the wheel get into a GitHub Release — manual, CI on tag, or local release script?

| Option | Description | Selected |
|--------|-------------|----------|
| Manual release — Mihir runs build + gh release create | `python -m build` + `gh release create vX.Y.Z dist/*.whl scripts/onboard.ps1` by hand. Lowest infra cost. | ✓ |
| GitHub Actions on tag push | `.github/workflows/release.yml` triggers on tag push, attaches wheel + onboard.ps1. Mihir just pushes a tag. | |
| Local release script (scripts/release.ps1) | One-command local release wrapper. Still manual, but one command. No CI. | |

**User's choice:** "Manual release — Mihir runs build + gh release create"

---

### Q3: How does the teammate invoke onboard.ps1 — same-dir glob, self-fetching, or gh CLI?

| Option | Description | Selected |
|--------|-------------|----------|
| Same-dir: teammate grabs both files, script globs locally | Two files, dead-simple script. `pipx install (Get-ChildItem .\work_journal-*.whl)`. | |
| Self-fetching: script downloads wheel from GitHub at runtime | One-file teammate experience; script handles GitHub API + auth. | |
| gh CLI: teammate uses `gh release download` | Pushes the "where do I get this" onto `gh`. Assumes teammate has gh installed + authed. | |

**User's choice (free-text):** "allow for gh CLI or if teammate doesn't have it setup then give them option to download directly from repo. This should also be in the README for setup instructions"

**Notes:** Decision captured as D-03 + D-04 in CONTEXT.md — onboard.ps1 stays the simple same-dir glob; README documents BOTH `gh release download` (Path A, preferred) AND browser-download from the release page (Path B, fallback). Both paths produce the same end state: wheel + onboard.ps1 in one local folder, then `.\onboard.ps1` from that folder.

---

## README rewrite scope & tone

### Q1: How should the README be structured for v2?

| Option | Description | Selected |
|--------|-------------|----------|
| Rewrite README.md — teammate-first, single doc | Drop "for Mihir" framing. v1→v2 cutover as a "Migrating from v1" subsection. | |
| Split: README.md + ONBOARDING.md | Keep current README for Mihir; new ONBOARDING.md for teammates. | |
| Extend README.md — add teammate section, keep Mihir parts | Add a "For teammates" section near the top alongside Mihir-specific parts. | |

**User's choice (free-text):** "it should only be for public users. Don't add a specific Mihir section. After v2 just tell me how to migrate and I'll do it on my local and then I'll be in the same state as everyone else"

**Notes:** Decision captured as D-06 in CONTEXT.md — README is fully rewritten teammate-first with NO Mihir section at all. Mihir's v1→v2 cutover is a one-off operation Claude guides him through in conversation after Phase 9 ships, not a documented public-facing feature. The MIG-01..05 code path still exists (Mihir uses it during his cutover), but the user-facing surface is purely teammate onboarding.

---

### Q2: How much should the rewritten README cover beyond onboarding?

| Option | Description | Selected |
|--------|-------------|----------|
| Minimum viable — onboarding + the 4 named errors + uninstall | Prerequisites, onboarding flow, daily-use, the 4 SC-named errors, uninstall. Drop state/logs and ergonomics. | |
| Comprehensive — full v1 troubleshooting + state/logs/ergonomics | README covers everything. | |
| Middle ground — onboarding + manual commands + likely errors | Mid-scope. | |

**User's choice (free-text):** "can we do minimum viable in the readme and then in the readme it mentions that you can go to another .md file for more details?"

**Notes:** Decision captured as D-07 in CONTEXT.md — README contains minimum-viable content + a single link near the bottom to a deeper doc (recommended filename: `docs/REFERENCE.md`, planner's discretion) that holds manual commands, broader v1 troubleshooting items re-cast for teammates, state/logs inspection, optional ergonomics (glow/bat), and "Cutting a release" notes per D-02. Two-doc tiered structure: scannable README for new teammates, deeper doc for anything beyond first-day onboarding.

---

## Claude's Discretion

The user explicitly deferred the following areas. Sensible defaults captured in CONTEXT.md `<decisions>` "Claude's Discretion" subsection:

- **Migration trigger surface** — recommendation: implicit pre-check inside `Config.load()` (or composition-root helper called by every CLI subcommand) so every subcommand triggers v1-detect-and-migrate before `ConfigMissing` is raised. Alternative: dedicated `work-journal migrate` subcommand.
- **Inference & missing-field fallback** — recommendation: best-effort fill from v1 signals (env vars, `.env`, state.json presence, `az account show`, `Get-ScheduledTask`, `~/.claude/projects/`, `~/.copilot/session-state/`, `OneDriveCommercial`), route to `init --reconfigure` for gaps that can't be inferred.
- **Mihir's dev-install cutover** — recommendation: `pip uninstall work-journal` → deactivate venv → `python -m build` → `gh release create v2.0.0` → `gh release download` to clean temp dir → `.\onboard.ps1`. Conversation-only, NOT documented in repo.
- **Log-line format for MIG-05** — recommendation: single structured-log event per run (`event="migrate.completed"` + all fields named + `inferred_from` source list), plus no-op variants (`migrate.no_v1_signals`, `migrate.already_v2`, `migrate.partial`).
- **`onboard.ps1` location in repo** — recommendation: `scripts/onboard.ps1`.
- **Deeper-doc filename** — recommendation: `docs/REFERENCE.md`.
- **Pre-release smoke for onboard.ps1** — recommendation: Mihir's own v2.0 cutover IS the first real smoke; document any drift as v2.0.1 patch.

## Deferred Ideas

Captured in CONTEXT.md `<deferred>` section. Notable items:

- Release-build GitHub Action on tag push (v2.0.1+ if cadence justifies it).
- `work-journal migrate` standalone subcommand (v2.0.1+ if real need surfaces).
- `--dry-run` flag on migration.
- Backward-compat write to `%APPDATA%` (Roaming) — rejected; don't create dual-source confusion.
- `migrate-from-v1` cheat-sheet doc for Mihir specifically — rejected per D-06; Mihir's cutover stays in conversation.
- Cross-tenant teammate onboarding (v3+).
- README localization / i18n.
- CHANGELOG.md (defer to v2.0.1).
- Release wheel SHA pinning in onboard.ps1 (v3+ paranoia).
- `onboard.ps1 --check` dry-run mode.
