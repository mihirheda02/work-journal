"""work-journal CLI: composition root for Phase 1 primitives.

Per D-01: stdlib argparse only, no click/typer. Subparser per subcommand.
Per RESEARCH Subsystem 5: setup logging FIRST (before state.load), bind run_id,
route all uncaught exceptions through notify_failure -> ladder.
"""
from __future__ import annotations

import argparse
import sys
import uuid
from datetime import datetime, timezone

from work_journal import __version__
from work_journal.exceptions import AuthExpired, StateSchemaMismatch, WorkJournalError
from work_journal.obs import bind_run_id, get_logger, setup_logging

EXIT_OK = 0
EXIT_GENERIC_ERROR = 1
EXIT_AUTH_EXPIRED = 2
EXIT_HEARTBEAT_STALE = 3

INTERACTIVE_SUBCOMMANDS = frozenset({"bootstrap", "doctor", "init"})


def new_run_id() -> str:
    """Sortable timestamp + 8-char uuid suffix. Used for log correlation + notification subject."""
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{ts}-{uuid.uuid4().hex[:8]}"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="work-journal",
        description="Automated daily AI activity digest.",
    )
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser(
        "bootstrap",
        help="Interactive Entra device-code flow + dual-scope validation",
    )

    d = sub.add_parser(
        "doctor",
        help="Health report: token cache, OneDrive, Copilot CLI, state, last-run age",
    )
    d.add_argument(
        "--test-notify",
        action="store_true",
        help="Fire a test Teams Notes-to-Self message via the notify ladder",
    )
    d.add_argument(
        "--json",
        action="store_true",
        help="Emit health report as JSON to stdout",
    )

    # `init` is the interactive config wizard (Phase 07 / INIT-01..06).
    # Mutually-exclusive flags per Research Open Q2:
    #   --write-default : skip prompts, emit commented template to %APPDATA%
    #   --reconfigure   : re-walk wizard with current values pre-filled
    parser_init = sub.add_parser(
        "init",
        help="Interactive wizard for config.toml (INIT-01..06)",
    )
    grp = parser_init.add_mutually_exclusive_group()
    grp.add_argument(
        "--write-default",
        action="store_true",
        help=(
            "Write commented template to %%APPDATA%%/work-journal/config.toml "
            "(no prompts)"
        ),
    )
    grp.add_argument(
        "--reconfigure",
        action="store_true",
        help="Re-walk wizard with current values pre-filled as defaults",
    )

    sub.add_parser(
        "install-schedule",
        help="Register Daily + Heartbeat Windows Scheduled Tasks under \\WorkJournal\\",
    )
    sub.add_parser(
        "uninstall-schedule",
        help="Remove Daily + Heartbeat Scheduled Tasks (idempotent; no state touched)",
    )

    sub.add_parser(
        "heartbeat",
        help=(
            "Weekly staleness check (NOTIF-03 / D-07): exit non-zero + Event Log "
            "if last_successful_run > 7 days old"
        ),
    )

    # `fetch` is the per-source debug subcommand (ROADMAP Success Criterion 1).
    # `choices=` enforces the v1 source set; M365 names (outlook/calendar/teams)
    # are deferred to v2 per phases/02-sources/02-CONTEXT.md Pivot 2026-05-08
    # and are rejected at parse time. `fetch` is headless-safe (NOT in
    # INTERACTIVE_SUBCOMMANDS).
    f = sub.add_parser(
        "fetch", help="Run a single source for a given date (debug)"
    )
    f.add_argument(
        "source",
        choices=("ado", "claude", "copilot"),
        help="v1 source name (M365 sources deferred to v2)",
    )
    f.add_argument(
        "--date", help="YYYY-MM-DD -- fetch the local-tz calendar day"
    )
    f.add_argument(
        "--start", help="ISO 8601 with tz; pair with --end"
    )
    f.add_argument(
        "--end", help="ISO 8601 with tz; pair with --start"
    )
    f.add_argument(
        "--tz",
        help=(
            "IANA timezone for --date (e.g. America/Los_Angeles). "
            "Falls back to UTC. Ignored when --start/--end are used."
        ),
    )
    f.add_argument(
        "--json", action="store_true", help="Emit machine-parseable JSON"
    )

    # `dry-run` is the calibration subcommand (CLI-04). Renders the day's
    # summary to stdout WITHOUT writing to the journal. Headless-safe.
    dr = sub.add_parser(
        "dry-run",
        help="Preview a day's summary on stdout (no journal write)",
    )
    dr.add_argument(
        "--date",
        required=True,
        help="YYYY-MM-DD -- the local-tz calendar day to preview",
    )
    dr.add_argument(
        "--tz",
        help=(
            "IANA timezone for --date (e.g. America/Los_Angeles). "
            "Falls back to UTC."
        ),
    )

    # `run` is the daily catch-up entrypoint (CLI-03 / Phase 4). Bare
    # subcommand, no flags per D-08 — Task Scheduler invokes it as-is.
    sub.add_parser(
        "run",
        help=(
            "Daily catch-up: harvest -> filter -> summarize -> append for "
            "each day since last successful run (up to 7)."
        ),
    )

    # `show` is the monthly journal viewer (CLI-05 / Phase 5). Positional
    # YYYY-MM only (D-06); defaults to current local-tz month. Headless-safe
    # (NOT in INTERACTIVE_SUBCOMMANDS).
    sh = sub.add_parser(
        "show",
        help="Print a monthly journal file to stdout (defaults to current month).",
    )
    sh.add_argument(
        "month",
        nargs="?",
        default=None,
        help=(
            "YYYY-MM -- the month to print (defaults to current local-tz "
            "month per CLI-05/D-06)"
        ),
    )

    return p


