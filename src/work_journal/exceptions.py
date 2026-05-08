"""Distinct exception classes per remediable failure mode.

Each exception type maps to a specific recovery action surfaced via the
failure-notify ladder.
"""


class WorkJournalError(Exception):
    """Base for all project-specific exceptions."""


class AuthExpired(WorkJournalError):
    """Cached refresh token failed silent refresh.

    Remediation: run `work-journal bootstrap` interactively.
    Triggered when MSAL `acquire_token_silent` returns None OR a dict
    containing `error` (e.g., `invalid_grant` from Conditional Access revocation).
    """


class StateSchemaMismatch(WorkJournalError):
    """state.json schema_version does not match SCHEMA_VERSION.

    Remediation: delete state.json and re-run `work-journal bootstrap`.
    No silent auto-upgrade per D-03.
    """


class OneDriveOffline(WorkJournalError):
    """%OneDriveCommercial% env var unset OR resolved path inaccessible.

    Remediation: ensure OneDrive client is signed in and synced.
    """


class SummarizerUnavailable(WorkJournalError):
    """Copilot CLI subprocess invocation failed (not on PATH, timeout, non-zero exit).

    Remediation: verify `copilot --version` works in user shell.
    Used by Phase 3 — declared here for stable import path.
    """
