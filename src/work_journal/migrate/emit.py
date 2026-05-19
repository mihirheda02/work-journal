"""Inference + atomic-write side of the v1->v2 migration (MIG-01, MIG-02, MIG-03).

Consumes a ``MigrationSources`` from :mod:`work_journal.migrate.detect` and
produces a populated ``answers`` dict in the exact shape that
:func:`work_journal.cli.init._render_toml` consumes. The atomic write itself
is delegated to :func:`work_journal.cli.init._write_config_atomic`.

D-05 / T-09-10 pattern lock (per ``09-PATTERNS.md``): this module IMPORTS
``_render_toml`` and ``_write_config_atomic`` from ``cli.init`` rather than
duplicating the TOML template — guaranteeing that future Phase-6 schema
changes affect both the ``init`` wizard and the migration path through a
single edit. The cross-module imports are deferred to function scope to
avoid a circular-import risk once Plan 04 wires
``Config.load() -> migrate_v1_if_needed`` (cli.init transitively imports
config, which will then import this module).

MIG-03 invariant: this module never opens, reads, writes, or touches the
state file. Migration only writes ``config.toml``.

See ``09-RESEARCH.md`` §"Schema drift between migration-emitted and
init-emitted config.toml", §"Required-fields-satisfied check", and
§"Field-naming contract for the shared `_render_toml(answers)` dict".
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from work_journal.migrate.detect import MigrationSources
from work_journal.obs.logging import get_logger

log = get_logger(__name__)

# Pydantic-required fields that, if absent from `infer_fields`'s `missing`
# list, mean the renderer + final-gate `Config.load(tmp)` will accept the
# emitted TOML. Per 09-RESEARCH §"Required-fields-satisfied check".
_REQUIRED_FIELD_PATHS: frozenset[str] = frozenset(
    {"ado.org", "ado.project", "ado.user_email", "journal.output_dir"}
)

# Keys that `_render_toml` reads unconditionally — `write_migrated_config`
# asserts every one is present before delegating to avoid an obscure
# `KeyError` inside the shared renderer.
_RENDER_TOML_REQUIRED_KEYS: frozenset[str] = frozenset(
    {
        "ado_org",
        "ado_project",
        "ado_user_email",
        "claude_enabled",
        "copilot_enabled",
        "journal_output_dir",
        "journal_timezone",
        "schedule_daily_time",
        "catchup_window_days",
    }
)


def infer_fields(sources: MigrationSources) -> tuple[dict[str, Any], list[str]]:
    """Translate a ``MigrationSources`` into a ``_render_toml``-shaped answers
    dict plus a list of pydantic-required field paths that could not be
    inferred.

    Returns ``(answers, missing)``:

    * ``answers``: keys mirror the contract documented on
      :func:`work_journal.cli.init._render_toml` — every key the renderer
      reads unconditionally is always populated, even on a fully-empty
      ``MigrationSources``, with safe schema defaults (``17:30``, ``7``,
      ``UTC``) so the renderer never raises ``KeyError``.
    * ``missing``: dotted pydantic field paths (``"ado.org"``,
      ``"journal.output_dir"``, ...) for required fields that were absent
      from ``sources``. Callers use :func:`required_fields_satisfied` to
      decide whether to write the emitted answers or fall back to the
      ``init`` wizard.

    Inference rules (per 09-CONTEXT §"Inference & missing-field fallback"):

    * ``journal.output_dir`` is ALWAYS written as the LITERAL template
      ``${OneDriveCommercial}/work-journal`` — never the env-expanded
      absolute path. Resolution happens at runtime in ``Config.load``
      (RESEARCH Pitfall 4 / T-09-09).
    * ``journal.timezone`` is resolved via a lazy ``tzlocal`` import,
      falling back to ``"UTC"`` on any failure — mirrors
      ``init.py:_prompt_timezone``'s default-derivation path.
    * ``schedule.daily_time`` defaults to ``"17:30"`` (PROJECT.md cadence).
    * ``catchup.window_days`` is hardcoded to ``7`` (PROJECT.md hard cap +
      schema default) so the renderer always has an int to serialize.
    """
    answers: dict[str, Any] = {}
    missing: list[str] = []

    # ADO triple — all three are pydantic-required (min_length=1 strings).
    if sources.ado_org:
        answers["ado_org"] = sources.ado_org
    else:
        missing.append("ado.org")
    if sources.ado_project:
        answers["ado_project"] = sources.ado_project
    else:
        missing.append("ado.project")
    if sources.ado_user_email:
        answers["ado_user_email"] = sources.ado_user_email
    else:
        missing.append("ado.user_email")

    # Claude source — enabled iff a sessions_path was discovered on disk.
    answers["claude_enabled"] = bool(sources.claude_sessions_path)
    if sources.claude_sessions_path:
        answers["claude_sessions_path"] = str(sources.claude_sessions_path)

    # Copilot source — same enabled-iff-path-detected pattern.
    answers["copilot_enabled"] = bool(sources.copilot_sessions_path)
    if sources.copilot_sessions_path:
        answers["copilot_sessions_path"] = str(sources.copilot_sessions_path)

    # journal.output_dir — Pitfall 4: ALWAYS write the LITERAL template, not
    # the resolved path. Only the presence of `OneDriveCommercial` gates
    # whether we infer the field at all.
    if sources.onedrive_root:
        answers["journal_output_dir"] = "${OneDriveCommercial}/work-journal"
    else:
        missing.append("journal.output_dir")

    # journal.timezone — lazy tzlocal mirrors init.py:_prompt_timezone (lines
    # 510-517). Pydantic permits omission, but `_render_toml` writes the
    # `timezone = "..."` line unconditionally, so a non-empty string is
    # required to render successfully.
    try:
        import tzlocal  # lazy — keeps the import out of module load time
        tz_name = tzlocal.get_localzone_name() or "UTC"
    except Exception:  # noqa: BLE001 — defensive: any tzlocal failure -> UTC
        tz_name = "UTC"
    answers["journal_timezone"] = tz_name

    # schedule.daily_time — fall back to PROJECT.md cadence default.
    answers["schedule_daily_time"] = sources.schedule_daily_time or "17:30"

    # catchup.window_days — schema default (and PROJECT.md hard cap). Emit
    # explicitly so the renderer never KeyErrors.
    answers["catchup_window_days"] = 7

    return answers, missing


def required_fields_satisfied(missing: list[str]) -> bool:
    """Return ``True`` iff none of the pydantic-required field paths
    (``ado.org``, ``ado.project``, ``ado.user_email``,
    ``journal.output_dir``) appear in ``missing``.

    Per 09-RESEARCH §"Required-fields-satisfied check" — the gate Plan 04's
    ``migrate_v1_if_needed`` consults to decide between writing the inferred
    config and routing to the ``init`` wizard.
    """
    return not (_REQUIRED_FIELD_PATHS & set(missing))


def write_migrated_config(answers: dict[str, Any], target: Path) -> Path:
    """Atomically render ``answers`` to TOML and write to ``target``.

    Delegates entirely to ``cli.init`` helpers — see module docstring on
    the D-05 / T-09-10 pattern lock and why the imports are deferred to
    function scope. ``_write_config_atomic`` resolves its destination via
    ``default_config_path()`` internally; ``target`` here is a sanity-check
    parameter that MUST match — both resolve through ``default_config_path``
    and a mismatch indicates a test setup error or unexpected env drift.

    On any failure inside ``_write_config_atomic`` (``ConfigInvalid`` from
    the final-gate ``Config.load(tmp)`` validation per T-09-07, ``OSError``
    from disk write/rename) the exception propagates unchanged so the
    failure-notify ladder in ``cli/__init__.py:_safe_notify`` routes it
    correctly.

    MIG-03 invariant (see module docstring): this function never opens the
    state file — it only renders TOML and atomic-writes config.toml.
    """
    missing_keys = sorted(_RENDER_TOML_REQUIRED_KEYS - answers.keys())
    if missing_keys:
        raise ValueError(
            f"emit.write_migrated_config: missing answers keys: {missing_keys}"
        )

    # Lazy import — avoids circular dependency once Plan 04 splices
    # `migrate_v1_if_needed` into `Config.load()` (cli.init -> config ->
    # migrate -> cli.init would deadlock at package init).
    from work_journal.cli.init import _render_toml, _write_config_atomic

    rendered = _render_toml(answers)
    path = _write_config_atomic(rendered, validate=True)
    if path != target:
        raise RuntimeError(
            f"emit.write_migrated_config: _write_config_atomic wrote {path!r} "
            f"but caller expected {target!r}; both should resolve via "
            f"default_config_path() — check for env drift."
        )
    log.info(
        "migrate.config_written",
        path=str(path),
        ado_org=answers["ado_org"],
        claude_enabled=answers["claude_enabled"],
        copilot_enabled=answers["copilot_enabled"],
    )
    return path
