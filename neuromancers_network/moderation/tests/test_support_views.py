"""SUP-3 and SUP-5: member support list and thread behaviour."""

from __future__ import annotations

import logging
from datetime import timedelta
from http import HTTPStatus

import pytest
from django.urls import reverse
from django.utils import timezone
from wagtail_daisIE.feeds.models import Feed

from neuromancers_network.core.seeds.feeds import seed_page_feeds
from neuromancers_network.moderation.models import SupportMessage
from neuromancers_network.moderation.models import SupportTicket
from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def support_feed():
    seed_page_feeds(force=True)
    return Feed.objects.get(name="support-tickets")


def _ticket(reporter, **kwargs):
    return SupportTicket.objects.create(reporter=reporter, **kwargs)


def test_list_requires_login(client):
    response = client.get(reverse("support_ticket_list"))

    assert response.status_code == HTTPStatus.FOUND
    assert "login" in response["Location"]


def test_detail_requires_login(client):
    ticket = _ticket(UserFactory(), subject="Mine")

    response = client.get(reverse("support_ticket_detail", args=[ticket.pk]))

    assert response.status_code == HTTPStatus.FOUND
    assert "login" in response["Location"]


def test_member_list_only_contains_own_tickets(client, support_feed):
    member = UserFactory()
    other = UserFactory()
    _ticket(member, subject="My issue")
    _ticket(other, subject="Other issue")
    client.force_login(member)

    response = client.get(reverse("support_ticket_list"))

    content = response.content.decode()
    assert "My issue" in content
    assert "Other issue" not in content


def test_staff_list_contains_all_tickets(client, support_feed):
    staff = UserFactory(is_staff=True)
    _ticket(staff, subject="Staff issue")
    _ticket(UserFactory(), subject="Member issue")
    client.force_login(staff)

    response = client.get(reverse("support_ticket_list"))

    content = response.content.decode()
    assert "Staff issue" in content
    assert "Member issue" in content


def test_member_cannot_open_another_members_ticket(client):
    member = UserFactory()
    other_ticket = _ticket(UserFactory(), subject="Other issue")
    client.force_login(member)

    response = client.get(
        reverse("support_ticket_detail", args=[other_ticket.pk]),
    )

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_staff_can_open_any_ticket(client):
    staff = UserFactory(is_staff=True)
    ticket = _ticket(UserFactory(), subject="Member issue")
    client.force_login(staff)

    response = client.get(reverse("support_ticket_detail", args=[ticket.pk]))

    assert response.status_code == HTTPStatus.OK


def test_member_reply_creates_support_message(client):
    member = UserFactory()
    ticket = _ticket(member, subject="Mine", message="Opening")
    client.force_login(member)

    response = client.post(
        reverse("support_ticket_detail", args=[ticket.pk]),
        {"body": "Member reply"},
    )

    assert response.status_code == HTTPStatus.FOUND
    message = SupportMessage.objects.get(ticket=ticket)
    assert message.author == member
    assert message.body == "Member reply"
    assert message.is_staff is False


def test_blank_reply_creates_nothing(client):
    member = UserFactory()
    ticket = _ticket(member, subject="Mine")
    client.force_login(member)

    response = client.post(
        reverse("support_ticket_detail", args=[ticket.pk]),
        {"body": "   "},
    )

    assert response.status_code == HTTPStatus.FOUND
    assert not SupportMessage.objects.filter(ticket=ticket).exists()


def test_staff_reply_is_marked_staff(client):
    staff = UserFactory(is_staff=True)
    ticket = _ticket(UserFactory(), subject="Member issue")
    client.force_login(staff)

    client.post(
        reverse("support_ticket_detail", args=[ticket.pk]),
        {"body": "Staff reply"},
    )

    message = SupportMessage.objects.get(ticket=ticket)
    assert message.author == staff
    assert message.is_staff is True


def test_detail_shows_opening_message_before_replies(client):
    member = UserFactory()
    ticket = _ticket(member, subject="Mine", message="Opening")
    first = SupportMessage.objects.create(
        ticket=ticket,
        author=member,
        body="First reply",
    )
    second = SupportMessage.objects.create(
        ticket=ticket,
        author=member,
        body="Second reply",
        is_staff=False,
    )
    client.force_login(member)

    response = client.get(reverse("support_ticket_detail", args=[ticket.pk]))

    content = response.content.decode()
    assert content.index("Opening") < content.index(first.body)
    assert content.index(first.body) < content.index(second.body)


def test_detail_matches_admin_message_order(client):
    member = UserFactory()
    ticket = _ticket(member, subject="Mine")
    first = SupportMessage.objects.create(ticket=ticket, author=member, body="First")
    second = SupportMessage.objects.create(ticket=ticket, author=member, body="Second")
    client.force_login(member)

    response = client.get(reverse("support_ticket_detail", args=[ticket.pk]))

    assert list(SupportMessage.objects.filter(ticket=ticket)) == [first, second]
    content = response.content.decode()
    assert content.index(first.body) < content.index(second.body)


def test_load_more_paginates(client, support_feed):
    member = UserFactory()
    base = timezone.now() - timedelta(days=7)
    for index in range(7):
        ticket = _ticket(member, subject=f"Ticket {index}")
        SupportTicket.objects.filter(pk=ticket.pk).update(
            created_at=base + timedelta(minutes=index),
        )
    client.force_login(member)

    first_page = client.get(reverse("support_ticket_list"))
    assert "Load more" in first_page.content.decode()
    assert "Ticket 6" in first_page.content.decode()

    second_page = client.get(reverse("support_ticket_list"), {"page": 2})
    assert "Ticket 0" in second_page.content.decode()

    ajax = client.get(
        reverse("wagtail_daisIE_dynamic:feed_items", args=[support_feed.pk]),
        {"page": 2},
    )
    assert "Ticket 0" in ajax.content.decode()


def test_reply_body_not_logged(client, caplog):
    member = UserFactory()
    ticket = _ticket(member, subject="Mine")
    client.force_login(member)

    with caplog.at_level(logging.INFO):
        client.post(
            reverse("support_ticket_detail", args=[ticket.pk]),
            {"body": "SECRET-REPLY-BODY"},
        )

    assert "SECRET-REPLY-BODY" not in caplog.text
