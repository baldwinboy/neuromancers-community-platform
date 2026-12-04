"""Seed the page tree, Dashboard chrome, feeds and detail templates.

Idempotent: existing page content is left untouched unless ``--force`` is
passed, so admin edits are never clobbered by a re-run. Structural chrome
(Settings retirement, index slugs, navigation) is always reconciled.
"""

from __future__ import annotations

from django.core.management.base import BaseCommand
from django.core.management.base import CommandError
from wagtail_daisIE.detail_pages.validation import validate_detail_pages
from wagtail_daisIE.feeds.models import Feed
from wagtail_daisIE.menus.models import DaisyUIMenu

from neuromancers_network.core.detail_page_structure import sync_detail_page_structure
from neuromancers_network.core.forms_pages import ConfigurableFormField
from neuromancers_network.core.forms_pages import ConfigurableFormPage
from neuromancers_network.core.models import HomePage
from neuromancers_network.core.models import StandardPage
from neuromancers_network.core.models.pages import DashboardPage
from neuromancers_network.core.models.pages import SettingsPage
from neuromancers_network.core.seeds.blocks import audience as _audience
from neuromancers_network.core.seeds.blocks import stream_data
from neuromancers_network.core.seeds.compose import action as _action_value
from neuromancers_network.core.seeds.compose import action_form as _action_form_block
from neuromancers_network.core.seeds.compose import (
    centered_button as _centered_button_block,
)
from neuromancers_network.core.seeds.compose import (
    form_field_wrapper as _form_field_wrapper,
)
from neuromancers_network.core.seeds.compose import header as _header_block
from neuromancers_network.core.seeds.compose import page_button as _page_button
from neuromancers_network.core.seeds.compose import page_link as _link_value
from neuromancers_network.core.seeds.compose import rich_text as _rich_text_block
from neuromancers_network.core.seeds.compose import tab as _tab
from neuromancers_network.core.seeds.compose import tabs as _tabs_block
from neuromancers_network.core.seeds.compose import text as _text_block
from neuromancers_network.core.seeds.compose import url_link as _url_link
from neuromancers_network.core.seeds.feeds import PAGE_FEEDS
from neuromancers_network.core.seeds.feeds import FeedSpec
from neuromancers_network.core.seeds.feeds import feed_block as _feed_block
from neuromancers_network.core.seeds.join_the_network.loader import (
    load_join_the_network_seed,
)
from neuromancers_network.core.seeds.peer_application.loader import (
    load_peer_application_seed,
)
from neuromancers_network.meetings.forms_pages import BookingFormPage
from neuromancers_network.meetings.forms_pages import MeetingEditFormPage
from neuromancers_network.meetings.forms_pages import MeetingFormPage
from neuromancers_network.meetings.forms_pages import RefundRequestFormPage
from neuromancers_network.meetings.forms_pages import ReviewFormPage
from neuromancers_network.moderation.models import SupportFormPage
from neuromancers_network.users.forms_pages import ProfileEditFormPage

#: Account/content pages as ``(slug, title)``.
CONTENT_PAGES = [
    ("my-bookings", "My Bookings"),
    ("my-reviews", "My Reviews"),
    ("my-bookmarks", "My Bookmarks"),
]

PROVIDER_PAGES = [
    ("provider-bookings", "Provider Bookings"),
    ("manage-sessions", "Manage Sessions"),
    ("provider-reviews", "Provider Reviews"),
]

FORM_PAGES = [
    (MeetingFormPage, "create-session", "Create Session"),
    (MeetingEditFormPage, "edit-session", "Edit Session"),
    (BookingFormPage, "booking", "Book a Session"),
    (RefundRequestFormPage, "request-refund", "Request Refund"),
    (ReviewFormPage, "write-review", "Write a Review"),
    (ProfileEditFormPage, "edit-profile", "Edit Profile"),
]

#: ``(name, context_model, header, text, url)`` for each feed.
#:
#: The spec table lives in :mod:`neuromancers_network.core.seeds.feeds`. This
#: tuple only exists for callers that still unpack the old five-tuple shape.
FEEDS = [spec.as_legacy_tuple() for spec in PAGE_FEEDS]


