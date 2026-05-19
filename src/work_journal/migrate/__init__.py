"""v1->v2 migration helpers (Phase 9; MIG-01..05).

Plan 02 ships `detect.probe_v1_signals()` + the `MigrationSources` dataclass.
Plan 04 will add `migrate_v1_if_needed` (re-exported here for the
`Config.load()` lazy-import splice).
"""
