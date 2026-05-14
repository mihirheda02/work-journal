"""Config loader: reads env vars (optionally seeded from .env) for runtime configuration.

Auth credentials are no longer in our config — `az login` owns them. We only
need the user's Azure DevOps organization slug.

Phase 4 / D-05: `local_tz` is resolved at `from_env()` via `tzlocal.get_localzone()`
so downstream per-day partitioning has a real, DST-aware `ZoneInfo`. Hand-rolling
Windows-registry → IANA mapping is brittle (Pitfall #11); tzlocal is canonical.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from work_journal.exceptions import WorkJournalError


class ConfigError(WorkJournalError):
    """Required config value missing or unresolvable."""


@dataclass(frozen=True)
class Config:
    ado_org: str
    local_tz: ZoneInfo

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "Config":
        env = env if env is not None else dict(os.environ)
        if not env.get("WORK_JOURNAL_ADO_ORG"):
            raise ConfigError(
                "Missing required env var: WORK_JOURNAL_ADO_ORG. "
                "Copy .env.example to .env and set it (e.g. WORK_JOURNAL_ADO_ORG=msazure)."
            )

        # Lazy import so unit tests can monkeypatch `tzlocal.get_localzone`
        # without import-time side effects elsewhere in the code base.
        import tzlocal

        try:
            local_tz = tzlocal.get_localzone()
        except ZoneInfoNotFoundError as e:
            # tzlocal.utils.ZoneInfoNotFoundError subclasses zoneinfo.ZoneInfoNotFoundError,
            # so this single except covers both the stdlib and tzlocal variants (D-06).
            raise ConfigError(
                "Could not resolve local timezone via tzlocal. "
                "On Windows this usually means the IANA tz database is missing — "
                "try `pip install --upgrade tzdata`. "
                "See Phase 4 CONTEXT D-06 for context. "
                f"(underlying error: {e!r})"
            ) from e

        return cls(ado_org=env["WORK_JOURNAL_ADO_ORG"], local_tz=local_tz)


def load_dotenv_if_present(path: Path | None = None) -> dict[str, str]:
    """Parse .env in CWD if present. Returns merged env (existing os.environ wins).

    Stdlib only. Lines like `KEY=value`. Lines starting with `#` or blank are skipped.
    Quoted values (single or double) are unquoted. Does NOT mutate os.environ.
    """
    target = path if path is not None else Path.cwd() / ".env"
    loaded: dict[str, str] = {}
    if target.exists():
        for raw in target.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            val = val.strip()
            if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
                val = val[1:-1]
            loaded[key.strip()] = val
    merged = {**loaded, **os.environ}
    return merged
