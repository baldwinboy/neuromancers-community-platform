"""``ensure_superuser`` must not let production bootstrap finish without one."""

from __future__ import annotations

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

CREDENTIAL_ENV = (
    "DJANGO_SUPERUSER_USERNAME",
    "DJANGO_SUPERUSER_EMAIL",
    "DJANGO_SUPERUSER_PASSWORD",
)


def test_require_fails_without_a_superuser_or_credentials(monkeypatch):
    for name in CREDENTIAL_ENV:
        monkeypatch.delenv(name, raising=False)

    with pytest.raises(CommandError, match="DJANGO_SUPERUSER"):
        call_command("ensure_superuser", require=True)


def test_require_passes_when_a_superuser_exists(monkeypatch):
    for name in CREDENTIAL_ENV:
        monkeypatch.delenv(name, raising=False)
    UserFactory(is_superuser=True)

    call_command("ensure_superuser", require=True)
