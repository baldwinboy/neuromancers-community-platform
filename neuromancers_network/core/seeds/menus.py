"""Seed the navigation and footer menus (SEED-9).

The menu tree is code-owned so a content reset never leaves dead labels or
links to retired pages.
"""

from __future__ import annotations

from wagtail_daisIE.menus.models import DaisyUIMenu

from neuromancers_network.core.seeds.blocks import stream_data
from neuromancers_network.core.seeds.compose import action
from neuromancers_network.core.seeds.compose import page_link
from neuromancers_network.core.seeds.compose import url_link


def _child(home, slug: str):
    return home.get_children().filter(slug=slug).first()


def _ensure_menu(
    name: str,
    *,
    layout: str,
    body: list,
    branding: list | None = None,
) -> DaisyUIMenu:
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


def seed_menus(home, *, force: bool = False) -> None:
    """Create or update the Main navigation and Footer menus."""
    pages = {
        slug: _child(home, slug)
        for slug in (
            "sessions",
            "join-the-network",
            "my-bookings",
            "dashboard",
            "contact",
        )
    }

    nav_items = []
    if pages.get("sessions") is not None:
        nav_items.append(
            {
                "type": "link",
                "value": page_link("Explore the Network", pages["sessions"]),
            },
        )
    if pages.get("join-the-network") is not None:
        nav_items.append(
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
        nav_items.append(
            {
                "type": "link",
                "value": page_link(
                    "My Account",
                    pages["dashboard"],
                    audience_keys=["authenticated"],
                ),
            },
        )
    nav_items.append(
        {
            "type": "link_list",
            "value": {
                "heading": {"text": "Help", "design": {}, "audience": {}},
                "content": [
                    url_link(
                        "Help Centre",
                        "https://neuromancers.org.uk/about#contact",
                    ),
                    url_link("Contact Us", "/contact/"),
                    url_link("Support", "/support/"),
                ],
                "design": {},
                "audience": {},
            },
        },
    )
    nav_items.append(
        {
            "type": "link",
            "value": {
                **url_link("Sign up", "/signup/", audience_keys=["not_logged_in"]),
                "icon": "user",
            },
        },
    )
    nav_items.append(
        action(
            "account.logout",
            "Sign out",
            audience_keys=["authenticated"],
            icon="arrow-right-start-on-rectangle",
        ),
    )

    footer_links = [page_link("Home", home)]
    if pages.get("join-the-network") is not None:
        footer_links.append(
            page_link(
                "Join the Network",
                pages["join-the-network"],
                audience_keys=["is_not_logged_in", "is_not_peer"],
            ),
        )
    if pages.get("my-bookings") is not None:
        footer_links.append(page_link("My Bookings", pages["my-bookings"]))
    if pages.get("dashboard") is not None:
        footer_links.append(
            page_link(
                "My Account",
                pages["dashboard"],
                audience_keys=["authenticated"],
            ),
        )
    footer_body = [
        {
            "type": "link_list",
            "value": {
                "heading": {"text": "Explore", "design": {}, "audience": {}},
                "content": footer_links,
                "design": {},
                "audience": {},
            },
        },
        {
            "type": "link_list",
            "value": {
                "heading": {"text": "Help", "design": {}, "audience": {}},
                "content": [
                    url_link(
                        "Help Centre",
                        "https://neuromancers.org.uk/about#contact",
                    ),
                    url_link("Contact Us", "/contact/"),
                    url_link("Support", "/support/"),
                ],
                "design": {},
                "audience": {},
            },
        },
    ]

    branding = [
        {
            "type": "branding",
            "value": {
                "logo": {},
                "logo_after": False,
                "wordmark": {
                    "text": "NEUROMANCERS Network",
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
    _ensure_menu(
        "Navigation",
        layout="navbar",
        body=nav_items,
        branding=branding,
    )
    _ensure_menu("Footer", layout="footer", body=footer_body)


__all__ = ["seed_menus"]
