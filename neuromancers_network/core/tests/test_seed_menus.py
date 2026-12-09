"""SEED-9 / BRAND-2: navigation and footer labels."""

from __future__ import annotations

from collections.abc import Sequence

import pytest
from wagtail_daisIE.menus.models import DaisyUIMenu
from wagtail_daisIE.notifications.models import Audience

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


def _link_list_blocks(menu):
    return [item for item in menu.body if item.block_type == "link_list"]


def _link_list_entries(menu):
    return [
        (
            item.value["heading"]["text"],
            [(link["text"], link["destination"][0]) for link in item.value["content"]],
        )
        for item in _link_list_blocks(menu)
    ]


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


def _links_by_text(menu):
    return {link["text"]: link for link in _links(menu)}


def _page_slug(link):
    destination = link["destination"][0]
    assert destination.block_type == "link_page"
    return destination.value.slug


def _page_slugs(links):
    return [
        destination.value.slug
        for _text, destination in links
        if destination.block_type == "link_page"
    ]


def test_navigation_labels_and_destinations(seeded):
    links = _links_by_text(_menu("Navigation"))

    assert _page_slug(links["Explore Network"]) == "sessions"
    assert _page_slug(links["Join the Network"]) == "join-the-network"
    assert _page_slug(links["My Account"]) == "dashboard"
    assert links["Join the Network"]["audience"]["audience"] == [
        "is_not_logged_in",
        "is_not_peer",
    ]
    assert links["My Account"]["audience"]["audience"] == ["authenticated"]
    assert "Explore the Network" not in links


def test_navigation_has_authenticated_notifications_link(seeded):
    links = _links_by_text(_menu("Navigation"))

    assert _page_slug(links["Notifications"]) == "notifications"
    assert links["Notifications"]["audience"]["audience"] == ["authenticated"]


def test_navigation_help_and_contact(seeded):
    links = _links_by_text(_menu("Navigation"))
    help_destination = links["Help Centre"]["destination"][0]
    assert help_destination.block_type == "link_url"
    assert help_destination.value == "https://help.ourcarenetwork.org"
    assert _page_slug(links["Contact Us"]) == "contact"


def test_navigation_help_links_to_support(seeded):
    help_list = next(
        item
        for item in _link_list_blocks(_menu("Navigation"))
        if item.value["heading"]["text"] == "Help"
    )
    support = next(
        link for link in help_list.value["content"] if link["text"] == "Support"
    )
    destination = support["destination"][0]

    assert destination.block_type == "link_url"
    assert destination.value == "/support/"
    assert support["audience"]["audience"] == ["authenticated"]


def test_navigation_has_authenticated_basket_icon(seeded):
    cart = seeded.get_children().get(slug="cart")
    basket = next(
        link for link in _links(_menu("Navigation")) if link.get("label") == "Cart"
    )

    assert basket["text"] == ""
    assert basket["icon"] == "lucide:shopping-basket"
    assert basket["audience"]["audience"] == ["authenticated"]
    assert _page_slug(basket) == "cart"
    assert basket["destination"][0].value.pk == cart.pk


def test_footer_has_exact_link_lists(seeded):
    entries = _link_list_entries(_menu("Footer"))
    assert [heading for heading, _links_ in entries] == ["About", "Explore", "Legal"]

    about, explore, legal = (links for _heading, links in entries)

    assert [text for text, _dest in about] == [
        "Home",
        "About NEUROMANCERS",
        "Join the Network",
    ]
    assert [text for text, _dest in explore] == [
        "Explore Network",
        "My Bookings",
        "My Account",
    ]
    assert [text for text, _dest in legal] == [
        "Terms",
        "Safeguarding",
        "Privacy policy",
    ]

    about_external = about[1][1]
    assert about_external.block_type == "link_url"
    assert about_external.value == "https://neuromancers.org.uk/"

    assert _page_slugs(about) == ["home", "join-the-network"]
    assert _page_slugs(explore) == ["sessions", "my-bookings", "dashboard"]
    assert _page_slugs(legal) == ["terms", "safeguarding", "privacy-policy"]


def test_footer_home_is_in_about_not_explore(seeded):
    entries = dict(_link_list_entries(_menu("Footer")))
    assert "Home" in [text for text, _dest in entries["About"]]
    assert "Home" not in [text for text, _dest in entries["Explore"]]


def test_footer_newsletter_is_last_and_manual(seeded):
    footer = _menu("Footer")
    assert footer.body[-1].block_type == "newsletter"
    value = footer.body[-1].value
    audience = value["target_audience"]
    if not hasattr(audience, "kind"):
        audience = Audience.objects.get(pk=audience)
    assert value["mode"] == "daisie"
    assert audience.kind == "manual"
    assert value["audience"]["audience"] == ["is_not_newsletter_subscriber"]


def test_menus_never_point_to_retired_pages(seeded):
    retired = {"meetings", "diary", "explore", "edit-profile", "privacy"}
    for menu_name in ("Navigation", "Footer"):
        for link in _links(_menu(menu_name)):
            destination = link["destination"][0]
            if destination.block_type != "link_page":
                continue
            assert destination.value.slug not in retired
