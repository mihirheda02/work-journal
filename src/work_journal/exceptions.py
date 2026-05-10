"""Distinct exception classes per remediable failure mode.

Each exception type maps to a specific recovery action surfaced via the
failure-notify ladder.
"""


class WorkJournalError(Exception):
    """Base for all project-specific exceptions."""


class AuthExpired(WorkJournalError):
    """Token acquisition via `az` CLI failed.

    Remediation: run `az login` interactively (or install Azure CLI if missing).
    Triggered when `az account get-access-token` exits non-zero, times out, or
    returns a payload missing `accessToken` — typically because the user's
    refresh token is gone or Conditional Access invalidated the session.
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


class PromptOutputInvalid(WorkJournalError):
    """Copilot CLI returned output that failed parse / schema / citation validation.

    Remediation: inspect logs for `summarize.parse.fail` event; check prompt template
    version drift. Raised when no fenced JSON block is found, JSON parse fails, or
    schema mismatch (missing 'bullets' key, etc.).
    """
