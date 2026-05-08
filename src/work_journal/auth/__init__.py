"""MSAL authentication: device-code bootstrap + silent refresh."""

from work_journal.auth.msal_client import (
    acquire_device_code,
    acquire_silent,
    build_pca,
)
from work_journal.auth.scopes import (
    ADO_RESOURCE_APP_ID,
    ADO_SCOPES,
    ALL_BOOTSTRAP_SCOPES,
    GRAPH_SCOPES,
)

__all__ = [
    "ADO_RESOURCE_APP_ID",
    "ADO_SCOPES",
    "ALL_BOOTSTRAP_SCOPES",
    "GRAPH_SCOPES",
    "acquire_device_code",
    "acquire_silent",
    "build_pca",
]
