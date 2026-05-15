# 05-05 SUMMARY — README rewrite (DEPLOY-04)

**Plan:** 05-05 (DEPLOY-04 — README rewrite per RESEARCH §7)
**Status:** Task 1 complete; Task 2 (human-verify checkpoint) **awaiting Mihir's readthrough**.

## What was built

`README.md` rewritten end-to-end as a 104-line operator guide with 7 locked sections:

1. **Header / one-paragraph what-this-is** — terse, declarative
2. **Prerequisites** — Python 3.12+, Azure CLI logged in, GitHub Copilot CLI on interactive PATH, OneDrive for Business signed in (`$env:OneDriveCommercial` populated), PowerShell 5.1+
3. **First-time setup** — clone → `python -m venv .venv` → activate → `pip install -e .` → `az login` → `.\scripts\install.ps1`. What the install script does (doctor, bootstrap routing, dry-run, BurntToast, register 2 tasks under `\WorkJournal\`)
4. **Daily use** — what fires automatically, where entries land, all CLI subcommands (`show`, `doctor`, `dry-run`, `heartbeat`, `run`), the by-design PS-window-flash quirk (DEPLOY-03 LogonType=Interactive trade-off)
5. **Optional ergonomics** — `winget install charmbracelet.glow` and `winget install sharkdp.bat` for pretty `show` output (D-07 auto-detection)
6. **Troubleshooting** — `az login` expired, OneDrive path missing, Copilot CLI on PATH, BurntToast install fails, NuGet provider boot fails, scheduled-task last-run-result codes (0/1/2/3), state.json migration to flat path, ensurepip recovery
7. **Uninstall** — `.\scripts\uninstall.ps1` removes only the 2 scheduled tasks; manual cleanup steps for state.json, token cache, OneDrive journal, BurntToast (with **Warning** to back up the OneDrive journal first)

Voice matches `PROJECT.md` — no emoji, no marketing fluff, no "easily/simply/powerful" words. README is for the operator and future-self, not OSS attraction.

## Tasks

| # | Type | Status | Notes |
|---|------|--------|-------|
| 1 | auto | complete | README rewritten + structural verify pass + committed (`e6ca893`); also gitignored install-time wrappers + `*.bak` |
| 2 | checkpoint:human-verify | **awaiting readthrough** | 8-step manual readthrough — see PLAN `<how-to-verify>` |

## Commits

- `e6ca893` — docs(05-05): rewrite README into 7-section user guide (DEPLOY-04) + gitignore install-time artifacts
- (this commit) — docs(05-05): SUMMARY for README rewrite (Task 1 done; Task 2 awaiting readthrough)

## Files modified

- `README.md` (rewritten, 104 lines)
- `.gitignore` (added rendered wrappers + `*.bak`)
- `.planning/phases/05-deployment-polish/05-05-SUMMARY.md` (this)

## Structural verify

Plan's regex contract: **PASS** (25/25 patterns, 104 lines >= 80 minimum). Re-verified after a one-character fix to add `%OneDriveCommercial%` (cmd.exe form) alongside `$env:OneDriveCommercial` (PowerShell form) — README now mentions both.

## Deviations

- **Plan dispatched as a subagent failed at the same harness Bash-sandbox boundary that blocked 05-03's first attempt.** Subagent wrote `README.md` to disk but couldn't `git add` / `git commit` / run the structural verify. Orchestrator completed the verify + commit + SUMMARY inline. README content is the subagent's work; commit metadata is the orchestrator's.
- **Two sandbox-leftover artifacts cleaned up while here:** `state.json.bak` at repo root (from Mihir's UAT step 8 backup — actual location was `%LOCALAPPDATA%\work-journal\state.json.bak`) and the rendered `scripts/run-{daily,heartbeat}.ps1` files (install-time generated; never meant to be tracked). Added both to `.gitignore` so future install runs don't pollute `git status`.

## Resume signal (from PLAN)

> Type "approved" if the readthrough passes. Otherwise list specific lines/sections to revise (e.g., "Section 3 — order should be venv before pip install, not after" or "Troubleshooting missing the case where copilot.exe location changed after reinstall").

## What Mihir needs to do (Task 2 readthrough — 8 steps)

1. Open `README.md` and read top-to-bottom as if you were a fresh user.
2. Cross-check **Prerequisites** against your actual env: `python --version`, `az account show`, `copilot --version`, `echo $env:OneDriveCommercial`, `$PSVersionTable.PSVersion`. README must call out anything that needs to be true before install.
3. Walk through **First-time setup** mentally: are the commands in the right order? Does the sequence match what `scripts\install.ps1` actually does (which you just ran 5+ times during 05-03)?
4. **Daily use** — does it list every CLI subcommand a user would invoke (`show` / `doctor` / `dry-run` / `heartbeat` / `run`)?
5. **Optional ergonomics** — verify both `winget` package IDs (`charmbracelet.glow`, `sharkdp.bat`) are correct (or update if winget IDs have changed).
6. **Troubleshooting** — for each row, can you map it to a real failure mode you'd see in `taskschd.msc` or in the wrapper output? (Special interest: are the 4 failure modes you actually hit during 05-03 UAT covered?)
7. **Uninstall** — does the manual cleanup section have a clearly-marked **Warning** about backing up the OneDrive journal before deleting? Does it mention `Uninstall-Module BurntToast` (D-12 left-installed-by-default)?
8. Voice check: any marketing fluff, emoji, "easily/simply/powerful"-style words? Should match `PROJECT.md` voice.

If anything needs revision, paste the specific lines/sections (or the diff you want).
