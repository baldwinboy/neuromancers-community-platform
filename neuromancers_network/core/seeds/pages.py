"""The code-owned page tree (SEED-6).

Every page a reset must produce is described once in :data:`PAGE_SPECS` and
created by :func:`seed_pages`. The command of the same name delegates here.

Order matters:

1. the default theme is resolved first, because every page references it and a
   missing theme would silently seed unthemed pages;
2. retired slugs are deleted so a stale tree converges without duplicates;
3. page feeds are created (``care-providers`` must own ``pk == 1``);
4. the detail-page tree is reconciled (indexes, templates, generated indexes);
5. every spec in :data:`PAGE_SPECS` is created or updated;
6. the join-the-network marketing page links to the application page;
7. menus are reconciled;
8. detail pages and their records are validated.

Shell pages (their slug is in :data:`SHELL_SLUGS`) never have their body
written: their content is owned by another story (SEED-7, CART-1, BRAND-4).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from wagtail_daisIE.detail_pages.validation import validate_detail_pages
from wagtail_daisIE.menus.models import DaisyUIMenu

from neuromancers_network.core.detail_page_structure import sync_detail_page_structure
from neuromancers_network.core.forms_pages import ConfigurableFormPage
from neuromancers_network.core.models import HomePage
from neuromancers_network.core.models import StandardPage
from neuromancers_network.core.models.pages import DashboardPage
from neuromancers_network.core.models.pages import MeetingIndexPage
from neuromancers_network.core.models.pages import PeerIndexPage
from neuromancers_network.core.models.pages import ProfileIndexPage
from neuromancers_network.core.models.pages import ReviewIndexPage
from neuromancers_network.core.models.pages import SearchPage
from neuromancers_network.core.models.pages import SettingsPage
from neuromancers_network.core.models.pages import TagIndexPage
from neuromancers_network.core.seeds.blocks import audience as _audience
from neuromancers_network.core.seeds.blocks import stream_data
from neuromancers_network.core.seeds.compose import action as _action_value
from neuromancers_network.core.seeds.compose import (
    centered_button as _centered_button_block,
)
from neuromancers_network.core.seeds.compose import header as _header_block
from neuromancers_network.core.seeds.compose import page_button as _page_button
from neuromancers_network.core.seeds.compose import page_link as _link_value
from neuromancers_network.core.seeds.compose import rich_text as _rich_text_block
from neuromancers_network.core.seeds.compose import tab as _tab
from neuromancers_network.core.seeds.compose import tabs as _tabs_block
from neuromancers_network.core.seeds.compose import text as _text_block
from neuromancers_network.core.seeds.compose import url_link as _url_link
from neuromancers_network.core.seeds.feeds import feed_block as _feed_block
from neuromancers_network.core.seeds.feeds import seed_page_feeds
from neuromancers_network.core.seeds.join_the_network.loader import (
    load_join_the_network_seed,
)
from neuromancers_network.meetings.forms_pages import BookingFormPage
from neuromancers_network.meetings.forms_pages import MeetingEditFormPage
from neuromancers_network.meetings.forms_pages import MeetingFormPage
from neuromancers_network.meetings.forms_pages import RefundRequestFormPage
from neuromancers_network.meetings.forms_pages import ReviewFormPage
from neuromancers_network.moderation.models import SupportFormPage

logger = logging.getLogger(__name__)

#: The theme every seeded page is pinned to.
DEFAULT_THEME_NAME = "neuromancers"

#: Slugs that must never exist. ``support`` is a Django route registered before
#: ``wagtail_urls`` in ``config/urls.py``, so a page with that slug is
#: unreachable; the rest are retired UI.
RETIRED_SLUGS: frozenset[str] = frozenset(
    {"meetings", "diary", "explore", "edit-profile", "support"},
)

#: Pages whose content is owned by another story: the seeder creates the page
#: and never writes its body. Sourced from the roadmap's SEED-6 acceptance list.
SHELL_SLUGS: frozenset[str] = frozenset(
    {
        "cart",
        "care-provider-application",
        "care-provider-application-received",
        "privacy-policy",
        "safeguarding",
        "terms",
        "care-provider-agreement",
    },
)


class SeedPageError(RuntimeError):
    """Raised when the page tree cannot be seeded."""


def _default_theme():
    from wagtail_daisIE.models import DaisyUITheme  # noqa: PLC0415

    theme = DaisyUITheme.objects.filter(name=DEFAULT_THEME_NAME).first()
    if theme is None:
        message = (
            f"Seed theme {DEFAULT_THEME_NAME!r} is missing. "
            "Run seed_themes before seed_pages."
        )
        raise SeedPageError(message)
    return theme


@dataclass(frozen=True)
class PageSpec:
    """One page the seeder owns."""

    page_class: type
    slug: str
    title: str
    audience: tuple[str, ...] = ()
    audience_denied: str = "403"
    audience_denied_destination: str = ""


#: Audience keys allowed to open the application page (from PEER-8).
_APPLICATION_AUDIENCE: tuple[str, ...] = (
    "can_apply_as_peer",
    "peer_application_pending",
    "peer_application_additional_information_needed",
    "peer_application_rejected",
)


#: Every page that must exist after a reset. Provider and account pages that
#: predate the roadmap's SEED-6 list are retained unchanged.
PAGE_SPECS: tuple[PageSpec, ...] = (
    # Structure and indexes.
    PageSpec(SearchPage, "search", "Search"),
    PageSpec(ProfileIndexPage, "u", "Members"),
    PageSpec(DashboardPage, "dashboard", "Dashboard"),
    PageSpec(MeetingIndexPage, "sessions", "Sessions"),
    PageSpec(PeerIndexPage, "care-providers", "Care Providers"),
    PageSpec(ReviewIndexPage, "reviews", "Reviews"),
    PageSpec(TagIndexPage, "tags", "Tags"),
    # Marketing and the application shells (copy/fields are SEED-7).
    PageSpec(StandardPage, "join-the-network", "Join the Network"),
    PageSpec(
        ConfigurableFormPage,
        "care-provider-application",
        "Care Provider Application",
        audience=_APPLICATION_AUDIENCE,
        audience_denied="redirect",
        audience_denied_destination="/",
    ),
    PageSpec(
        StandardPage,
        "care-provider-application-received",
        "Care Provider Application Received",
    ),
    # Cart shell (CART-1 owns the feed, icon and body).
    PageSpec(
        StandardPage,
        "cart",
        "Cart",
        audience=("authenticated",),
    ),
    # Legal shells (BRAND-4 owns their copy).
    PageSpec(StandardPage, "privacy-policy", "Privacy Policy"),
    PageSpec(StandardPage, "safeguarding", "Safeguarding"),
    PageSpec(StandardPage, "terms", "Terms"),
    PageSpec(StandardPage, "care-provider-agreement", "Care Provider Agreement"),
    # Forms.
    PageSpec(MeetingFormPage, "create-session", "Create Session"),
    PageSpec(MeetingEditFormPage, "edit-session", "Edit Session"),
    PageSpec(BookingFormPage, "booking", "Book a Session"),
    PageSpec(RefundRequestFormPage, "request-refund", "Request Refund"),
    PageSpec(ReviewFormPage, "write-review", "Write a Review"),
    PageSpec(SupportFormPage, "contact", "Contact"),
    # Account pages retained from the pre-SEED-6 tree.
    PageSpec(
        StandardPage,
        "my-bookings",
        "My Bookings",
        audience=("authenticated",),
    ),
    PageSpec(
        StandardPage,
        "my-reviews",
        "My Reviews",
        audience=("authenticated",),
    ),
    PageSpec(
        StandardPage,
        "my-bookmarks",
        "My Bookmarks",
        audience=("authenticated",),
    ),
    PageSpec(
        StandardPage,
        "provider-bookings",
        "Provider Bookings",
        audience=("has_peer_profile",),
    ),
    PageSpec(
        StandardPage,
        "manage-sessions",
        "Manage Sessions",
        audience=("has_peer_profile",),
        audience_denied="redirect",
        audience_denied_destination="/dashboard/",
    ),
    PageSpec(
        StandardPage,
        "provider-reviews",
        "Provider Reviews",
        audience=("has_peer_profile",),
    ),
)


def _live_home() -> HomePage:
    home = HomePage.objects.live().first()
    if home is None:
        message = "No live HomePage found. Run migrations first."
        raise SeedPageError(message)
    return home


def _child(home: HomePage, slug: str):
    return home.get_children().filter(slug=slug).first()


def _publish(page):
    if not page.live:
        page.save_revision().publish()
    return page


def _apply_audience(page, spec: PageSpec) -> None:
    page.audience = stream_data(
        [{"type": "audience", "value": _audience(list(spec.audience))}],
    )
    page.audience_denied = spec.audience_denied if spec.audience else "403"
    if spec.audience and spec.audience_denied_destination:
        page.audience_denied_destination = stream_data(
            [{"type": "link_url", "value": spec.audience_denied_destination}],
        )
    else:
        page.audience_denied_destination = stream_data([])


def _ensure_page(home: HomePage, spec: PageSpec, theme, *, force: bool):
    """Create or reconcile one spec's page."""
    slug = spec.slug
    existing = _child(home, slug)
    if existing is not None and not isinstance(existing.specific, spec.page_class):
        # A page of a different type owns this slug; replace it.
        logger.info(
            "Replacing page %s of type %s with %s",
            slug,
            type(existing.specific).__name__,
            spec.page_class.__name__,
        )
        existing.delete()
        existing = None

    if existing is None:
        page = spec.page_class(title=spec.title, slug=slug)
        home.add_child(instance=page)
    else:
        page = existing.specific
        if force:
            page.title = spec.title

    if getattr(page, "submission_handler", None) is not None:
        page.submission_handler = "peer_application"

    if force or not page.get_audience_keys():
        _apply_audience(page, spec)

    page.page_theme = theme
    page.save()
    return _publish(page)


