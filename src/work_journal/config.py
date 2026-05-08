"""Config loader: reads env vars (optionally seeded from .env) for tenant/client IDs.

Per RESEARCH Open Question #1: stdlib only, no python-dotenv dep.
.env file is parsed with simple line-by-line stdlib code if present at CWD.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from work_journal.exceptions import WorkJournalError


class ConfigError(WorkJournalError):
    """Required config value missing."""


@dataclass(frozen=True)
class Config:
    tenant_id: str
    client_id: str
    ado_org: str

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "Config":
        env = env if env is not None else dict(os.environ)
        missing = [k for k in ("WORK_JOURNAL_TENANT_ID", "WORK_JOURNAL_CLIENT_ID", "WORK_JOURNAL_ADO_ORG")
                   if not env.get(k)]
        if missing:
            raise ConfigError(
                f"Missing required env vars: {', '.join(missing)}. "
                f"Copy .env.example to .env and fill in values, or set them in the environment."
            )
        return cls(
            tenant_id=env["WORK_JOURNAL_TENANT_ID"],
            client_id=env["WORK_JOURNAL_CLIENT_ID"],
            ado_org=env["WORK_JOURNAL_ADO_ORG"],
        )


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
