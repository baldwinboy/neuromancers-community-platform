"""Query-count guards for the paths covered by the index work."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from django.core.cache import cache

from neuromancers_network.meetings.selectors import review_stats
from neuromancers_network.meetings.selectors import user_requests
from neuromancers_network.meetings.selectors import viewable_bookings
from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    cache.clear()


def test_viewable_bookings_uses_one_query(django_assert_num_queries):
    user = UserFactory()
    request = SimpleNamespace(user=user)

    with django_assert_num_queries(1):
        list(viewable_bookings(request)[:20])


def test_user_requests_uses_one_query(django_assert_num_queries):
    user = UserFactory()
    request = SimpleNamespace(user=user)

    with django_assert_num_queries(1):
        list(user_requests(request)[:20])


def test_review_stats_is_cached_for_repeated_reads(django_assert_num_queries):
    peer = UserFactory()

    review_stats(peer)

    with django_assert_num_queries(0):
        review_stats(peer)