def _retire(home: HomePage) -> None:
    """Delete live children whose slugs are retired."""
    for slug in sorted(RETIRED_SLUGS):
        page = _child(home, slug)
        if page is not None:
            logger.info("Deleting retired page %s", slug)
            page.delete()
    SettingsPage.objects.all().delete()


def _ensure_menus(home: HomePage, *, force: bool) -> None:
    pages = {
        slug: _child(home, slug)
        for slug in (
            "sessions",
            "care-providers",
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
                "value": _link_value("Explore the Network", pages["sessions"]),
            },
        )
    if pages.get("join-the-network") is not None:
        nav_items.append(
            {
                "type": "link",
                "value": _link_value(
                    "Join the Network",
                    pages["join-the-network"],
                    audience_keys=["is_not_logged_in", "is_not_peer"],
                ),
            },
        )
    if pages.get("dashboard") is not None:
        nav_items.append(
            {"type": "link", "value": _link_value("Your Account", pages["dashboard"])},
        )
    nav_items.append(
        {
            "type": "link_list",
            "value": {
                "heading": {"text": "Help", "design": {}, "audience": {}},
                "content": [
                    _url_link(
                        "Help Centre",
                        "https://neuromancers.org.uk/about#contact",
                    ),
                    _url_link(
                        "Contact Us",
                        "/contact/",
                    ),
                    _url_link(
                        "Support",
                        "/support/",
                    ),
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
                **_url_link("Sign up", "/signup/", audience_keys=["not_logged_in"]),
                "icon": "user",
            },
        },
    )
    nav_items.append(
        _action_value(
            "account.logout",
            "Sign out",
            audience_keys=["authenticated"],
            icon="arrow-right-start-on-rectangle",
        ),
    )

    footer_links = [_link_value("Home", home)]

    if pages.get("join-the-network") is not None:
        footer_links.append(
            _link_value(
                "Join the Network",
                pages["join-the-network"],
                audience_keys=["is_not_logged_in", "is_not_peer"],
            ),
        )
    if pages.get("my-bookings") is not None:
        footer_links.append(_link_value("My Bookings", pages["my-bookings"]))
    if pages.get("dashboard") is not None:
        footer_links.append(_link_value("Your Account", pages["dashboard"]))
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
                    _url_link(
                        "Help Centre",
                        "https://neuromancers.org.uk/about#contact",
                    ),
                    _url_link("Contact Us", "/contact/"),
                    _url_link("Support", "/support/"),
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
        force=force,
    )
    _ensure_menu("Footer", layout="footer", body=footer_body, force=force)


