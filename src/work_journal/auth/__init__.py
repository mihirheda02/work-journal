"""Authentication: `az` CLI shell-out for token acquisition.

Microsoft corp Conditional Access blocks every direct-MSAL flow we tried
(see .planning/phases/01-foundation/01-CONTEXT.md "Pivot — 2026-05-08").
We borrow tokens from the user's `az login` session instead.
"""

from work_journal.auth.az_token import (
    clear_cache,
    get_token,
)
from work_journal.auth.scopes import (
    ADO_RESOURCE,
    GRAPH_RESOURCE,
)
from work_journal.exceptions import AuthExpired

__all__ = [
    "ADO_RESOURCE",
    "AuthExpired",
    "GRAPH_RESOURCE",
    "clear_cache",
    "get_token",
]
