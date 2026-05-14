"""Distinct exception classes per remediable failure mode.

Each exception type maps to a specific recovery action surfaced via the
failure-notify ladder.
"""
from __future__ import annotations

from datetime import date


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


class RunAborted(WorkJournalError):
    """Phase-4 catch-up loop aborted partway through.

    Wraps the original failing exception (one of the abort classes per
    Phase 4 D-03: SummarizerUnavailable, PromptOutputInvalid, writer OSError,
    or a state-save OSError) with the per-day recovery breadcrumb the notify
    ladder uses to compose a useful message: which day was the last one
    fully written, and which day the next run should retry first.

    `cause` is the raw exception that aborted the loop. `last_completed_day`
    is the most recent date for which `journal/writer.append_day` returned
    successfully and state was saved (None when day 1 itself failed).
    `next_day_to_retry` is the date the loop was about to process / failed on.
    """

    def __init__(
        self,
        *,
        cause: BaseException,
        last_completed_day: date | None,
        next_day_to_retry: date | None,
    ) -> None:
        super().__init__(
            f"run aborted at day {next_day_to_retry} "
            f"due to {type(cause).__name__}: {cause}; "
            f"last completed day was {last_completed_day or 'none'}"
        )
        self.cause = cause
        self.last_completed_day = last_completed_day
        self.next_day_to_retry = next_day_to_retry

    def __str__(self) -> str:  # pragma: no cover - trivial
        return (
            f"run aborted at day {self.next_day_to_retry} "
            f"due to {type(self.cause).__name__}: {self.cause}; "
            f"last completed day was {self.last_completed_day or 'none'}"
        )
