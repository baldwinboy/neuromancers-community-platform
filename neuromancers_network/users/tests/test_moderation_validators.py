"""Moderation controls must fail closed when their settings cannot be read."""

from __future__ import annotations

import pytest
from django.core.exceptions import ValidationError
from django.db import DatabaseError

from neuromancers_network.core.models import ModerationSettings
from neuromancers_network.users.validators import validate_username_not_blocked

pytestmark = pytest.mark.django_db


def test_settings_clean_rejects_an_invalid_regex():
    config = ModerationSettings.load()
    config.username_blocklist_use_regex = True
    config.username_blocklist = "valid\n([invalid"

    with pytest.raises(ValidationError, match="Invalid regular expression"):
        config.full_clean()


def test_blocklist_read_failure_rejects_the_username(monkeypatch):
    def unavailable(cls):
        message = "settings unavailable"
        raise DatabaseError(message)

    monkeypatch.setattr(ModerationSettings, "load", classmethod(unavailable))

    with pytest.raises(ValidationError) as exc:
        validate_username_not_blocked("candidate")

    assert exc.value.code == "moderation_unavailable"
