"""SUP-2: support feed definition, scoping and rendering."""

from __future__ import annotations

from http import HTTPStatus

import pytest
from django.test import Client
from django.test import RequestFactory
from django.urls import reverse
from wagtail_daisIE.feeds.models import Feed

from neuromancers_network.core.seeds.feeds import PAGE_FEEDS
from neuromancers_network.core.seeds.feeds import seed_page_feeds
from neuromancers_network.moderation.models import SupportTicket
from neuromancers_network.moderation.selectors import user_support_tickets
from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def support_feed():
    seed_page_feeds(force=True)
    return Feed.objects.get(name="support-tickets")


def _request_for(user):
    request = RequestFactory().get("/support/")
    request.user = user
    return request


def test_support_feed_spec_is_declared_once():
    specs = [spec for spec in PAGE_FEEDS if spec.name == "support-tickets"]

    assert len(specs) == 1
    spec = specs[0]
    assert spec.context_model == "support_ticket"
    assert spec.title == "Support Tickets"
    assert spec.layout == "list"
    assert spec.empty_message == "You have no support tickets yet."


def test_support_feed_is_code_owned():
    Feed.objects.create(
        name="support-tickets",
        context_model="peer_profile",
        title="Old support feed",
    )

    seed_page_feeds(force=False)

    feed = Feed.objects.get(name="support-tickets")
    assert feed.context_model == "support_ticket"
    assert feed.title == "Support Tickets"
    assert "support_ticket.display_title" in str(feed.item.raw_data)


def test_selector_is_member_scoped():
    member = UserFactory()
    other = UserFactory()
    mine = SupportTicket.objects.create(reporter=member, subject="Mine")
    theirs = SupportTicket.objects.create(reporter=other, subject="Theirs")

    assert list(user_support_tickets(_request_for(member))) == [mine]
    assert list(user_support_tickets(_request_for(other))) == [theirs]


def test_selector_returns_nothing_for_anonymous():
    UserFactory()
    SupportTicket.objects.create(reporter=UserFactory(), subject="Theirs")

    request = RequestFactory().get("/support/")

    assert list(user_support_tickets(request)) == []


def test_selector_preserves_staff_access():
    staff = UserFactory(is_staff=True)
    mine = SupportTicket.objects.create(reporter=staff, subject="Mine")
    theirs = SupportTicket.objects.create(reporter=UserFactory(), subject="Theirs")

    assert set(user_support_tickets(_request_for(staff))) == {mine, theirs}


def test_display_title_uses_subject_or_fallback():
    member = UserFactory()
    titled = SupportTicket.objects.create(reporter=member, subject="Billing issue")
    untitled = SupportTicket.objects.create(reporter=member)

    assert titled.display_title == "Billing issue"
    assert untitled.display_title == f"General enquiry #{untitled.pk}"


def test_get_absolute_url_points_to_member_detail():
    ticket = SupportTicket.objects.create(reporter=UserFactory(), subject="Mine")

    assert ticket.get_absolute_url() == reverse(
        "support_ticket_detail",
        args=[ticket.pk],
    )


def test_support_feed_renders_member_ticket_and_detail_link(
    client,
    support_feed,
):
    member = UserFactory()
    other = UserFactory()
    mine = SupportTicket.objects.create(reporter=member, subject="My issue")
    SupportTicket.objects.create(reporter=other, subject="Other issue")
    client.force_login(member)

    response = client.get(reverse("support_ticket_list"))

    assert response.status_code == HTTPStatus.OK
    content = response.content.decode()
    assert "My issue" in content
    assert "Other issue" not in content
    assert f'href="{reverse("support_ticket_detail", args=[mine.pk])}"' in content


def test_support_feed_does_not_render_message_body(client, support_feed):
    member = UserFactory()
    SupportTicket.objects.create(
        reporter=member,
        subject="Body check",
        message="TOP-SECRET-BODY",
    )
    client.force_login(member)

    response = client.get(reverse("support_ticket_list"))

    assert "TOP-SECRET-BODY" not in response.content.decode()


def test_support_feed_escapes_subject(client, support_feed):
    member = UserFactory()
    SupportTicket.objects.create(
        reporter=member,
        subject="<script>alert(1)</script>",
    )
    client.force_login(member)

    response = client.get(reverse("support_ticket_list"))

    content = response.content.decode()
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in content
    assert "<script>alert(1)</script>" not in content


def test_support_feed_ajax_endpoint_is_scoped(support_feed):
    member = UserFactory()
    other = UserFactory()
    SupportTicket.objects.create(reporter=member, subject="My issue")
    SupportTicket.objects.create(reporter=other, subject="Other issue")
    client = Client()
    client.force_login(member)

    response = client.get(
        reverse("wagtail_daisIE_dynamic:feed_items", args=[support_feed.pk]),
    )

    assert response.status_code == HTTPStatus.OK
    content = response.content.decode()
    assert "My issue" in content
    assert "Other issue" not in content


def test_support_feed_ajax_endpoint_is_empty_for_anonymous(support_feed):
    SupportTicket.objects.create(reporter=UserFactory(), subject="Private issue")

    response = Client().get(
        reverse("wagtail_daisIE_dynamic:feed_items", args=[support_feed.pk]),
    )

    assert response.status_code == HTTPStatus.OK
    assert "Private issue" not in response.content.decode()


def test_support_list_404_when_feed_is_missing(client):
    Feed.objects.filter(name="support-tickets").delete()
    client.force_login(UserFactory())

    response = client.get(reverse("support_ticket_list"))

    assert response.status_code == HTTPStatus.NOT_FOUND