def _ensure_menu(
    name: str,
    *,
    layout: str,
    body: list,
    branding: list | None = None,
    force: bool,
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


def _ensure_join_the_network_page(
    home: HomePage,
    application_page,
    theme,
    *,
    force: bool,
) -> StandardPage:
    spec = load_join_the_network_seed()["page"]
    page = _child(home, spec["slug"])
    if page is None:
        message = "join-the-network must be created before its body is seeded."
        raise SeedPageError(message)
    page = page.specific
    if not isinstance(page, StandardPage):
        message = "join-the-network must be a StandardPage."
        raise SeedPageError(message)

    if force or not page.body:
        if application_page is None:
            message = "care-provider-application must exist before join-the-network."
            raise SeedPageError(message)
        button = _page_button(spec["button"]["text"], application_page)
        if button is None:
            message = "Could not build the Apply Now button."
            raise SeedPageError(message)
        before_html = spec["before_html"]
        after_html = spec["after_html"].replace(
            "{{ application_url }}",
            application_page.get_url(),
        )
        page.body = stream_data(
            [
                _rich_text_block(before_html),
                _centered_button_block(button),
                _rich_text_block(after_html),
            ],
        )
    page.audience = stream_data(
        [{"type": "audience", "value": _audience(list(spec["audience"]))}],
    )
    page.audience_denied = "redirect"
    page.audience_denied_destination = stream_data(
        [{"type": "link_url", "value": "/dashboard/"}],
    )
    page.page_theme = theme
    page.save_revision().publish()
    return page


def _ensure_home_hero(home: HomePage, *, force: bool) -> None:
    if home.body and not force:
        return
    home.body = stream_data(
        [
            {
                "type": "hero",
                "value": {
                    "overlay": True,
                    "full_width": True,
                    "content": [
                        _header_block("NEUROMANCERS Network"),
                        _text_block("Find and offer online support."),
                    ],
                    "design": {},
                    "alignment": {},
                    "audience": {},
                },
            },
        ],
    )
    home.save_revision().publish()


def _compact(items: list[dict | None]) -> list[dict]:
    return [item for item in items if item is not None]


def _page_body(slug: str) -> list[dict]:  # noqa: PLR0911
    if slug == "sessions":
        return [
            _tabs_block(
                [
                    _tab(
                        "Sessions View",
                        "sessions",
                        _compact([_feed_block("sessions")]),
                    ),
                    _tab(
                        "Provider View",
                        "providers",
                        _compact([_feed_block("care-providers")]),
                    ),
                ],
            ),
        ]
    if slug == "my-bookings":
        return _compact(
            [
                _header_block("Upcoming and past bookings"),
                _feed_block("my-bookings"),
                _header_block("Refund requests"),
                _feed_block("my-refunds"),
            ],
        )
    if slug == "my-reviews":
        return _compact([_header_block("Reviews I wrote"), _feed_block("my-reviews")])
    if slug == "my-bookmarks":
        return _compact(
            [
                _header_block("Care providers"),
                _feed_block("bookmarked-care-providers"),
                _header_block("Meetings"),
                _feed_block("bookmarked-meetings"),
            ],
        )
    if slug == "provider-bookings":
        return _compact(
            [
                _header_block("Bookings for your sessions"),
                _feed_block("host-bookings"),
                _header_block("Booking requests"),
                _feed_block("host-requests"),
            ],
        )
    if slug == "manage-sessions":
        home = HomePage.objects.live().first()
        create_page = (
            home.get_children().filter(slug="create-session").first()
            if home is not None
            else None
        )
        return _compact(
            [
                _header_block("Your sessions"),
                _page_button("Create a session", create_page),
                _feed_block("host-meetings"),
            ],
        )
    if slug == "provider-reviews":
        return _compact(
            [
                _header_block("Reviews received"),
                _feed_block("provider-reviews"),
            ],
        )
    return []


def _ensure_page_body(home: HomePage, slug: str, *, force: bool) -> None:
    if slug in SHELL_SLUGS:
        return
    page = _child(home, slug)
    if page is None:
        return
    page = page.specific
    if page.body and not force:
        return
    body = _page_body(slug)
    if not body:
        return
    page.body = stream_data(body)
    page.save_revision().publish()


def _ensure_contact_fields(page, *, force: bool) -> None:
    """Reconcile the contact form's fields."""
    if not force and page.form_fields.exists():
        return
    from neuromancers_network.moderation.models import SupportFormField  # noqa: PLC0415

    page.form_fields.all().delete()
    fields = [
        ("name", "Your Name", "singleline", True, None),
        ("account_email", "Account Email", "email", True, None),
        ("subject", "Subject", "singleline", True, "subject"),
        ("account_type", "Account Type", "dropdown", True, "account_type"),
        ("description", "Description", "multiline", True, "message"),
    ]
    for clean_name, label, field_type, required, model_field in fields:
        SupportFormField.objects.create(
            page=page,
            label=label,
            clean_name=clean_name,
            field_type=field_type,
            required=required,
            model_field=model_field or "",
        )
    account_type_field = page.form_fields.filter(clean_name="account_type").first()
    if account_type_field is not None:
        account_type_field.choices = "Care Provider\nCare Seeker"
        account_type_field.save(update_fields=["choices"])


def seed_pages(*, force: bool = False) -> None:
    """Create or update the code-owned page tree, feeds and menus."""
    home = _live_home()
    theme = _default_theme()

    _retire(home)
    seed_page_feeds(force=force)
    sync_detail_page_structure(home, force=force)

    for spec in PAGE_SPECS:
        _ensure_page(home, spec, theme, force=force)

    application_page = _child(home, "care-provider-application")
    _ensure_join_the_network_page(
        home,
        application_page,
        theme,
        force=force,
    )
    for spec in PAGE_SPECS:
        if spec.page_class is SupportFormPage:
            page = _child(home, spec.slug)
            if page is not None:
                _ensure_contact_fields(page.specific, force=force)
        _ensure_page_body(home, spec.slug, force=force)
    _ensure_home_hero(home, force=force)
    _ensure_menus(home, force=force)
    validate_detail_pages(records=True)


def seed_dashboard(*, force: bool = False) -> None:
    """Create or update the Dashboard body and account feeds."""
    from neuromancers_network.core.management.commands.seed_dashboard import (  # noqa: PLC0415
        seed_dashboard as _seed_dashboard,
    )

    _seed_dashboard(force=force)


def seed_forms(*, force: bool = False) -> None:
    """Create or update the seeded form pages and their fields.

    Form seeding is part of :func:`seed_pages` until SEED-7 and SEED-8 split it.
    """
    seed_pages(force=force)
