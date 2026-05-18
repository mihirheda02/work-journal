---
phase: 01-foundation
plan: 06
subsystem: cli
tags: [cli, argparse, bootstrap, doctor, heartbeat, composition-root]
requires:
  - work_journal.config (Config, load_dotenv_if_present)
  - work_journal.auth (build_pca, acquire_device_code, acquire_silent, GRAPH_SCOPES, ADO_SCOPES)
  - work_journal.state (load, save, RunState)
  - work_journal.journal.onedrive (resolve_onedrive_root)
  - work_journal.notify (notify_failure, heartbeat_check, notify_teams, resolve_notes_to_self_chat_id)
  - work_journal.obs (setup_logging, bind_run_id, get_logger)
  - work_journal.exceptions (AuthExpired, StateSchemaMismatch, WorkJournalError)
provides:
  - work_journal.cli.main(argv) — entrypoint for `work-journal` console script
  - work_journal.cli.build_parser() — argparse parser factory (testable)
  - work_journal.cli.new_run_id() — sortable run identifier
  - work_journal.cli.{EXIT_OK, EXIT_GENERIC_ERROR, EXIT_AUTH_EXPIRED, EXIT_HEARTBEAT_STALE}
  - work_journal.cli.bootstrap.cmd_bootstrap(run_id) — interactive device-code + dual-scope + chatId cache
  - work_journal.cli.doctor.cmd_doctor(run_id, *, test_notify, as_json) — 5-check health report
  - work_journal.cli.heartbeat.cmd_heartbeat(run_id) — staleness check exit code
affects:
  - User-facing CLI surface for Phase 1; Phase 4 orchestrator's `run` subcommand will plug into the same composition pattern
tech-stack:
  added: []
  patterns:
    - argparse with subparsers (D-01: no click/typer)
    - Composition root: setup_logging FIRST, bind run_id, lazy-import subcommand modules, route uncaught exceptions through notify_failure
    - run_id format: YYYYMMDDTHHMMSSZ-xxxxxxxx (sortable + collision-resistant)
    - Exit-code contract: 0 OK, 1 generic, 2 AuthExpired, 3 heartbeat-stale
key-files:
  created:
    - src/work_journal/cli/__init__.py
    - src/work_journal/cli/bootstrap.py
    - src/work_journal/cli/doctor.py
    - src/work_journal/cli/heartbeat.py
  modified:
    - tests/test_cli.py
decisions:
  - "Import notify_teams directly from work_journal.notify.teams in doctor.py (the notify package re-exports it, but the plan's B1 fix mandates the direct path so doctor's --test-notify is unambiguous about which rung is being exercised)"
  - "Lazy-import subcommand modules inside main() so a broken import in one subcommand cannot break `--version` or `--help` discovery"
  - "_safe_notify wraps everything in try/except and never re-raises (T-1-25 mitigation: notify failure cannot recursively trigger notify failure)"
  - "Exit 2 reserved for AuthExpired specifically — Task Scheduler can distinguish 're-bootstrap needed' from generic failure via Last Run Result"
metrics:
  duration: ~10 minutes
  completed: 2026-05-07
---

# Phase 1 Plan 06: work-journal CLI Composition Root Summary

Argparse-based `work-journal` CLI with three subcommands wires Phase-1 primitives into the user-facing surface: `bootstrap` (interactive device-code + Graph/ADO probes + chatId cache), `doctor` (5-check health report with `--test-notify` and `--json`), `heartbeat` (NOTIF-03 staleness exit-code).

## What Shipped

### Subcommand Surface

| Command | Purpose | Notable Flags | Exit Codes |
|---------|---------|--------------|------------|
| `work-journal --version` | Print package version | — | 0 |
| `work-journal bootstrap` | Device-code flow for GRAPH_SCOPES, silent-acquire ADO_SCOPES, validate via `GET /me` + `GET /_apis/connectionData`, resolve+cache Notes-to-Self chatId | — | 0 ok / 1 device-flow-failed / 2 AuthExpired |
| `work-journal doctor` | 5 checks: token_cache, onedrive, copilot_cli, state, last_run_age | `--test-notify` (adds 6th check), `--json` (machine output) | 0 healthy / 1 unhealthy |
| `work-journal heartbeat` | Wraps `heartbeat_check`; fires Event Log if stale | — | 0 fresh / 3 stale (D-07) |

### Bootstrap Probe URLs (for Phase 4 orchestrator reuse)

