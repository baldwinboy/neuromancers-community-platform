"""Tests for the seeded feed specifications (SEED-5)."""

from __future__ import annotations

import pytest
from wagtail_daisIE.feeds.models import Feed

from neuromancers_network.core.seeds.blocks import stream_data
from neuromancers_network.core.seeds.feeds import PAGE_FEEDS
from neuromancers_network.core.seeds.feeds import seed_page_feeds

pytestmark = pytest.mark.django_db

NOTIFICATIONS_PAGE_SIZE = 10


def _walk(value):
    if isinstance(value, (list, tuple)):
        for item in value:
            yield from _walk(item)
    elif isinstance(value, dict):
        yield value
        for item in value.values():
            yield from _walk(item)


def test_dynamic_destinations_are_never_static_links():
    """A template expression must be ``link_dynamic``, never ``link_url``."""
    offenders = [
        spec.name
        for spec in PAGE_FEEDS
        for child in _walk(stream_data(spec.item_design()))
        if child.get("type") == "link_url" and "{{" in str(child.get("value"))
    ]

    assert offenders == []


def test_care_providers_has_the_lowest_feed_pk():
    """A reset recreates every feed; care-providers must come first."""
    Feed.objects.all().delete()
    seed_page_feeds(force=True)

    pks = dict(Feed.objects.values_list("name", "pk"))

    assert pks["care-providers"] == min(pks.values())


def test_unpaid_bookings_feed_is_code_owned():
    Feed.objects.create(
        name="unpaid-bookings",
        context_model="unpaid_booking",
        title="Old unpaid bookings",
    )

    seed_page_feeds(force=False)

    feed = Feed.objects.get(name="unpaid-bookings")
    assert feed.context_model == "unpaid_bookings"
    assert feed.title == "Unpaid Bookings"
    assert feed.empty_message == "You have no unpaid bookings."
    assert feed.filters
    assert feed.filters[0].value["key"] == "unpaid_bookings:currency"
    assert "bookings.checkout" in str(feed.item.raw_data)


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


def test_notifications_feed_is_code_owned():
    Feed.objects.create(
        name="notifications",
        context_model="peer_profile",
        title="Old notifications",
    )

    seed_page_feeds(force=False)

    feed = Feed.objects.get(name="notifications")
    assert feed.context_model == "notification"
    assert feed.title == "Notifications"
    assert feed.layout == "list"
    assert feed.page_size == NOTIFICATIONS_PAGE_SIZE
    assert feed.order_by == "-created_at"
    assert feed.empty_message == "You have no notifications yet."
    assert feed.filters
    assert feed.filters[0].value["key"] == "notification:unread"
    assert feed.filters[0].value["label"] == "Unread only"
    item = str(feed.item.raw_data)
    assert "{{ notification.url }}" in item
    assert "notifications.mark_read" in item
    assert "notifications.delete" in item
    assert "{{ notification.pk }}" in item
