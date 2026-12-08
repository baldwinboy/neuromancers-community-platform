"""Seed the Dashboard tabs, account actions and account feeds."""

from __future__ import annotations

from django.core.management.base import BaseCommand
from django.core.management.base import CommandError
from wagtail_daisIE.feeds.models import Feed

from neuromancers_network.core.models import HomePage
from neuromancers_network.core.models.pages import DashboardPage
from neuromancers_network.core.seeds.blocks import content_column
from neuromancers_network.core.seeds.blocks import stream_data as _as_stream_data
from neuromancers_network.core.seeds.compose import action as _action
from neuromancers_network.core.seeds.compose import action_form as _action_form
from neuromancers_network.core.seeds.compose import button as _url_button
from neuromancers_network.core.seeds.compose import header as _header
from neuromancers_network.core.seeds.compose import page_button as _page_button
from neuromancers_network.core.seeds.compose import stack_inline as _stack_inline
from neuromancers_network.core.seeds.compose import tab as _tab
from neuromancers_network.core.seeds.compose import tabs as _tabs
from neuromancers_network.core.seeds.compose import text as _text
from neuromancers_network.core.seeds.feeds import LIST
from neuromancers_network.core.seeds.feeds import AccountFeedSpec
from neuromancers_network.core.seeds.feeds import account_feeds
from neuromancers_network.users.profile_sections import PROFILE_GROUPS


def _home_pages(home: HomePage) -> dict:
    return {page.slug: page.specific for page in home.get_children().specific()}


def _profile_tab_blocks() -> list[dict]:
    blocks = []
    for group in PROFILE_GROUPS:
        group_blocks = [
            _header(group.label),
            *[_action_form(section.key, "Save") for section in group.sections],
        ]
        if group.audience == "has_peer_profile":
            blocks.append(
                _stack_inline(group_blocks, audience_keys=["has_peer_profile"]),
            )
        else:
            blocks.extend(group_blocks)
    return blocks


def dashboard_page_body(home: HomePage) -> list:
    pages = _home_pages(home)
    shortcuts = [
        _page_button(
            "Upgrade to Care Provider",
            pages.get("join-the-network"),
            audience_keys=["is_not_peer"],
        ),
        _page_button("My Bookings", pages.get("my-bookings")),
        _page_button("My Reviews", pages.get("my-reviews")),
        _page_button("My Bookmarks", pages.get("my-bookmarks")),
        _page_button(
            "Provider Bookings",
            pages.get("provider-bookings"),
            audience_keys=["has_peer_profile"],
        ),
        _page_button(
            "Manage Sessions",
            pages.get("manage-sessions"),
            audience_keys=["has_peer_profile"],
        ),
        _page_button(
            "Provider Reviews",
            pages.get("provider-reviews"),
            audience_keys=["has_peer_profile"],
        ),
    ]

    tabs = [
        _tab(
            "Profile",
            "profile",
            _profile_tab_blocks(),
        ),
        _tab(
            "Notifications",
            "notifications",
            [_action_form("settings.notifications", "Save notifications")],
        ),
        _tab(
            "Calendar",
            "calendar",
            [
                _text("{{ calendar_feed_url }}"),
                _action(
                    "calendar.rotate_token",
                    "Rotate calendar feed",
                    audience_keys=["can_rotate_calendar_feed"],
                ),
                _action(
                    "calendar.revoke_token",
                    "Disconnect calendar feed",
                    audience_keys=["can_revoke_calendar_feed"],
                ),
            ],
        ),
        _tab(
            "Account",
            "account",
            [
                _action_form("settings.account", "Save account"),
                _url_button("Manage email", "/accounts/email/"),
                _url_button("Change password", "/accounts/password/change/"),
                _action("account.logout", "Sign out"),
                _action("account.revoke_sessions", "Sign out everywhere"),
                _action("account.revoke_other_sessions", "Sign out other devices"),
                _action(
                    "account.deactivate",
                    "Deactivate account",
                    audience_keys=["can_deactivate_account"],
                ),
                _action(
                    "account.delete_request",
                    "Delete my account",
                    audience_keys=["can_delete_account"],
                ),
            ],
        ),
        _tab(
            "Data + Security",
            "security",
            [
                _action(
                    "data.export_request",
                    "Request a data export",
                    audience_keys=["can_request_data_export"],
                ),
            ],
        ),
        _tab(
            "Network Terms",
            "terms",
            [
                _action("accept_tos", "Accept Terms and Conditions"),
                _action(
                    "peer.accept_provider_agreement",
                    "Accept provider agreement",
                    audience_keys=["can_accept_provider_agreement"],
                ),
            ],
        ),
        _tab(
            "Plan + Billing",
            "billing",
            [
                _action(
                    "peer.open_customer_portal",
                    "Manage subscription",
                    audience_keys=["peer"],
                ),
                _action(
                    "peer.open_stripe_dashboard",
                    "Manage finances",
                    audience_keys=["can_open_stripe_dashboard"],
                ),
                _action(
                    "peer.subscribe",
                    "Start plan",
                    audience_keys=["can_start_plan"],
                ),
                _action(
                    "peer.connect_stripe",
                    "Connect Stripe",
                    audience_keys=["can_connect_stripe"],
                ),
                _action(
                    "peer.stripe_disconnect",
                    "Disconnect Stripe",
                    audience_keys=["can_disconnect_stripe"],
                ),
            ],
        ),
    ]

    return [
        content_column(
            [
                _header("Your Dashboard"),
                *[item for item in shortcuts if item is not None],
            ],
        ),
        _tabs(tabs),
    ]


def _dashboard_page() -> DashboardPage:
    page = DashboardPage.objects.live().first() or DashboardPage.objects.first()
    if page is None:
        message = "No Dashboard page found. Run seed_pages first."
        raise CommandError(message)
    return page.specific


def _ensure_feed(spec: AccountFeedSpec, *, force: bool) -> Feed:
    """Create or update one Dashboard account feed."""
    feed, created = Feed.objects.get_or_create(
        name=spec.name,
        defaults={
            "title": spec.title,
            "context_model": spec.context_model,
            "order_by": "-created_at",
            "page_size": 9,
            "infinite": False,
            "empty_message": "Nothing to show yet.",
            "layout": LIST,
        },
    )
    if created or force:
        feed.title = spec.title
        feed.context_model = spec.context_model
        feed.order_by = "-created_at"
        feed.layout = LIST
        feed.save()
    return feed


def seed_dashboard(*, force: bool = False) -> None:
    page = _dashboard_page()
    home = HomePage.objects.live().first()
    if home is None:
        message = "No live HomePage found. Run seed_pages first."
        raise CommandError(message)
    if not page.body or force:
        page.body = _as_stream_data(dashboard_page_body(home))
        page.save_revision().publish()
    for spec in account_feeds():
        _ensure_feed(spec, force=force)


class Command(BaseCommand):
    help = "Seed the Dashboard body and account feeds (idempotent)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--force",
            action="store_true",
            help="Overwrite the existing Dashboard body with the seed values.",
        )

    def handle(self, *args, **options):
        seed_dashboard(force=options["force"])
        self.stdout.write(
            self.style.SUCCESS("Dashboard body and account feeds seeded."),
        )
