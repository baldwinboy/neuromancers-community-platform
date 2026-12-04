"""SEED-9: navigation and footer labels."""

from __future__ import annotations

from collections.abc import Sequence

import pytest
from wagtail_daisIE.menus.models import DaisyUIMenu

from neuromancers_network.core.models import HomePage
from neuromancers_network.core.seeds.pages import seed_pages
from neuromancers_network.core.seeds.themes import seed_themes

pytestmark = pytest.mark.django_db


def _link_values(value):
    if hasattr(value, "value"):
        yield from _link_values(value.value)
        return
    if isinstance(value, dict):
        if "destination" in value and "text" in value:
            yield value
        for item in value.values():
            yield from _link_values(item)
        return
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        for item in value:
            yield from _link_values(item)


@pytest.fixture
def home() -> HomePage:
    return HomePage.objects.live().first().specific


@pytest.fixture
def seeded(home):
    seed_themes()
    seed_pages()
    return home


def _menu(name):
    if name == "Navigation":
        return DaisyUIMenu.objects.filter(
            name__in=["Navigation", "Main navigation"],
        ).first()
    return DaisyUIMenu.objects.get(name=name)


def _links(menu):
    return list(_link_values(menu.body))


def test_navigation_labels_and_destinations(seeded):
    home = seeded
    links = {link["text"]: link for link in _links(_menu("Navigation"))}

    join = links["Join the Network"]
    assert join["destination"][0].block_type == "link_page"
    assert (
        join["destination"][0].value.pk
        == home.get_children()
        .get(
            slug="join-the-network",
        )
        .pk
    )

    account = links["My Account"]
    assert (
        account["destination"][0].value.pk
        == home.get_children()
        .get(
            slug="dashboard",
        )
        .pk
    )
    assert account["audience"]["audience"] == ["authenticated"]

    assert "Your Account" not in links
    assert "Become A Care Provider" not in links


def test_footer_uses_my_account(seeded):
    home = seeded
    links = {link["text"]: link for link in _links(_menu("Footer"))}
    assert "My Account" in links
    assert "Your Account" not in links
    assert (
        links["My Account"]["destination"][0].value.pk
        == home.get_children()
        .get(
            slug="dashboard",
        )
        .pk
    )


def test_menus_never_point_to_retired_pages(seeded):
    retired = {"meetings", "diary", "explore", "edit-profile"}
    for menu_name in ("Navigation", "Footer"):
        for link in _links(_menu(menu_name)):
            destination = link["destination"][0]
            if destination.block_type != "link_page":
                continue
            assert destination.value.slug not in retired
