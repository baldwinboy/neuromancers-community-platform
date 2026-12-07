"""SUP-1/SUP-5: support content encryption and admin readability."""

from __future__ import annotations

import pytest
from django.db import connection
from django.test import override_settings

from neuromancers_network.core.crypto import SecretDecryptionError
from neuromancers_network.moderation.models import SupportMessage
from neuromancers_network.moderation.models import SupportTicket
from neuromancers_network.moderation.wagtail_hooks import SupportMessageViewSet
from neuromancers_network.moderation.wagtail_hooks import SupportTicketViewSet
from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

ROTATED_KEY = "rotated-key"


def _raw_ticket_message(pk):
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT message FROM moderation_supportticket WHERE id = %s",
            [pk],
        )
        return cursor.fetchone()[0]


def _raw_message_body(pk):
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT body FROM moderation_supportmessage WHERE id = %s",
            [pk],
        )
        return cursor.fetchone()[0]


def test_new_ticket_message_is_ciphertext_at_rest():
    ticket = SupportTicket.objects.create(
        reporter=UserFactory(),
        subject="Mine",
        message="SECRET-MESSAGE",
    )

    raw = _raw_ticket_message(ticket.pk)

    assert raw.startswith("enc:v1:")
    assert "SECRET-MESSAGE" not in raw
    ticket.refresh_from_db()
    assert ticket.message == "SECRET-MESSAGE"


def test_edited_ticket_message_is_ciphertext_at_rest():
    ticket = SupportTicket.objects.create(
        reporter=UserFactory(),
        subject="Mine",
        message="First",
    )

    ticket.message = "Second"
    ticket.save(update_fields=["message"])

    raw = _raw_ticket_message(ticket.pk)
    assert raw.startswith("enc:v1:")
    ticket.refresh_from_db()
    assert ticket.message == "Second"


def test_new_support_message_body_is_ciphertext_at_rest():
    message = SupportMessage.objects.create(
        ticket=SupportTicket.objects.create(reporter=UserFactory()),
        author=UserFactory(),
        body="SECRET-REPLY",
    )

    raw = _raw_message_body(message.pk)

    assert raw.startswith("enc:v1:")
    assert "SECRET-REPLY" not in raw
    message.refresh_from_db()
    assert message.body == "SECRET-REPLY"


def test_blank_ticket_message_stays_blank():
    ticket = SupportTicket.objects.create(reporter=UserFactory(), subject="Mine")

    assert _raw_ticket_message(ticket.pk) == ""
    ticket.refresh_from_db()
    assert ticket.message == ""


def test_unicode_message_round_trips():
    ticket = SupportTicket.objects.create(
        reporter=UserFactory(),
        subject="Unicode",
        message="Café — naïve — 日本語",
    )
    ticket.refresh_from_db()

    assert ticket.message == "Café — naïve — 日本語"
    assert "Café" not in _raw_ticket_message(ticket.pk)


def test_existing_plaintext_ticket_message_is_readable():
    ticket = SupportTicket.objects.create(
        reporter=UserFactory(),
        subject="Legacy",
        message="Temporary",
    )
    with connection.cursor() as cursor:
        cursor.execute(
            "UPDATE moderation_supportticket SET message = %s WHERE id = %s",
            ["legacy plaintext", ticket.pk],
        )

    ticket.refresh_from_db()

    assert ticket.message == "legacy plaintext"


def test_admin_ticket_form_renders_decrypted_message():
    ticket = SupportTicket.objects.create(
        reporter=UserFactory(),
        subject="Mine",
        message="Visible message",
    )
    form_class = SupportTicketViewSet().get_edit_handler().get_form_class()

    html = form_class(instance=ticket).as_p()

    assert "Visible message" in html
    assert "enc:v1:" not in html


def test_admin_message_form_renders_decrypted_body():
    message = SupportMessage.objects.create(
        ticket=SupportTicket.objects.create(reporter=UserFactory()),
        author=UserFactory(),
        body="Visible reply",
    )
    form_class = SupportMessageViewSet().get_edit_handler().get_form_class()

    html = form_class(instance=message).as_p()

    assert "Visible reply" in html
    assert "enc:v1:" not in html


def test_encrypted_fields_are_not_in_admin_search_fields():
    assert "message" not in SupportTicketViewSet.search_fields
    assert "body" not in SupportMessageViewSet.search_fields


def test_rotating_secret_key_makes_existing_content_unreadable():
    ticket = SupportTicket.objects.create(
        reporter=UserFactory(),
        subject="Mine",
        message="SECRET-MESSAGE",
    )
    message = ticket.message

    with override_settings(SECRET_KEY=ROTATED_KEY) and pytest.raises(
        SecretDecryptionError,
    ):
        assert message != SupportTicket.objects.get(pk=ticket.pk).message
