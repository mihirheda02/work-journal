"""`work-journal doctor`: health report (CLI-02).

Checks (in order, all run; report all results):
  1. Token acquisition: can we borrow Graph and ADO tokens from `az`?
  2. OneDrive: does %OneDriveCommercial% resolve to an existing path?
  3. Copilot CLI: is `copilot` on PATH?
  4. State: does state.json load (or default cleanly)?
  5. Last-run age: how stale is last_successful_run_utc?

Exit code: 0 if ALL checks healthy; 1 otherwise. Distinguishes operational logs
(auto-pruned 14d) from journal content (kept forever) per D-06 in the report header.
"""
from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from typing import Any

from work_journal import auth, state
from work_journal.config import Config
from work_journal.journal.onedrive import resolve_onedrive_root
from work_journal.notify.teams import (  # B1: import direct from teams module (ladder does not re-export it)
    notify_teams,
)
from work_journal.obs import get_logger

log = get_logger(__name__)


def _check(name: str, fn) -> dict[str, Any]:
    try:
        detail = fn()
        return {"check": name, "status": "ok", "detail": detail}
    except Exception as e:
        return {"check": name, "status": "fail", "detail": str(e)}


def _check_token_cache(cfg: Config) -> str:
    """Per CONTEXT.md Pivot 2026-05-08: v1 acquires only ADO tokens.

    Graph-data auth (mg/m365 source family) is deferred to v2 because the
    corp tenant requires admin-consent on Graph delegated scopes that
    `az` can't grant. The Notes-to-Self failure-notification path still
    uses Graph (different ladder), but it degrades gracefully.
    """
    auth.get_token(auth.ADO_RESOURCE)
    return "ADO token acquirable via `az` (Graph-data auth deferred to v2)"


def _check_onedrive() -> str:
    root = resolve_onedrive_root()
    return f"resolved: {root}"


def _check_local_tz(cfg: Config) -> str:
    """D-06: surface the resolved IANA tz name so the user can verify before
    Phase 4 catch-up logic uses it for per-day partitioning.

    `cfg.local_tz` is a `ZoneInfo` whose `str()` repr is the IANA key.
    """
    return str(cfg.local_tz)


def _check_copilot_cli() -> str:
    path = shutil.which("copilot")
    if not path:
        raise RuntimeError("`copilot` not on PATH (install GitHub Copilot CLI)")
    return f"found: {path}"


def _check_state() -> str:
    s = state.load()
    return (
        f"schema_version={s.schema_version}, watermarks={len(s.watermarks)} sources"
    )


def _check_last_run_age() -> str:
    s = state.load()
    if s.last_successful_run_utc is None:
        return "never (no successful run recorded — expected pre-bootstrap)"
    age = datetime.now(timezone.utc) - s.last_successful_run_utc
    return f"{age.days}d {age.seconds // 3600}h ago ({s.last_successful_run_utc.isoformat()})"


def cmd_doctor(
    run_id: str, *, test_notify: bool = False, as_json: bool = False
) -> int:
    # Plan 06-04 / D-02 / SC #4: NO local try/except for ConfigMissing /
    # ConfigInvalid / MissingEnvVar. Let these propagate to cli/__init__.py:
    # 231-235 (WorkJournalError branch) so the failure-notify ladder fires.
    # The previous `except ConfigError: print(...); return 1` block (now removed)
    # block bypassed the ladder and was the exact BLOCKER bug 06-04 fixes.
    cfg = Config.load()

    results = [
        _check("token_cache", lambda: _check_token_cache(cfg)),
        _check("onedrive", _check_onedrive),
        _check("local_tz", lambda: _check_local_tz(cfg)),
        _check("copilot_cli", _check_copilot_cli),
        _check("state", _check_state),
        _check("last_run_age", _check_last_run_age),
    ]

    if test_notify:
        def _do_test_notify():
            s = state.load()
            token = auth.get_token(auth.GRAPH_RESOURCE)
            err = RuntimeError(
                f"this is a TEST notification from `work-journal doctor` (run {run_id})"
            )
            notify_teams(
                err,
                run_id=run_id,
                state=s,
                acquire_token=lambda: token,
                save_state=state.save,
            )
            return "test message sent to Teams Notes-to-Self"

        results.append(_check("test_notify", _do_test_notify))

    any_failed = any(r["status"] != "ok" for r in results)

    if as_json:
        print(
            json.dumps(
                {"run_id": run_id, "checks": results, "healthy": not any_failed},
                indent=2,
            )
        )
    else:
        print(f"\nwork-journal doctor (run {run_id})")
        print("  D-06: operational logs are local-only and auto-pruned after 14 days;")
        print("        journal content in OneDrive is append-only forever and never deleted.")
        print()
        for r in results:
            mark = "✓" if r["status"] == "ok" else "✗"
            print(f"  {mark} {r['check']}: {r['detail']}")
        print()
        print("HEALTHY" if not any_failed else "UNHEALTHY — see failures above")

    return 0 if not any_failed else 1
