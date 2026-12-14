"""Tests for legal pages seeded from Markdown content."""

from __future__ import annotations

from collections.abc import Sequence
from http import HTTPStatus

import pytest

from neuromancers_network.core.models import HomePage
from neuromancers_network.core.seeds.pages import seed_pages
from neuromancers_network.core.seeds.themes import seed_themes

pytestmark = pytest.mark.django_db


def _texts(value):
    if hasattr(value, "value"):
        yield from _texts(value.value)
        return
    if hasattr(value, "items"):
        if value.get("text"):
            yield str(value["text"])
        for item in value.values():
            yield from _texts(item)
        return
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        for item in value:
            yield from _texts(item)


@pytest.fixture
def home() -> HomePage:
    return HomePage.objects.live().first().specific


@pytest.fixture
def seeded(home):
    seed_themes()
    seed_pages(force=True)
    return home


def _page(home, slug):
    return home.get_children().get(slug=slug).specific


def test_legal_pages_are_live_public_and_content_backed(seeded):
    for slug in (
        "care-provider-agreement",
        "privacy-policy",
        "safeguarding",
        "terms",
    ):
        page = _page(seeded, slug)
        assert page.live, slug
        assert page.get_audience_keys() == [], slug
        assert page.body, slug
        assert page.body[0].block_type == "column", slug


def test_privacy_keeps_legal_entity_and_links(seeded):
    text = " ".join(_texts(_page(seeded, "privacy-policy").body))
    assert "NEUROMANCERS CIC" in text
    assert "feedback@neuromancers.co.uk" in text


def test_terms_links_to_privacy_policy(seeded):
    text = " ".join(_texts(_page(seeded, "terms").body))
    assert 'href="/privacy-policy"' in text
    assert "NEUROMANCERS CIC" in text


def test_legal_pages_render(seeded, client):
    for path in ("/privacy-policy/", "/safeguarding/", "/terms/"):
        response = client.get(path)
        assert response.status_code == HTTPStatus.OK, path
