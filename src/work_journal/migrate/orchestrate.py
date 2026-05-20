"""Top-level v1->v2 migration orchestrator (MIG-02, MIG-04, MIG-05).

Composes Plan 02's probe surface (``detect.probe_v1_signals``) and Plan 03's
emit surface (``infer_fields`` + ``required_fields_satisfied`` +
``write_migrated_config``) into the single public entry point
``migrate_v1_if_needed(target)`` that Plan 04 splices into
``Config.load()`` as a lazy pre-check.

Event taxonomy (per 09-RESEARCH §"Event taxonomy" — verbatim, do not rename):

* ``migrate.already_v2``  — fields: ``config_path``
* ``migrate.no_v1_signals`` — fields: (none)
* ``migrate.completed``  — fields: ``config_path``, ``inferred_from``,
  ``ado_org``, ``ado_project``, ``ado_user_email``, ``claude_enabled``,
  ``copilot_enabled``, ``journal_output_dir``, ``schedule_time``
* ``migrate.partial``    — fields: ``missing_fields``, ``remediation``,
  optionally ``config_path``

Exactly one of these four events fires per CLI process (MIG-05). Idempotency
is enforced by two gates:

1. Module-level ``_MIGRATION_ATTEMPTED`` flag in ``detect.py`` — mutated via
   the imported module (NOT ``from detect import _MIGRATION_ATTEMPTED``,
   which would only rebind a local name). Short-circuits all subsequent
   in-process calls with no log emission at all.
2. On-disk ``target.exists()`` short-circuit — guards against the case where
   the flag was reset (tests) or a second CLI process re-runs after the
   first completed; emits ``migrate.already_v2`` and returns.

The orchestrator never swallows write failures: ``write_migrated_config``
exceptions are logged at ``warning`` level (``migrate.write_failed``) and
re-raised so the failure routes through ``cli/__init__.py:_safe_notify``.
"""
from __future__ import annotations

from pathlib import Path

from work_journal.migrate import detect as _detect
from work_journal.migrate.emit import (
    infer_fields,
    required_fields_satisfied,
    write_migrated_config,
)
from work_journal.obs.logging import get_logger

log = get_logger(__name__)


def migrate_v1_if_needed(target: Path) -> None:
    """Run the v1->v2 migration once per process if v1 signals are present.

    Idempotent + log-cardinality-safe per MIG-05. See module docstring for
    the full event taxonomy and the two-stage idempotency contract.

    Parameters
    ----------
    target:
        The expected on-disk destination for the v2 ``config.toml``.
        Both the in-process gate and the actual write resolve through
        ``default_config_path()``; ``target`` is the value the caller
        (``Config.load()``) is about to check for existence.
    """
    # ---- Idempotency gate 1: in-process flag --------------------------------
    # Mutate the flag via the imported module so the module-level binding in
    # detect.py is what gets updated. `from .detect import _MIGRATION_ATTEMPTED`
    # would only create a local name that doesn't survive function exit.
    if _detect._MIGRATION_ATTEMPTED:
        return
    _detect._MIGRATION_ATTEMPTED = True

    # ---- Idempotency gate 2: on-disk presence --------------------------------
    # A valid v2 config.toml already exists — migration is a no-op. This gate
    # also catches concurrent CLI processes that race past gate 1.
    if target.exists():
        log.info("migrate.already_v2", config_path=str(target))
        return

    # ---- Probe v1 signals ----------------------------------------------------
    sources = _detect.probe_v1_signals()
    if not sources.any():
        # Clean teammate install — nothing to migrate. Config.load() will then
        # raise ConfigMissing with its existing remediation pointing at
        # `work-journal init`.
        log.info("migrate.no_v1_signals")
        return

    # ---- Inference ------------------------------------------------------------
    answers, missing = infer_fields(sources)

    # If pydantic-required fields are still missing, do NOT write a partial
    # config — surface the gap so the user runs the init wizard.
    if missing and not required_fields_satisfied(missing):
        log.info(
            "migrate.partial",
            missing_fields=missing,
            remediation="work-journal init",
        )
        return

    # ---- Atomic write --------------------------------------------------------
    # WR-05: write_migrated_config is target-less by contract -- it always
    # writes to default_config_path() via _write_config_atomic. The
    # `target` parameter here is only used for the gate-2 existence check
    # above and as the `config_path` field in log lines.
    try:
        write_migrated_config(answers)
    except Exception as e:  # noqa: BLE001 — log + re-raise; cli notify ladder owns it
        log.warning("migrate.write_failed", error=str(e))
        raise

    # ---- Summary log line (MIG-05) -------------------------------------------
    # WR-04: previously this site had a `if missing: migrate.partial else:
    # migrate.completed` split intended to flag the "only OPTIONAL fields
    # missing" case. That branch was dead code because `infer_fields` only
    # ever appends required-field strings to `missing`, and the
    # `required_fields_satisfied(missing)` gate above already short-circuits
    # the partial-required path. Until `infer_fields` is taught to surface
    # genuinely-optional missing fields, this site is unambiguously
    # `migrate.completed`. Delete the dead branch to remove accidental
    # complexity and match the actual event taxonomy.
    common_fields: dict[str, object] = {
        "config_path": str(target),
        "inferred_from": sorted(sources.sources),
        "ado_org": answers.get("ado_org"),
        "ado_project": answers.get("ado_project"),
        "ado_user_email": answers.get("ado_user_email"),
        "claude_enabled": answers.get("claude_enabled"),
        "copilot_enabled": answers.get("copilot_enabled"),
        "journal_output_dir": answers.get("journal_output_dir"),
        # RESEARCH event taxonomy: the log field is `schedule_time`, NOT
        # `schedule_daily_time`. Map from the answers dict key explicitly.
        "schedule_time": answers.get("schedule_daily_time"),
    }
    log.info("migrate.completed", **common_fields)
