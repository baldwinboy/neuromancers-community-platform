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
written: their content is owned by another story.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from wagtail_daisIE.detail_pages.validation import validate_detail_pages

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
from neuromancers_network.core.models.pages import TagIndexPage
from neuromancers_network.core.seeds.blocks import audience as _audience
from neuromancers_network.core.seeds.blocks import content_column
from neuromancers_network.core.seeds.blocks import stream_data
from neuromancers_network.core.seeds.branding import SITE_NAME
from neuromancers_network.core.seeds.branding import seed_brand_identity
from neuromancers_network.core.seeds.cart.loader import load_cart_seed
from neuromancers_network.core.seeds.compose import action as _action_block
from neuromancers_network.core.seeds.compose import action_form as _action_form
from neuromancers_network.core.seeds.compose import header as _header_block
from neuromancers_network.core.seeds.compose import layout_item as _layout_item
from neuromancers_network.core.seeds.compose import page_button as _page_button
from neuromancers_network.core.seeds.compose import rich_text as _rich_text_block
from neuromancers_network.core.seeds.compose import text as _text_block
from neuromancers_network.core.seeds.feeds import feed_block as _feed_block
from neuromancers_network.core.seeds.feeds import seed_page_feeds
from neuromancers_network.core.seeds.forms import FORM_BODY_SLUGS
from neuromancers_network.core.seeds.forms import seed_form_pages
from neuromancers_network.core.seeds.home.loader import load_home_seed
from neuromancers_network.core.seeds.join_the_network.loader import (
    load_join_the_network_seed,
)
from neuromancers_network.core.seeds.legal.loader import load_legal_pages
from neuromancers_network.core.seeds.markdown import markdown_to_blocks
from neuromancers_network.core.seeds.menus import seed_menus
from neuromancers_network.meetings.forms_pages import BookingFormPage
from neuromancers_network.meetings.forms_pages import MeetingEditFormPage
from neuromancers_network.meetings.forms_pages import MeetingFormPage
from neuromancers_network.meetings.forms_pages import RefundRequestFormPage
from neuromancers_network.meetings.forms_pages import ReviewFormPage
from neuromancers_network.moderation.models import SupportFormPage

logger = logging.getLogger(__name__)
_STREAM_TUPLE_ARITY = 2

#: The theme every seeded page is pinned to.
DEFAULT_THEME_NAME = "neuromancers"
#: Explicit marker for the one home paragraph that is centred by the seed.
HOME_CENTER_FIRST_PARAGRAPH = "Your all-in-one stop"

#: Slugs that must never exist. ``support`` is a Django route registered before
#: ``wagtail_urls`` in ``config/urls.py``, so a page with that slug is
#: unreachable; the rest are retired UI.
RETIRED_SLUGS: frozenset[str] = frozenset(
    {"meetings", "diary", "explore", "edit-profile", "settings", "support"},
)

#: Pages whose content is owned by another story: the seeder creates the page
#: and never writes its body.
SHELL_SLUGS: frozenset[str] = frozenset()

#: Slugs whose bodies come from the legal Markdown seed files.
LEGAL_SLUGS: frozenset[str] = frozenset(
    {
        "care-provider-agreement",
        "privacy-policy",
        "safeguarding",
        "terms",
    },
)

