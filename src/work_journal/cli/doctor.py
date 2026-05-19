"""`work-journal doctor`: health report (CLI-02).

Checks (in order, all run; report all results):
  1. Token acquisition: can we borrow Graph and ADO tokens from `az`?
  2. OneDrive: does %OneDriveCommercial% resolve to an existing path?
  3. Copilot CLI: is `copilot` on PATH?
  4. State: does state.json load (or default cleanly)?
  5. Last-run age: how stale is last_successful_run_utc?

Phase 6 Plan 05 (D-13): Doctor also prints the resolved effective config as a
TOML-shaped block and validates each path independently. No redaction needed —
config has no secrets (auth is `az` shell-out; `ado.user_email` is the user's
own email surfaced not hidden).

Exit code: 0 if ALL checks healthy; 1 otherwise. Distinguishes operational logs
(auto-pruned 14d) from journal content (kept forever) per D-06 in the report header.
"""
from __future__ import annotations

import json
import os
import shutil
from datetime import datetime, timezone
from typing import Any

import httpx

from work_journal import auth, state
from work_journal.config import Config
from work_journal.journal.onedrive import resolve_onedrive_root
from work_journal.notify.teams import (  # B1: import direct from teams module (ladder does not re-export it)
    notify_teams,
)
from work_journal.obs import get_logger

log = get_logger(__name__)

# Reuse the bootstrap probe shape — Plan 05 PATTERNS.md §cli/doctor.py points at
# bootstrap.py:55-67 as the canonical ADO probe.
ADO_PROBE_URL_TEMPLATE = (
    "https://dev.azure.com/{org}/_apis/connectionData?api-version=7.1-preview.1"
)
ADO_PROBE_TIMEOUT_SEC = 15.0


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


# ---------------------------------------------------------------------------
# Plan 06-05 (D-13): per-field validations
# ---------------------------------------------------------------------------


def _check_journal_output_dir(cfg: Config) -> str:
    """journal.output_dir must exist and be writable (D-13)."""
    p = cfg.journal_output_dir_resolved
    if not p.exists():
        raise RuntimeError(f"journal.output_dir does not exist: {p}")
    if not os.access(p, os.W_OK):
        raise RuntimeError(f"journal.output_dir not writable: {p}")
    return f"writable: {p}"


def _check_claude_sessions_path(cfg: Config) -> str:
    """When claude.enabled=true, the path must exist; disabled → no-op."""
    if not cfg.claude.enabled:
        return "disabled"
    p = cfg.claude.sessions_path
    # Loader (Plan 06-02 D-05) guarantees sessions_path is non-None when enabled=true,
    # but guard anyway so a hand-edited config doesn't trip an AttributeError.
    if p is None or not p.exists():
        raise RuntimeError(f"claude.sessions_path does not exist: {p}")
    return f"exists: {p}"


def _check_copilot_sessions_path(cfg: Config) -> str:
    """When copilot.enabled=true, the path must exist; disabled → no-op."""
    if not cfg.copilot.enabled:
        return "disabled"
    p = cfg.copilot.sessions_path
    if p is None or not p.exists():
        raise RuntimeError(f"copilot.sessions_path does not exist: {p}")
    return f"exists: {p}"


def _check_timezone(cfg: Config) -> str:
    """Confirm cfg.local_tz is a real ZoneInfo (loader resolves it; this is a sanity check)."""
    # ZoneInfo's str repr is the IANA name. If Config.load() succeeded, this is
    # guaranteed to be valid — surface the name so the user can verify.
    return str(cfg.local_tz)


def _check_ado_probe(cfg: Config) -> str:
    """Lightweight `connectionData` probe — mirrors bootstrap.py:55-67 (D-13)."""
    token = auth.get_token(auth.ADO_RESOURCE)
    url = ADO_PROBE_URL_TEMPLATE.format(org=cfg.ado.org)
    r = httpx.get(
        url,
        headers={"Authorization": f"Bearer {token}"},
        timeout=ADO_PROBE_TIMEOUT_SEC,
    )
    r.raise_for_status()
    return "connectionData OK"


# ---------------------------------------------------------------------------
# Plan 06-05 (D-13): effective-config formatting
# ---------------------------------------------------------------------------


def _format_effective_config(cfg: Config) -> str:
    """Render config as TOML-shaped text (D-13).

    No redaction — no secrets in config (auth is `az` shell-out; `ado.user_email`
    is the user's own work email, surfaced not hidden). Hand-rendered so we
    don't pull in `tomli_w` (per CONTEXT §code_context "do NOT add tomli or tomli_w").
    """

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
    lines.append("")
    lines.append("[copilot]")
    lines.append(f"enabled = {_b(cfg.copilot.enabled)}")
    if cfg.copilot.sessions_path is not None:
        lines.append(f"sessions_path = {_q(cfg.copilot.sessions_path)}")
    lines.append("")
    lines.append("[journal]")
    lines.append(f"output_dir = {_q(cfg.journal.output_dir)}")
    # Surface the post-expansion absolute path so user can see what ${VAR} resolved to.
    lines.append(f"# resolved: {cfg.journal_output_dir_resolved}")
    lines.append(f"timezone = {_q(cfg.local_tz)}")
    lines.append("")
    lines.append("[schedule]")
    lines.append(f"daily_time = {_q(cfg.schedule.daily_time)}")
    lines.append("")
    lines.append("[catchup]")
    lines.append(f"window_days = {cfg.catchup.window_days}")
    return "\n".join(lines)


def cmd_doctor(
    run_id: str, *, test_notify: bool = False, as_json: bool = False
) -> int:
    # Plan 06-04 / D-02 / SC #4: NO local try/except for ConfigMissing /
    # ConfigInvalid / MissingEnvVar. Let these propagate to cli/__init__.py:
    # 231-235 (WorkJournalError branch) so the failure-notify ladder fires.
    cfg = Config.load()

    results = [
        _check("token_cache", lambda: _check_token_cache(cfg)),
        _check("onedrive", _check_onedrive),
        _check("local_tz", lambda: _check_local_tz(cfg)),
        _check("copilot_cli", _check_copilot_cli),
        _check("state", _check_state),
        _check("last_run_age", _check_last_run_age),
        # Plan 06-05 (D-13): per-field validations
        _check("journal_output_dir", lambda: _check_journal_output_dir(cfg)),
        _check("claude_sessions_path", lambda: _check_claude_sessions_path(cfg)),
        _check("copilot_sessions_path", lambda: _check_copilot_sessions_path(cfg)),
        _check("timezone", lambda: _check_timezone(cfg)),
        _check("ado_probe", lambda: _check_ado_probe(cfg)),
        # Plan 06-05 (D-13): effective-config block printed as a check entry so
        # it appears inline with the rest of the report.
        _check("effective_config", lambda: "\n" + _format_effective_config(cfg)),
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
