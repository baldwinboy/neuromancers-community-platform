"""Cart feed, currency filter and currency-gated Pay All (CART-1/CART-2)."""

from __future__ import annotations

from collections.abc import Sequence
from http import HTTPStatus

import pytest
from django.urls import reverse
from wagtail_daisIE.feeds.models import Feed

from neuromancers_network.core.models import HomePage
from neuromancers_network.core.seeds.pages import seed_pages
from neuromancers_network.core.seeds.themes import seed_themes
from neuromancers_network.meetings.services import create_booking
from neuromancers_network.meetings.tests.factories import create_meeting
from neuromancers_network.peers.tests.factories import make_peer
from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def seeded():
    home = HomePage.objects.live().first().specific
    seed_themes()
    seed_pages()
    return home


def _by_slug(home: HomePage, slug: str):
    return home.get_children().get(slug=slug).specific


def _walk(value):
    if hasattr(value, "block_type"):
        yield value
        yield from _walk(value.value)
        return
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        for item in value:
            yield from _walk(item)
        return
    if isinstance(value, dict):
        for item in value.values():
            yield from _walk(item)


def test_cart_page_seeds_feed_and_currency_filtered_pay_all(seeded):
    cart = _by_slug(seeded, "cart")
    nodes = list(_walk(cart.body))

    feeds = [node for node in nodes if node.block_type == "feed"]
    assert any(node.value["feed"].name == "unpaid-bookings" for node in feeds)

    actions = [node for node in nodes if node.block_type == "action"]
    assert any(node.value["action"] == "bookings.checkout_all" for node in actions)

    gated = [node for node in nodes if node.block_type == "layout_item"]
    assert any(
        node.value["audience"]["audience"] == ["cart_currency_filtered"]
        for node in gated
    )

    feed = Feed.objects.get(name="unpaid-bookings")
    assert feed.filters
    assert feed.filters[0].value["key"] == "unpaid_bookings:currency"


def test_pay_all_is_visible_only_with_a_currency_filter(seeded, client):
    seeker = UserFactory()
    peer = make_peer()
    create_booking(
        meeting=create_meeting(peer=peer),
        seeker=seeker,
        sessions=[{"requested_duration_minutes": 30}],
    )
    client.force_login(seeker)
    pay_all_url = reverse(
        "wagtail_daisIE_dynamic:action",
        args=["bookings.checkout_all"],
    )

    unfiltered = client.get("/cart/")
    filtered = client.get("/cart/?filter_currency=GBP")

    assert unfiltered.status_code == HTTPStatus.OK
    assert filtered.status_code == HTTPStatus.OK
    assert pay_all_url not in unfiltered.content.decode()
    assert pay_all_url in filtered.content.decode()