#: Pages whose body is written by another module or story.
BODY_OWNED_ELSEWHERE: frozenset[str] = (
    SHELL_SLUGS
    | FORM_BODY_SLUGS
    | {
        "join-the-network",
        "dashboard",
    }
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
    PageSpec(
        StandardPage,
        "notifications",
        "Notifications",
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


def ensure_home_page() -> HomePage:
    """Return the live home page, creating it under the Wagtail root if needed."""
    from wagtail.models import Page  # noqa: PLC0415

    home = HomePage.objects.live().first()
    if home is not None:
        return home

    home = HomePage.objects.first()
    if home is not None:
        home.live = True
        home.save(update_fields=["live"])
        home.save_revision().publish()
        return home

    root = Page.objects.filter(depth=1).first()
    if root is None:
        message = "No Wagtail root page; run migrations first."
        raise SeedPageError(message)

    welcome = Page.objects.filter(depth=2, slug="home").first()
    if welcome is not None:
        welcome.slug = "welcome-page"
        welcome.live = False
        welcome.save(update_fields=["slug", "live"])

    home = HomePage(title=SITE_NAME, slug="home", live=True)
    root.add_child(instance=home)
    home.save_revision().publish()
    return home


def _child(home: HomePage, slug: str):
    return home.get_children().filter(slug=slug).first()


def _page_for_link(home: HomePage, slug: str):
    page = _child(home, slug)
    if page is None:
        message = f"Seed content links to a missing page: {slug!r}."
        raise SeedPageError(message)
    return page.specific


def _publish(page):
    if not page.live:
        page.save_revision().publish()
    return page


def _canonical_stream(value):
    if isinstance(value, dict):
        return {
            key: _canonical_stream(item) for key, item in value.items() if key != "id"
        }
    if (
        isinstance(value, tuple)
        and len(value) == _STREAM_TUPLE_ARITY
        and isinstance(value[0], str)
    ):
        return {"type": value[0], "value": _canonical_stream(value[1])}
    if isinstance(value, (list, tuple)):
        return [_canonical_stream(item) for item in value]
    return value


def _stream_matches(value, raw_blocks) -> bool:
    raw = getattr(value, "raw_data", value)
    current = list(raw) if raw else []
    return _canonical_stream(current) == _canonical_stream(
        stream_data(raw_blocks),
    )


def _audience_blocks(spec: PageSpec) -> list[dict]:
    return [{"type": "audience", "value": _audience(list(spec.audience))}]


def _audience_denied_destination_blocks(spec: PageSpec) -> list[dict]:
    if spec.audience and spec.audience_denied_destination:
        return [{"type": "link_url", "value": spec.audience_denied_destination}]
    return []


def _apply_audience(page, spec: PageSpec) -> bool:
    changed = False
    audience_blocks = _audience_blocks(spec)
    if not _stream_matches(page.audience, audience_blocks):
        page.audience = stream_data(audience_blocks)
        changed = True
    denied = spec.audience_denied if spec.audience else "403"
    if page.audience_denied != denied:
        page.audience_denied = denied
        changed = True
    destination_blocks = _audience_denied_destination_blocks(spec)
    if not _stream_matches(page.audience_denied_destination, destination_blocks):
        page.audience_denied_destination = stream_data(destination_blocks)
        changed = True
    return changed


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
        if getattr(page, "submission_handler", None) is not None:
            page.submission_handler = "peer_application"
        _apply_audience(page, spec)
        page.page_theme = theme
        page.save()
        return _publish(page)

    page = existing.specific
    if force:
        page.title = spec.title
        if getattr(page, "submission_handler", None) is not None:
            page.submission_handler = "peer_application"
        _apply_audience(page, spec)
        page.page_theme = theme
        page.save()
        return _publish(page)

    changed = False
    if (
        getattr(page, "submission_handler", None) is not None
        and page.submission_handler != "peer_application"
    ):
        page.submission_handler = "peer_application"
        changed = True
    if not page.get_audience_keys():
        changed = _apply_audience(page, spec) or changed
    if page.page_theme_id != theme.pk:
        page.page_theme = theme
        changed = True
    if changed:
        page.save()
    return _publish(page)


def _retire(home: HomePage) -> None:
    """Delete live children whose slugs are retired."""
    for slug in sorted(RETIRED_SLUGS):
        page = _child(home, slug)
        if page is not None:
            logger.info("Deleting retired page %s", slug)
            page.delete()


def _ensure_join_the_network_page(  # noqa: C901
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

    changed = False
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
        body_blocks = [
            content_column(
                [
                    _rich_text_block(before_html),
                    button,
                    _rich_text_block(after_html),
                ],
            ),
        ]
        if force or not _stream_matches(page.body, body_blocks):
            page.body = stream_data(body_blocks)
            changed = True
    audience_blocks = [
        {"type": "audience", "value": _audience(list(spec["audience"]))},
    ]
    if not _stream_matches(page.audience, audience_blocks):
        page.audience = stream_data(audience_blocks)
        changed = True
    if page.audience_denied != "redirect":
        page.audience_denied = "redirect"
        changed = True
    destination_blocks = [{"type": "link_url", "value": "/dashboard/"}]
    if not _stream_matches(page.audience_denied_destination, destination_blocks):
        page.audience_denied_destination = stream_data(destination_blocks)
        changed = True
    if page.page_theme_id != theme.pk:
        page.page_theme = theme
        changed = True
    if force or changed or not page.live:
        page.save_revision().publish()
    return page


def _home_body(home: HomePage) -> list[dict]:
    """Return the agreed home body: marquee first, then one content column."""
    spec = load_home_seed()
    blocks = markdown_to_blocks(
        spec["body"],
        resolve_page=lambda slug: _page_for_link(home, slug),
    )
    if not blocks or blocks[0].get("type") != "header":
        message = "The home content must start with a level-one heading."
        raise SeedPageError(message)

    marquee_text = str(blocks[0]["value"].get("text", "")).strip()
    if not marquee_text:
        message = "The home marquee text is empty."
        raise SeedPageError(message)

    content = blocks[1:]
    if content and content[0].get("type") == "rich_text":
        first_value = content[0]["value"]
        if HOME_CENTER_FIRST_PARAGRAPH in str(first_value.get("text", "")):
            first_value["design"] = {"typography": {"text_align": "text-center"}}

    marquee = {
        "type": "marquee",
        "value": {
            "content": [_text_block(marquee_text)],
            "repeat": True,
            "reverse": False,
            "direction": "horizontal",
            "pause_on_click": False,
            "pause_on_hover": False,
            "design": {},
            "alignment": {},
            "audience": {},
        },
    }
    return [marquee, content_column(content)]


def _ensure_home_body(home: HomePage, *, force: bool) -> None:
    changed = False
    if force or not home.body:
        body_blocks = _home_body(home)
        if force or not _stream_matches(home.body, body_blocks):
            home.body = stream_data(body_blocks)
            changed = True
    if not _stream_matches(home.page_background, []):
        home.page_background = stream_data([])
        changed = True
    if force or changed or not home.live:
        home.save_revision().publish()


def _compact(items: list[dict | None]) -> list[dict]:
    return [item for item in items if item is not None]


def _cart_body_blocks() -> list[dict]:
    """Return the code-owned cart body: feed, copy and currency-gated Pay All."""
    spec = load_cart_seed()
    blocks: list[dict | None] = []
    for item in spec["blocks"]:
        if item["type"] == "header":
            blocks.append(_header_block(item["text"]))
        elif item["type"] == "text":
            blocks.append(_text_block(item["text"]))
        elif item["type"] == "feed":
            blocks.append(_feed_block(item["feed"]))
        else:
            button = _action_block(item["action"], item["button_text"])
            blocks.append(
                _layout_item([button], audience_keys=[item["audience"]]),
            )
    return _compact(blocks)


def _page_body_blocks(slug: str) -> list[dict]:  # noqa: C901, PLR0911
    if slug in {"u", "care-providers", "reviews", "tags"}:
        titles = {
            "u": "Members",
            "care-providers": "Care Providers",
            "reviews": "Reviews",
            "tags": "Tags",
        }
        return [_header_block(titles[slug])]
    if slug == "cart":
        return _cart_body_blocks()
    if slug == "notifications":
        return _compact(
            [
                _header_block("Notifications"),
                _action_block(
                    "notifications.mark_all_read",
                    "Mark all as read",
                ),
                _feed_block("notifications"),
                _header_block("Notification settings"),
                _action_form("settings.notifications", "Save notifications"),
            ],
        )
    if slug == "sessions":
        return _compact(
            [
                _header_block("Sessions"),
                _feed_block("sessions"),
                _header_block("Care Providers"),
                _feed_block("care-providers"),
            ],
        )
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


def _page_body(slug: str) -> list[dict]:
    """Return one content column, or no body when the page has no editorial copy."""
    blocks = _page_body_blocks(slug)
    return [content_column(blocks)] if blocks else []


def _ensure_page_body(home: HomePage, slug: str, *, force: bool) -> None:
    if slug in BODY_OWNED_ELSEWHERE:
        return
    page = _child(home, slug)
    if page is None:
        return
    page = page.specific
    if page.body and not force:
        return
    if slug in LEGAL_SLUGS:
        spec = load_legal_pages()[slug]
        body = [
            content_column(
                markdown_to_blocks(
                    spec["body"],
                    resolve_page=lambda target: _page_for_link(home, target),
                ),
            ),
        ]
    else:
        body = _page_body(slug)
    if not body:
        return
    page.body = stream_data(body)
    page.save_revision().publish()


def seed_pages(*, force: bool = False) -> None:
    """Create or update the code-owned page tree, feeds and menus."""
    home = ensure_home_page()
    seed_brand_identity(home)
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
    seed_form_pages(home, force=force)
    for spec in PAGE_SPECS:
        _ensure_page_body(home, spec.slug, force=force)
    _ensure_home_body(home, force=force)
    seed_menus(home, force=force)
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
