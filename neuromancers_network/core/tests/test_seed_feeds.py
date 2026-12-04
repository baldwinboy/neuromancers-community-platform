"""Tests for the seeded feed specifications (SEED-5)."""

from __future__ import annotations

import pytest
from wagtail_daisIE.feeds.models import Feed

from neuromancers_network.core.seeds.blocks import stream_data
from neuromancers_network.core.seeds.feeds import ALL_FEEDS
from neuromancers_network.core.seeds.feeds import GRID
from neuromancers_network.core.seeds.feeds import LIST
from neuromancers_network.core.seeds.feeds import PAGE_FEEDS
from neuromancers_network.core.seeds.feeds import RETIRED_FEED_NAMES
from neuromancers_network.core.seeds.feeds import seed_page_feeds

pytestmark = pytest.mark.django_db

#: The bio clamp on the Care Providers card.
CARE_PROVIDER_MAX_LINES = 3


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


def test_care_providers_card_has_truncated_bio_and_facts():
    spec = PAGE_FEEDS[0]
    item = stream_data(spec.item_design())

    blocks = [child[0] for child in item]
    assert blocks == ["card"]

    content = item[0][1]["content"]
    assert [child[0] for child in content] == [
        "header",
        "text",
        "image",
        "text",
        "text",
        "text",
        "button",
    ]
    bio = content[1]
    assert bio[1]["design"]["max_lines"] == CARE_PROVIDER_MAX_LINES
    image = content[2]
    assert image[1]["image_source"] == "dynamic"
    assert "profile_picture_url" in image[1]["image_expression"]
    # Every card value is a dynamic binding resolved per member.
    assert "{{ peer_profile." in content[0][1]["text"]


def test_care_providers_is_seeded_first():
    """Ordering is the one property of the list the seeder must preserve.

    ``care-providers`` owns the feed sequence, so it must be the first insert
    after a reset and the spec table must keep it at the head.
    """
    assert PAGE_FEEDS[0].name == "care-providers"
    assert not {spec.name for spec in ALL_FEEDS} & RETIRED_FEED_NAMES


def test_feed_items_convert_through_the_streamfield():
    """The item design must survive the real StreamField conversion."""
    for spec in PAGE_FEEDS:
        feed = Feed(
            name=spec.name,
            context_model=spec.context_model,
            title=spec.title,
        )
        feed.item = stream_data(spec.item_design())

        assert len(feed.item) == 1


def test_care_providers_has_the_lowest_feed_pk():
    """A reset recreates every feed; care-providers must come first."""
    Feed.objects.all().delete()
    seed_page_feeds(force=True)

    pks = dict(Feed.objects.values_list("name", "pk"))

    assert pks["care-providers"] == min(pks.values())