def _live_home() -> HomePage:
    home = HomePage.objects.live().first()
    if home is None:
        message = "No live HomePage found. Run migrations first."
        raise CommandError(message)
    return home


def _child(home: HomePage, slug: str):
    return home.get_children().filter(slug=slug).first()


def _publish(page):
    if not page.live:
        page.save_revision().publish()
    return page


def _ensure_content_page(  # noqa: PLR0913
    home: HomePage,
    slug: str,
    title: str,
    *,
    audience: list[str] | None = None,
    audience_denied: str = "403",
    audience_denied_destination: str = "",
    force: bool = False,
):
    existing = _child(home, slug)
    if existing is not None and not force:
        return existing.specific
    if existing is not None:
        existing.delete()
    page = StandardPage(title=title, slug=slug)
    home.add_child(instance=page)
    page.audience = stream_data(
        [{"type": "audience", "value": _audience(audience)}],
    )
    page.audience_denied = audience_denied if audience else ""
    if audience_denied_destination:
        page.audience_denied_destination = stream_data(
            [
                {
                    "type": "link_url",
                    "value": audience_denied_destination,
                },
            ],
        )
    page.save()
    return _publish(page)


def _ensure_dashboard(home: HomePage) -> DashboardPage:
    page = DashboardPage.objects.child_of(home).first()
    if page is None:
        page = DashboardPage(title="Dashboard", slug="dashboard")
        home.add_child(instance=page)
    return _publish(page)


def _ensure_form_page(
    home: HomePage,
    page_class,
    slug: str,
    title: str,
    *,
    force=False,
):
    existing = page_class.objects.child_of(home).first()
    if existing is not None and not force:
        return existing.specific
    if existing is not None:
        existing.delete()
    page = page_class(title=title, slug=slug)
    home.add_child(instance=page)
    return _publish(page)