def main(argv: list[str] | None = None) -> int:
    # Windows console (cmd.exe / PowerShell host) defaults to cp1252 on many setups, which
    # mangles unicode in our doctor checkmarks ("✓") and log em-dashes. Reconfigure stdout
    # and stderr to utf-8 so prints survive end-to-end. No-op on POSIX.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except (AttributeError, OSError):
            # Older Python or non-text stream — leave it alone.
            pass

    parser = build_parser()
    args = parser.parse_args(argv)

    run_id = new_run_id()
    setup_logging(
        interactive=(args.cmd in INTERACTIVE_SUBCOMMANDS),
        run_id=run_id,
    )
    bind_run_id(run_id)
    log = get_logger("cli")
    log.info("cli.invoked", cmd=args.cmd, run_id=run_id)

    # Lazy imports of subcommand modules so a broken import in one doesn't break --version
    try:
        if args.cmd == "bootstrap":
            from work_journal.cli.bootstrap import cmd_bootstrap

            return cmd_bootstrap(run_id=run_id)
        if args.cmd == "doctor":
            from work_journal.cli.doctor import cmd_doctor

            return cmd_doctor(
                run_id=run_id,
                test_notify=args.test_notify,
                as_json=args.json,
            )
        if args.cmd == "init":
            from work_journal.cli.init import cmd_init

            return cmd_init(
                run_id=run_id,
                write_default=args.write_default,
                reconfigure=args.reconfigure,
            )
        if args.cmd == "install-schedule":
            from work_journal.cli.install_schedule import cmd_install_schedule

            return cmd_install_schedule(run_id=run_id)
        if args.cmd == "uninstall-schedule":
            from work_journal.cli.uninstall_schedule import cmd_uninstall_schedule

            return cmd_uninstall_schedule(run_id=run_id)
        if args.cmd == "heartbeat":
            from work_journal.cli.heartbeat import cmd_heartbeat

            return cmd_heartbeat(run_id=run_id)
        if args.cmd == "fetch":
            from work_journal.cli.fetch import cmd_fetch

            return cmd_fetch(
                run_id=run_id,
                source_name=args.source,
                date_str=args.date,
                start=args.start,
                end=args.end,
                tz_arg=args.tz,
                as_json=args.json,
            )
        if args.cmd == "dry-run":
            from work_journal.cli.dry_run import cmd_dry_run

            return cmd_dry_run(
                run_id=run_id,
                date_str=args.date,
                tz_arg=args.tz,
            )
        if args.cmd == "run":
            from work_journal.cli.run import cmd_run

            return cmd_run(run_id=run_id)
        if args.cmd == "show":
            from work_journal.cli.show import cmd_show

            return cmd_show(run_id=run_id, month_arg=args.month)
    except AuthExpired as e:
        log.error("cli.auth_expired", error=str(e))
        _safe_notify(e, run_id)
        print(
            f"\nERROR: {e}\nRemediation: run `work-journal bootstrap` to re-authenticate.",
            file=sys.stderr,
        )
        return EXIT_AUTH_EXPIRED
    except StateSchemaMismatch as e:
        log.error("cli.state_schema_mismatch", error=str(e))
        print(f"\nERROR: {e}", file=sys.stderr)
        return EXIT_GENERIC_ERROR
    except WorkJournalError as e:
        log.error("cli.work_journal_error", error=str(e))
        _safe_notify(e, run_id)
        # D-02 / Plan 06-04: surface the exception class name so a human reading
        # the terminal sees what kind of failure happened (e.g. "ConfigMissing"
        # vs. "ConfigInvalid" vs. "MissingEnvVar"). The _safe_notify call above
        # is what fires the failure-notify ladder.
        print(f"\nERROR: {type(e).__name__}: {e}", file=sys.stderr)
        return EXIT_GENERIC_ERROR
    except Exception as e:  # noqa: BLE001 — top-level safety net
        log.exception("cli.unhandled", error=str(e))
        _safe_notify(e, run_id)
        print(f"\nUNEXPECTED ERROR: {e}", file=sys.stderr)
        return EXIT_GENERIC_ERROR

    return EXIT_GENERIC_ERROR  # unreachable; required=True on subparser


def _safe_notify(error: BaseException, run_id: str) -> None:
    """Run notify_failure with best-effort error swallowing — must never re-raise."""
    try:
        from work_journal import notify, state

        try:
            s = state.load()
        except Exception:
            from work_journal.state import RunState

            s = RunState()  # fresh state if load fails (notify ladder needs *something*)
        notify.notify_failure(error, run_id=run_id, state=s)
    except Exception:
        pass


if __name__ == "__main__":
    sys.exit(main())
