"""Tests for the seeded feed specifications (SEED-5)."""

from __future__ import annotations

import pytest
from wagtail_daisIE.feeds.models import Feed

from neuromancers_network.core.seeds.blocks import stream_data
from neuromancers_network.core.seeds.feeds import ACCOUNT_FEED_NAMES
from neuromancers_network.core.seeds.feeds import ALL_FEEDS
from neuromancers_network.core.seeds.feeds import GRID
from neuromancers_network.core.seeds.feeds import LIST
from neuromancers_network.core.seeds.feeds import PAGE_FEEDS
from neuromancers_network.core.seeds.feeds import RETIRED_FEED_NAMES

pytestmark = pytest.mark.django_db

#: The bio clamp on the Care Providers card.
CARE_PROVIDER_MAX_LINES = 3

#: The agreed feed set from SEED-5, name to title.
EXPECTED = {
    "care-providers": "Care Providers",
    "sessions": "Sessions",
    "my-bookings": "My Bookings",
    "host-bookings": "Host Bookings",
    "my-refunds": "My Refunds",
    "my-reviews": "My Reviews",
    "provider-reviews": "Provider Reviews",
    "bookmarked-care-providers": "Bookmarked Care Providers",
    "bookmarked-meetings": "Bookmarked Meetings",
    "notifications": "Notifications",
    "host-meetings": "Host Meetings",
    "host-requests": "Host Requests",
    "host-refunds": "Host Refunds",
    "blocked-members": "Blocked Members",
    "peer-application-questions": "Peer Application Questions",
}


def test_feed_set_matches_the_agreed_list():
    names = {spec.name for spec in ALL_FEEDS}

    assert names == set(EXPECTED)


def test_titles_are_title_case_and_match_the_name():
    for spec in ALL_FEEDS:
        assert spec.title == EXPECTED[spec.name]
        assert "-" not in spec.title


def test_care_providers_is_created_first():
    assert PAGE_FEEDS[0].name == "care-providers"


def test_retired_feeds_are_not_seeded():
    names = {spec.name for spec in ALL_FEEDS}

    assert not (names & RETIRED_FEED_NAMES)


def test_dashboard_feeds_are_not_duplicated():
    assert len(ACCOUNT_FEED_NAMES) == len(set(ACCOUNT_FEED_NAMES))
    page_names = {spec.name for spec in PAGE_FEEDS}
    assert set(ACCOUNT_FEED_NAMES) <= page_names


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


def test_listing_feeds_use_grid_and_account_feeds_use_list():
    layouts = {spec.name: spec.layout for spec in PAGE_FEEDS}

    assert layouts["care-providers"] == GRID
    assert layouts["sessions"] == GRID
    assert layouts["my-bookings"] == LIST
    assert layouts["notifications"] == LIST


def test_care_providers_card_has_picture_and_truncation():
    spec = PAGE_FEEDS[0]
    item = stream_data(spec.item_design())

    blocks = [child[0] for child in item]
    assert blocks == ["card"]

    content = item[0][1]["content"]
    types = [child[0] for child in content]
    assert "image" in types
    bio = next(child for child in content if child[0] == "text")
    assert bio[1]["design"]["max_lines"] == CARE_PROVIDER_MAX_LINES


def test_seed_pages_creates_care_providers_as_pk_one():
    from django.core.management import call_command  # noqa: PLC0415

    Feed.objects.all().delete()

    call_command("seed_pages", "--force")

    assert Feed.objects.get(name="care-providers").pk == 1
