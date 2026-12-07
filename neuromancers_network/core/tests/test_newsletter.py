"""Tests for newsletter suppression and unsubscribe links."""

from __future__ import annotations

from http import HTTPStatus

import pytest
from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory
from django.urls import reverse
from wagtail_daisIE.notifications.models import Audience
from wagtail_daisIE.notifications.models import AudienceMember

from neuromancers_network.core.newsletter import build_unsubscribe_token
from neuromancers_network.core.newsletter import deactivate_subscriptions_for_email
from neuromancers_network.core.newsletter import is_newsletter_subscriber
from neuromancers_network.core.newsletter import newsletter_audience
from neuromancers_network.core.newsletter import parse_unsubscribe_token
from neuromancers_network.core.newsletter import unsubscribe_url_for_recipient
from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def _request(user=None):
    request = RequestFactory().get("/")
    request.user = user or AnonymousUser()
    return request


def test_anonymous_is_not_a_subscriber():
    assert is_newsletter_subscriber(_request()) is False


def test_active_membership_suppresses_the_signup():
    audience = newsletter_audience()
    AudienceMember.objects.create(audience=audience, email="person@example.com")
    user = UserFactory.create(email="person@example.com")

    assert is_newsletter_subscriber(_request(user)) is True


def test_inactive_membership_does_not_suppress():
    audience = newsletter_audience()
    AudienceMember.objects.create(
        audience=audience,
        email="person@example.com",
        is_active=False,
    )
    user = UserFactory.create(email="person@example.com")

    assert is_newsletter_subscriber(_request(user)) is False


def test_token_round_trip_and_unique_tokens():
    first = build_unsubscribe_token("one@example.com")
    second = build_unsubscribe_token("two@example.com")

    assert first != second
    assert parse_unsubscribe_token(first) == "one@example.com"
    assert parse_unsubscribe_token("not-a-token") is None


def test_provider_returns_a_signed_url():
    url = unsubscribe_url_for_recipient("person@example.com")
    assert "/newsletter/unsubscribe/" in url
    assert "person%40example.com" not in url


def test_unsubscribe_without_login_deactivates_all_matching_memberships(client):
    newsletter = newsletter_audience()
    other = Audience.objects.create(name="Other", kind=Audience.Kind.MANUAL)
    matching = AudienceMember.objects.create(
        audience=newsletter,
        email="person@example.com",
    )
    other_matching = AudienceMember.objects.create(
        audience=other,
        email="person@example.com",
    )
    different = AudienceMember.objects.create(
        audience=newsletter,
        email="different@example.com",
    )

    token = build_unsubscribe_token("person@example.com")
    response = client.get(reverse("newsletter_unsubscribe", args=[token]))

    assert response.status_code == HTTPStatus.OK
    matching.refresh_from_db()
    other_matching.refresh_from_db()
    different.refresh_from_db()
    assert matching.is_active is False
    assert other_matching.is_active is False
    assert different.is_active is True


def test_unsubscribe_deactivates_a_linked_user_membership():
    audience = newsletter_audience()
    user = UserFactory.create(email="person@example.com")
    member = AudienceMember.objects.create(audience=audience, user=user)

    count = deactivate_subscriptions_for_email("person@example.com")

    member.refresh_from_db()
    assert count == 1
    assert member.is_active is False


def test_invalid_token_renders_invalid_page(client):
    response = client.get(reverse("newsletter_unsubscribe", args=["bad-token"]))
    assert response.status_code == HTTPStatus.OK
    assert b"Link expired" in response.content
