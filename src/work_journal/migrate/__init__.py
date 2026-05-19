"""v1->v2 migration helpers (Phase 9; MIG-01..05).

Public API:

* :func:`migrate_v1_if_needed` — top-level orchestrator spliced into
  :func:`work_journal.config.load`; see :mod:`work_journal.migrate.orchestrate`.
* :class:`work_journal.migrate.detect.MigrationSources` + the probe surface.
* :mod:`work_journal.migrate.emit` — ``infer_fields`` + ``write_migrated_config``.

Plan 02 shipped ``detect``. Plan 03 shipped ``emit``. Plan 04 (this re-export)
wires the orchestrator + ``Config.load()`` splice that turns MIG-02/04/05 into
user-visible behavior.
"""
from work_journal.migrate.orchestrate import migrate_v1_if_needed  # noqa: F401