| Probe | URL | Token | Validation |
|-------|-----|-------|------------|
| Graph | `https://graph.microsoft.com/v1.0/me` | GRAPH_SCOPES | `userPrincipalName` returned |
| ADO | `https://dev.azure.com/{org}/_apis/connectionData?api-version=7.1` | ADO_SCOPES | `authenticatedUser.providerDisplayName` returned |
| Self-chat | `POST https://graph.microsoft.com/v1.0/chats` (oneOnOne, member=me) | GRAPH_SCOPES | `id` cached in `state.notes_to_self_chat_id` |

Probe timeout: 15s. Both probes run sequentially after dual-scope acquisition (no second device-code prompt; second scope is silent-acquired against the same cached account).

### Composition Root Pattern (Phase 4 will mirror this)

`main(argv)` flow, in order:

1. `build_parser().parse_args(argv)` — argparse handles `--version`/`--help`/unknown-subcommand rejection before any module loads.
2. `new_run_id()` — generates `YYYYMMDDTHHMMSSZ-xxxxxxxx`.
3. `setup_logging(interactive=cmd in {bootstrap, doctor}, run_id=...)` — must fire BEFORE state.load so even early errors land in the rotating log.
4. `bind_run_id(run_id)` — structlog contextvar so every subsequent log line is correlated.
5. Lazy import of subcommand module + dispatch (so a broken import in `bootstrap.py` cannot prevent `doctor` or `--version` from working).
6. Top-level `try/except` ladder:
   - `AuthExpired` → notify_failure → exit 2 (Task Scheduler can recognize "re-bootstrap needed").
   - `StateSchemaMismatch` → exit 1 (no notify; the user must delete state.json + re-bootstrap; D-03).
   - `WorkJournalError` → notify_failure → exit 1.
   - `Exception` (catch-all) → notify_failure → exit 1.

`_safe_notify` is the single internal call site for the failure ladder from `main()`. It swallows every exception (T-1-25 — notify recursion is impossible) and tries to load real state, falling back to a fresh `RunState()` so the ladder always has *something* to act on.

### Run-ID Format Spec

```
YYYYMMDDTHHMMSSZ-xxxxxxxx
^^^^^^^^^^^^^^^^^ ^^^^^^^^
UTC timestamp     uuid4 hex (first 8 chars)
sortable          collision-resistant within 1s
```

Used as the structlog contextvar binding key, the Teams notification subject suffix, and the OneDrive `FAILURE-{run_id}.md` filename when rung 2 fires.

### D-06 Distinction in Doctor Output

The human-readable doctor header explicitly states:

> D-06: operational logs are local-only and auto-pruned after 14 days;
> journal content in OneDrive is append-only forever and never deleted.

This guarantees the user can never confuse "log retention" (14 days local) with "journal retention" (forever, OneDrive).

## Verification Results

- `uv run pytest tests/test_cli.py -v` — **13/13 passed**
- `uv run pytest -q` — **89/89 passed** (no regressions across all Phase-1 plans)
- `uv run work-journal --version` — prints `0.1.0`, exit 0
- All acceptance grep checks pass (argparse, EXIT_*, probe URLs, D-06 mentions, no click/typer usage, B1 import direction, no argparse private-API introspection in tests)

## Deviations from Plan

None of substance. The plan's `doctor.py` referenced an `os` import that was unused; removed it for ruff cleanliness. The `_safe_notify` helper was renamed-import-friendly and the `bind_run_id` call was added explicitly after `setup_logging` (idempotent — `setup_logging` already binds it when `run_id` is passed; the explicit call is a defense-in-depth so the contextvar is bound even if a future refactor changes setup_logging's argument shape).

## Threat Model Coverage

All 4 STRIDE entries (T-1-23 through T-1-26) are mitigated as planned. T-1-23 is enforced by argparse's `choices`; T-1-24 by printing only `userPrincipalName`/`providerDisplayName` and truncating chatId to 24 chars; T-1-25 by `_safe_notify`'s try/except envelope; T-1-26 is documented as user-accepted.

## Self-Check: PASSED

- `src/work_journal/cli/__init__.py` — FOUND
- `src/work_journal/cli/bootstrap.py` — FOUND
- `src/work_journal/cli/doctor.py` — FOUND
- `src/work_journal/cli/heartbeat.py` — FOUND
- `tests/test_cli.py` — FOUND (13 tests)
- Commit `6a5fbc2` — FOUND in `git log`