def _ensure_contact_page(home: HomePage, *, force: bool):
    existing = _child(home, "contact")
    if existing is not None and not force:
        page = existing.specific
    else:
        if existing is not None:
            existing.delete()
        page = SupportFormPage(title="Contact", slug="contact")
        home.add_child(instance=page)
        page = _publish(page)

    if force or not page.form_fields.exists():
        from neuromancers_network.moderation.models import SupportFormField  # noqa: PLC0415

        page.form_fields.all().delete()
        fields = [
            ("name", "Your Name", "singleline", True, None),
            ("account_email", "Account Email", "email", True, None),
            ("subject", "Subject", "singleline", True, "subject"),
            ("account_type", "Account Type", "select", True, "account_type"),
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
        if field_type == "select":
            pass
        if field_type == "select":
            pass
        # set choices for account_type field
        account_type_field = page.form_fields.filter(clean_name="account_type").first()
        if account_type_field is not None:
            account_type_field.choice_options = "Care Provider\nCare Seeker"
            account_type_field.save(update_fields=["choice_options", "updated_at"])
    return page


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
                    audience=["is_not_logged_in", "is_not_peer"],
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
                        "https://neuromancers.org.uk/about#contact",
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
                **_url_link("Sign up", "/signup/", audience=["not_logged_in"]),
                "icon": "user",
            },
        },
    )
    nav_items.append(
        _action_value(
            "account.logout",
            "Sign out",
            audience=["authenticated"],
            icon="arrow-right-start-on-rectangle",
        ),
    )

    footer_links = [_link_value("Home", home)]

    if pages.get("join-the-network") is not None:
        footer_links.append(
            _link_value(
                "Join the Network",
                pages["join-the-network"],
                audience=["is_not_logged_in", "is_not_peer"],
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
                    _url_link(
                        "Contact Us",
                        "https://neuromancers.org.uk/about#contact",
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


def _ensure_feed(spec: FeedSpec, *, force: bool) -> Feed:
    """Create or update one feed from its spec."""
    feed, created = Feed.objects.get_or_create(
        name=spec.name,
        defaults={
            "title": spec.title,
            "context_model": spec.context_model,
            "order_by": "-created_at",
            "page_size": 6,
            "infinite": False,
            "empty_message": "Nothing to show yet.",
            "layout": spec.layout,
            "item": stream_data(spec.item_design()),
        },
    )
    if created or force:
        feed.title = spec.title
        feed.context_model = spec.context_model
        feed.order_by = "-created_at"
        feed.layout = spec.layout
        feed.item = stream_data(spec.item_design())
        feed.save()
    return feed


def _peer_seed_blocks(
    blocks: list[dict],
    *,
    audience: list[str] | None = None,
) -> list[dict]:
    result: list[dict] = []
    for block in blocks:
        block_type = block["type"]

        if block_type == "header":
            result.append(_header_block(block["text"], audience=audience))
        elif block_type == "text":
            result.append(_text_block(block["text"], audience=audience))
        elif block_type == "fields":
            names = block.get("names") or []
            result.extend(
                _form_field_wrapper(name, audience=audience) for name in names
            )
        elif block_type == "feed":
            feed = _feed_block(block["feed"], audience=audience)
            if feed is not None:
                result.append(feed)
        elif block_type == "action_form":
            result.append(
                _action_form_block(
                    block["action"],
                    button_text=block.get("button_text", "Submit"),
                    audience=audience,
                ),
            )
    return result


def _ensure_join_the_network_page(
    home: HomePage,
    application_page,
    *,
    force: bool,
) -> StandardPage:
    spec = load_join_the_network_seed()["page"]

    existing = _child(home, spec["slug"])
    if existing is not None and not isinstance(existing.specific, StandardPage):
        # One-time replacement of the old form page. There are no existing
        # form page rows to preserve.
        existing.delete()
        existing = None

    if existing is None:
        page = StandardPage(
            title=spec["title"],
            slug=spec["slug"],
        )
        home.add_child(instance=page)
    else:
        page = existing.specific
        page.title = spec["title"]

    page.audience = stream_data(
        [
            {
                "type": "audience",
                "value": {"audience": spec["audience"]},
            },
        ],
    )
    page.audience_denied = "redirect"
    page.audience_denied_destination = stream_data(
        [
            {
                "type": "link_url",
                "value": "/dashboard/",
            },
        ],
    )

    if force or not page.body:
        if application_page is None:
            msg = "care-provider-application must exist before join-the-network."
            raise CommandError(
                msg,
            )

        button = _page_button(
            spec["button"]["text"],
            application_page,
        )
        if button is None:
            msg = "Could not build the Apply Now button."
            raise CommandError(
                msg,
            )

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

    page.save_revision().publish()
    return page


def _ensure_peer_success_page(home: HomePage, *, force: bool):
    spec = load_peer_application_seed()["success_page"]
    page = _ensure_content_page(
        home,
        spec["slug"],
        spec["title"],
        force=force,
    )
    if force or not page.body:
        page.body = stream_data(
            _peer_seed_blocks(spec["blocks"]),
        )
        page.save_revision().publish()
    return page


def _ensure_peer_application_page(
    home: HomePage,
    success_page,
    *,
    force: bool,
):
    spec = load_peer_application_seed()["application"]

    page = (
        ConfigurableFormPage.objects.child_of(home)
        .filter(
            slug=spec["slug"],
        )
        .first()
    )
    if page is None:
        page = ConfigurableFormPage(
            title=spec["title"],
            slug=spec["slug"],
            submission_handler="peer_application",
        )
        home.add_child(instance=page)

    page.title = spec["title"]
    page.submission_handler = "peer_application"
    page.submit_label = spec["submit_label"]
    page.audience = stream_data(
        [{"type": "audience", "value": {"audience": spec["audience"]}}],
    )
    page.audience_denied = spec["audience_denied"]
    page.audience_denied_destination = stream_data(
        [
            {
                "type": "link_url",
                "value": spec["audience_denied_destination"],
            },
        ],
    )
    page.success_redirect_page = success_page

    if force or not page.form_fields.exists():
        page.form_fields.all().delete()
        for field in spec["fields"]:
            ConfigurableFormField.objects.create(
                page=page,
                clean_name=field["name"],
                label=field["label"],
                field_type=field["type"],
                required=field["required"],
                help_text=field["help_text"],
                choices="\n".join(field["choices"]),
            )

    if force or not page.body:
        body = _peer_seed_blocks(spec["intro"])
        for section in spec["sections"]:
            body.extend(
                _peer_seed_blocks(
                    section["blocks"],
                    audience=[section["audience"]],
                ),
            )
        page.body = stream_data(body)

    page.save_revision().publish()
    return page


def _page_body(slug: str) -> list[dict]:  # noqa: PLR0911
    if slug == "sessions":
        return [
            _tabs_block(
                [
                    _tab("Sessions View", "sessions", [_feed_block("sessions")]),
                    _tab(
                        "Provider View",
                        "providers",
                        [_feed_block("care-providers")],
                    ),
                ],
            ),
        ]
    if slug == "my-bookings":
        return [
            _header_block("Upcoming and past bookings"),
            _feed_block("my-bookings"),
            _header_block("Refund requests"),
            _feed_block("my-refunds"),
        ]
    if slug == "my-reviews":
        return [_header_block("Reviews I wrote"), _feed_block("my-reviews")]
    if slug == "my-bookmarks":
        return [
            _header_block("Care providers"),
            _feed_block("bookmarked-care-providers"),
            _header_block("Meetings"),
            _feed_block("bookmarked-meetings"),
        ]
    if slug == "provider-bookings":
        return [
            _header_block("Bookings for your sessions"),
            _feed_block("host-bookings"),
            _header_block("Booking requests"),
            _feed_block("host-requests"),
        ]
    if slug == "manage-sessions":
        home = HomePage.objects.live().first()
        create_page = (
            home.get_children().filter(slug="create-session").first()
            if home is not None
            else None
        )
        return [
            _header_block("Your sessions"),
            _page_button("Create a session", create_page),
            _feed_block("host-meetings"),
        ]
    if slug == "provider-reviews":
        return [
            _header_block("Reviews received"),
            _feed_block("provider-reviews"),
        ]
    return []


def _ensure_page_body(home: HomePage, slug: str, *, force: bool) -> None:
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


def seed_pages(*, force: bool = False) -> None:
    """Create the page tree, navigation, feeds and shared detail templates."""
    home = _live_home()

    # Retire the old Settings experience.
    SettingsPage.objects.all().delete()

    for spec in PAGE_FEEDS:
        _ensure_feed(spec, force=force)

    # Detail templates reference feeds by name, so sync them first.
    sync_detail_page_structure(home, force=force)
    _ensure_dashboard(home)

    for slug, title in CONTENT_PAGES:
        _ensure_content_page(
            home,
            slug,
            title,
            audience=["authenticated"],
            force=force,
        )
    for slug, title in PROVIDER_PAGES:
        redirect = slug == "manage-sessions"
        _ensure_content_page(
            home,
            slug,
            title,
            audience=["has_peer_profile"],
            audience_denied="redirect" if redirect else "403",
            audience_denied_destination="/dashboard/" if redirect else "",
            force=force,
        )
    for page_class, slug, title in FORM_PAGES:
        _ensure_form_page(home, page_class, slug, title, force=force)
    _ensure_contact_page(home, force=force)
    _ensure_home_hero(home, force=force)
    success_page = _ensure_peer_success_page(home, force=force)
    application_page = _ensure_peer_application_page(
        home,
        success_page,
        force=force,
    )
    _ensure_join_the_network_page(
        home,
        application_page,
        force=force,
    )
    _ensure_menus(home, force=force)
    for slug, _title in CONTENT_PAGES + PROVIDER_PAGES:
        _ensure_page_body(home, slug, force=force)
    _ensure_page_body(home, "sessions", force=force)
    validate_detail_pages(records=True)


class Command(BaseCommand):
    help = "Seed pages, navigation, feeds and detail templates (idempotent)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--force",
            action="store_true",
            help="Overwrite existing content with the seed values.",
        )

    def handle(self, *args, **options):
        seed_pages(force=options["force"])
        self.stdout.write(
            self.style.SUCCESS("Pages, navigation, feeds and templates seeded."),
        )
