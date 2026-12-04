"""Tests for the seeded feed specifications (SEED-5)."""

from __future__ import annotations

import pytest
from wagtail_daisIE.feeds.models import Feed

from neuromancers_network.core.seeds.blocks import stream_data
from neuromancers_network.core.seeds.feeds import PAGE_FEEDS
from neuromancers_network.core.seeds.feeds import seed_page_feeds

pytestmark = pytest.mark.django_db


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
