"""D-13 drift gate: assert default.toml.template covers every required Config field.

If a future schema addition adds a new required pydantic field but the template
isn't updated, this test fails at PR time and forces the template to track the
schema. Loader-derived fields (`journal_output_dir_resolved`, `local_tz`) are
NOT in the on-disk TOML and are excluded.

Note on sessions_path: claude.sessions_path / copilot.sessions_path are
technically optional at the pydantic level (default=None on the FieldInfo);
the model_validator enforces them iff enabled=true. The template ships
enabled=true defaults so sessions_path is present anyway, but this test only
asserts coverage of pydantic-required fields — conditional model_validator
requirements are out of scope here.
"""
from __future__ import annotations

import importlib.resources
import tomllib
from typing import Any

from pydantic import BaseModel

from work_journal.config import Config

# Loader-populated post-load fields — never appear in TOML.
_POST_LOAD_FIELDS: frozenset[str] = frozenset(
    {"journal_output_dir_resolved", "local_tz"}
)


def _required_field_paths(model: type[BaseModel], prefix: str = "") -> set[str]:
    """Return dotted paths of every required, user-writable field in `model`.

    Recurses into nested BaseModel sections (ado, claude, copilot, etc.).
    Skips loader-populated post-load fields and optional fields (defaults).
    """
    paths: set[str] = set()
    for name, fi in model.model_fields.items():
        if name in _POST_LOAD_FIELDS:
            continue
        dotted = f"{prefix}{name}"
        annotation = fi.annotation
        if isinstance(annotation, type) and issubclass(annotation, BaseModel):
            paths.update(_required_field_paths(annotation, prefix=f"{dotted}."))
            continue
        if fi.is_required():
            paths.add(dotted)
    return paths


def _has(parsed: dict[str, Any], dotted: str) -> bool:
    """Walk `parsed` by dotted path; return True if the leaf key exists."""
    node: Any = parsed
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return False
        node = node[part]
    return True


def test_default_template_covers_every_required_field() -> None:
    template_text = (
        importlib.resources.files("work_journal.resources.config")
        .joinpath("default.toml.template")
        .read_text(encoding="utf-8")
    )
    parsed = tomllib.loads(template_text)
    required = _required_field_paths(Config)
    missing = sorted(p for p in required if not _has(parsed, p))
    assert not missing, (
        f"default.toml.template missing required field(s): {missing}"
    )
