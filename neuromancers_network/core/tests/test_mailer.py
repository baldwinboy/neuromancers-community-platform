"""Unconfigured SMTP must raise, never silently drop messages."""

from __future__ import annotations

import pytest
from django.core.mail import EmailMessage
from django.test import override_settings

from neuromancers_network.core.mailer import EmailNotConfiguredError
from neuromancers_network.core.mailer import WagtailEmailBackend

pytestmark = pytest.mark.django_db


@override_settings(EMAIL_HOST="localhost", EMAIL_PORT=25, EMAIL_HOST_USER="")
def test_backend_raises_when_smtp_is_not_configured():
    message = EmailMessage(
        subject="Test",
        body="Body",
        from_email="from@example.com",
        to=["to@example.com"],
    )

    with pytest.raises(EmailNotConfiguredError):
        WagtailEmailBackend().send_messages([message])
