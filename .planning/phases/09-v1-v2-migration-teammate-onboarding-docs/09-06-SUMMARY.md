---
phase: 09-v1-v2-migration-teammate-onboarding-docs
plan: 06
subsystem: docs
tags: [docs, readme, onboarding, teammate]
requires: []
provides:
  - README.md (teammate-first onboarding)
  - docs/REFERENCE.md (deeper maintainer + advanced doc)
affects: []
tech_stack:
  added: []
  patterns:
    - "Two-doc structure: minimum-viable README + linked REFERENCE.md"
    - "D-08 neutral second-person prose (no first-person, no Mihir framing)"
key_files:
  created:
    - docs/REFERENCE.md
  modified:
    - README.md
decisions:
  - "D-06/D-07 implemented: README is teammate-only minimum-viable; no Migrating-from-v1 section"
  - "D-02 release command preserved verbatim in docs/REFERENCE.md §Cutting a release"
  - "D-08 tone enforced via grep: zero Mihir/for-me/single-user/future-Mihir in prose"
metrics:
  duration_minutes: ~10
  tasks_completed: 2
  files_created: 1
  files_modified: 1
  completed_date: 2026-05-19
---

# Phase 9 Plan 06: README + docs/REFERENCE.md Rewrite Summary

Rewrote `README.md` from scratch as a teammate-first onboarding doc per D-06/D-07/D-08 and split the prior README's deeper material into a new `docs/REFERENCE.md`. Together they satisfy PKG-06 (teammate onboarding flow + 4 SC-named common errors documented) and Roadmap SC #4.

## Tasks Completed

| # | Task                                                        | Commit  | Files                |
|---|-------------------------------------------------------------|---------|----------------------|
| 1 | README.md full rewrite per D-06/D-07/D-08                   | eca13fe | README.md            |
| 2 | docs/REFERENCE.md — deeper teammate doc + release notes     | dd32e02 | docs/REFERENCE.md    |

## Content Redistribution Map

Source: pre-rewrite `README.md` (103 lines, v1-flavored).

| Old README lines | Content                              | New location                                          |
|------------------|--------------------------------------|-------------------------------------------------------|
| 1-7              | Pitch + credibility + single-user    | README §top (pitch + credibility KEPT; disclaimer DROPPED) |
| 9-15             | Prerequisites                        | README §Prerequisites (rewritten; `install.ps1` → `onboard.ps1`, `git clone` removed) |
| 17-28            | First-time setup (`git clone`, venv) | README §Onboarding (FULL REWRITE: Path A `gh` + Path B browser, both end at `.\onboard.ps1`) |
| 30-36            | Daily use                            | README §Daily use (tone-polished)                     |
| 38-46            | Manual commands                      | docs/REFERENCE.md §Manual commands (expanded with `init --reconfigure`, `init --write-default`, `uninstall-schedule`) |
| 47-52            | Inspecting state and logs            | docs/REFERENCE.md §Inspecting state and logs          |
| 54-64            | Optional ergonomics (glow/bat)       | docs/REFERENCE.md §Optional ergonomics                |
| 66-69            | Troubleshooting (4 SC items)         | README §Common errors                                 |
| 70-73            | Troubleshooting (BurntToast, task didn't fire, toast, pre-install) | docs/REFERENCE.md §Troubleshooting (extended) |
| 75-82            | Uninstall (top-line)                 | README §Uninstall (rewritten: `work-journal uninstall-schedule` + `pipx uninstall`) |
| 83-103           | Manual cleanup (LOCALAPPDATA, az logout, BurntToast, OneDrive) | docs/REFERENCE.md §Uninstall — manual cleanup |
| —                | NEW: D-02 release command            | docs/REFERENCE.md §Cutting a release (verbatim)       |

## D-08 Tone Grep Results

All grep gates pass on the prose body (lines starting with `^#` excluded for self-invalidation reasons per planning critical rules):

| Check                                                                | README | REFERENCE |
|----------------------------------------------------------------------|--------|-----------|
| `Mihir\|for me\|single-user tool\|future-Mihir` in prose             | 0      | 0 (n/a: 0 even before strip; only `for the maintainer` heading) |
| `git clone` in prose                                                 | 0      | n/a       |
| `pip install -e` in prose                                            | 0      | n/a       |
| `scripts/install.ps1\|scripts/uninstall.ps1` anywhere                | 0      | 0         |
| `migrating from v1` (case-insensitive)                               | 0      | 0         |
| `Mihir.*v1.*cutover\|Migrating from v1\|migrate-from-v1`             | n/a    | 0         |

## Acceptance Criteria Results

### README.md
- `^## Prerequisites`: 1 ✓
- `^## Onboarding`: 1 ✓
- `^### Path A`: 1 ✓
- `^### Path B`: 1 ✓
- `^## Daily use`: 1 ✓
- `^## Common errors`: 1 ✓
- `^### ` total: 6 (Path A, Path B, 4 common errors) ✓ (>= 6)
- Common-errors content (`az login|OneDriveCommercial|Copilot CLI|Config...`): 12 matches ✓ (>= 4)
- `^## Uninstall`: 1 ✓
- `docs/REFERENCE.md` link: 2 ✓ (>= 1)
- `onboard.ps1` mentions: 8 ✓ (>= 2)
- `credibility depends on never inflating` (PROJECT.md verbatim): 1 ✓

### docs/REFERENCE.md
- File exists: ✓
- `^# Work Journal Reference`: 1 ✓
- `^## Manual commands`: 1 ✓
- `^## Troubleshooting`: 1 ✓
- `^## Inspecting state and logs`: 1 ✓
- `^## Optional ergonomics`: 1 ✓
- `^## Cutting a release`: 1 ✓
- `python -m build`: 1 ✓
- `gh release create`: 1 ✓
- All subcommand mentions: 11 ✓ (>= 1)
- No Mihir cutover / migrating-from-v1: 0 ✓
- D-08 prose grep: 0 ✓
- README link target resolves (`test -f docs/REFERENCE.md`): ✓

## Deviations from Plan

**None — plan executed exactly as written.**

The D-07 outline, D-06 exclusions, D-02 verbatim release command, and D-08 tone rules were all followed without modification. Heading wording was kept exactly as the plan specified (e.g., `## Common errors`, `## Cutting a release (for the maintainer)`).

## Threat Flags

None. The plan's threat register (T-09-21..24) is fully mitigated:
- T-09-21 (info disclosure): no real tenant/email values used; the public `mihirheda/work-journal` repo URL is in scope per D-01.
- T-09-22 (release reproducibility): D-02 command preserved verbatim with version-bump note.
- T-09-23 (deleted v1 script references): grep gates confirm zero `scripts/install.ps1` / `scripts/uninstall.ps1` / `git clone` in README.
- T-09-24 (broken link): `test -f docs/REFERENCE.md` resolves from `grep -oE 'docs/REFERENCE\.md' README.md`.

## Known Stubs

None. Both files ship complete content; no placeholder data flows to readers.

## Self-Check: PASSED

- `README.md`: present ✓
- `docs/REFERENCE.md`: present ✓
- Commit `eca13fe` (README rewrite): present in `git log` ✓
- Commit `dd32e02` (docs/REFERENCE.md add): present in `git log` ✓
