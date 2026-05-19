"""Tests for config-related exception classes (Plan 06-01).

Covers ConfigMissing, ConfigInvalid, MissingEnvVar — all inheriting
WorkJournalError so the failure-notify ladder routes them unchanged.
"""
from __future__ import annotations

import pytest

from work_journal.exceptions import (
    ConfigInvalid,
    ConfigMissing,
    MissingEnvVar,
    WorkJournalError,
)


def test_config_missing_inherits_work_journal_error() -> None:
    err = ConfigMissing("config.toml not found at /some/path")
    assert isinstance(err, WorkJournalError)


def test_config_invalid_inherits_work_journal_error() -> None:
    err = ConfigInvalid("schema validation failed: schema_version")
    assert isinstance(err, WorkJournalError)


def test_missing_env_var_inherits_work_journal_error() -> None:
    err = MissingEnvVar("OneDriveCommercial")
    assert isinstance(err, WorkJournalError)


def test_missing_env_var_exposes_var_name_attribute() -> None:
    err = MissingEnvVar("OneDriveCommercial")
    assert err.var_name == "OneDriveCommercial"


def test_missing_env_var_message_contains_var_name() -> None:
    err = MissingEnvVar("OneDriveCommercial")
    assert "OneDriveCommercial" in str(err)


def test_missing_env_var_is_raisable_and_catchable_as_base() -> None:
    with pytest.raises(WorkJournalError) as exc_info:
        raise MissingEnvVar("MY_VAR")
    assert exc_info.value.var_name == "MY_VAR"
