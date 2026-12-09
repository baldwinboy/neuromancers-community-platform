"""Seed the navigation and footer menus (SEED-9, BRAND-2).

The menu tree is code-owned so a content reset never leaves dead labels or
links to retired pages.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from neuromancers_network.core.seeds.blocks import stream_data
from neuromancers_network.core.seeds.branding import SITE_NAME
from neuromancers_network.core.seeds.compose import action
from neuromancers_network.core.seeds.compose import link_list
from neuromancers_network.core.seeds.compose import newsletter
from neuromancers_network.core.seeds.compose import page_link
from neuromancers_network.core.seeds.compose import url_link
from neuromancers_network.core.seeds.newsletter import ensure_newsletter_audience

if TYPE_CHECKING:
    from wagtail_daisIE.menus.models import DaisyUIMenu

HELP_CENTRE_URL = "https://help.ourcarenetwork.org"
ABOUT_URL = "https://neuromancers.org.uk/"
BASKET_ICON = "lucide:shopping-basket"


def _child(home, slug: str):
    return home.get_children().filter(slug=slug).first()


def _ensure_menu(
    name: str,
    *,
    layout: str,
    body: list,
    branding: list | None = None,
) -> DaisyUIMenu:
    from wagtail_daisIE.menus.models import DaisyUIMenu  # noqa: PLC0415

    names = [name]
    if name == "Navigation":
        names.append("Main navigation")
    menu = DaisyUIMenu.objects.filter(name__in=names).order_by("pk").first()
    if menu is None:
        menu = DaisyUIMenu(name=name, layout=layout)
    menu.name = name
    menu.layout = layout
    menu.body = stream_data(body)
    if branding is not None:
        menu.branding = stream_data(branding)
    menu.save()
    return menu


def _navigation_items(pages: dict) -> list:
    items = []
    if pages.get("sessions") is not None:
        items.append(
            {
                "type": "link",
                "value": page_link("Explore Network", pages["sessions"]),
            },
        )
    if pages.get("join-the-network") is not None:
        items.append(
            {
                "type": "link",
                "value": page_link(
                    "Join the Network",
                    pages["join-the-network"],
                    audience_keys=["is_not_logged_in", "is_not_peer"],
                ),
            },
        )
    if pages.get("dashboard") is not None:
        items.append(
            {
                "type": "link",
                "value": page_link(
                    "My Account",
                    pages["dashboard"],
                    audience_keys=["authenticated"],
                ),
            },
        )
    if pages.get("notifications") is not None:
        items.append(
            {
                "type": "link",
                "value": page_link(
                    "Notifications",
                    pages["notifications"],
                    audience_keys=["authenticated"],
                ),
            },
        )
    if pages.get("cart") is not None:
        items.append(
            {
                "type": "link",
                "value": page_link(
                    "",
                    pages["cart"],
                    audience_keys=["authenticated"],
                    icon=BASKET_ICON,
                    icon_after=False,
                    label="Cart",
                ),
            },
        )

    help_items = [url_link("Help Centre", HELP_CENTRE_URL)]
    if pages.get("contact") is not None:
        help_items.append(page_link("Contact Us", pages["contact"]))
    help_items.append(
        url_link("Support", "/support/", audience_keys=["authenticated"]),
    )
    items.append(link_list("Help", help_items))
    items.append(
        {
            "type": "link",
            "value": {
                **url_link("Sign up", "/signup/", audience_keys=["not_logged_in"]),
                "icon": "user",
            },
        },
    )
    items.append(
        action(
            "account.logout",
            "Sign out",
            audience_keys=["authenticated"],
            icon="arrow-right-start-on-rectangle",
        ),
    )
    return items


def _footer_items(home, pages: dict, audience) -> list:
    about_links = [page_link("Home", home)]
    about_links.append(url_link("About NEUROMANCERS", ABOUT_URL))
    if pages.get("join-the-network") is not None:
        about_links.append(
            page_link(
                "Join the Network",
                pages["join-the-network"],
                audience_keys=["is_not_logged_in", "is_not_peer"],
            ),
        )

    explore_links = []
    if pages.get("sessions") is not None:
        explore_links.append(page_link("Explore Network", pages["sessions"]))
    if pages.get("my-bookings") is not None:
        explore_links.append(page_link("My Bookings", pages["my-bookings"]))
    if pages.get("dashboard") is not None:
        explore_links.append(
            page_link(
                "My Account",
                pages["dashboard"],
                audience_keys=["authenticated"],
            ),
        )

    legal_links = []
    if pages.get("terms") is not None:
        legal_links.append(page_link("Terms", pages["terms"]))
    if pages.get("safeguarding") is not None:
        legal_links.append(page_link("Safeguarding", pages["safeguarding"]))
    if pages.get("privacy-policy") is not None:
        legal_links.append(page_link("Privacy policy", pages["privacy-policy"]))

    return [
        link_list("About", about_links),
        link_list("Explore", explore_links),
        link_list("Legal", legal_links),
        newsletter(audience, audience_keys=["is_not_newsletter_subscriber"]),
    ]


def _branding(home) -> list:
    return [
        {
            "type": "branding",
            "value": {
                "logo": {},
                "logo_after": False,
                "wordmark": {
                    "text": SITE_NAME,
                    "design": {},
                    "audience": {},
                },
                "destination": [{"type": "link_page", "value": home}],
                "open_in_new_tab": False,
                "design": {},
                "audience": {},
            },
        },
    ]


def seed_menus(home, *, force: bool = False) -> None:
    """Create or update the Main navigation and Footer menus."""
    pages = {
        slug: _child(home, slug)
        for slug in (
            "sessions",
            "join-the-network",
            "my-bookings",
            "dashboard",
            "notifications",
            "contact",
            "care-providers",
            "cart",
            "privacy-policy",
            "safeguarding",
            "terms",
        )
    }
    audience = ensure_newsletter_audience()

    _ensure_menu(
        "Navigation",
        layout="navbar",
        body=_navigation_items(pages),
        branding=_branding(home),
    )
    _ensure_menu(
        "Footer",
        layout="footer",
        body=_footer_items(home, pages, audience),
    )


__all__ = ["seed_menus"]
