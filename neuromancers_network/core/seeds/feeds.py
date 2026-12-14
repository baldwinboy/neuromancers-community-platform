"""Feeds seeded by ``seed_pages`` and ``seed_dashboard``.

One spec table so the two seeders never keep divergent lists. The order is
significant: ``care-providers`` is created first and owns ``pk == 1`` after a
content reset, so it must stay at the head of :data:`PAGE_FEEDS`.

Every feed has a Title Case ``title`` for the CMS and a slugified ``name`` used
by templates, feed blocks and the context bindings.

``FeedSpec`` describes a page feed with its item design. ``AccountFeedSpec``
describes a Dashboard shortcut feed that only needs a title and context model —
it is never a second copy of a page feed.
"""

from __future__ import annotations

from dataclasses import dataclass
from dataclasses import field
from typing import TYPE_CHECKING
from typing import Any

from neuromancers_network.core.seeds.blocks import block
from neuromancers_network.core.seeds.blocks import default_design
from neuromancers_network.core.seeds.blocks import link_destination
from neuromancers_network.core.seeds.blocks import stream_data

if TYPE_CHECKING:
    from collections.abc import Callable

#: Item layouts. Listing feeds render as grid cards, account and notification
#: feeds as a list.
GRID = "grid"
LIST = "list"

#: Fields shown for the Care Providers card.
CARE_PROVIDER_HEADER = "{{ peer_profile.display_title }}"
CARE_PROVIDER_TEXT = "{{ peer_profile.bio }}"
CARE_PROVIDER_URL = "{{ peer_profile.url }}"


@dataclass(frozen=True)
class FeedSpec:
    """One seeded feed."""

    name: str
    context_model: str
    title: str
    header: str
    text: str
    url: str
    actions: tuple[tuple[str, str, str], ...] = ()
    receipt: bool = False
    layout: str = GRID
    max_lines: int | None = 3
    preview: Callable[[], list[dict]] | None = field(default=None, repr=False)
    empty_message: str = "Nothing to show yet."
    page_size: int = 6
    order_by: str = "-created_at"
    filters: tuple[dict, ...] = ()

    def item_design(self) -> list[dict]:
        """Return the ``Feed.item`` stream for this feed."""
        if self.preview is not None:
            return self.preview()
        return feed_card(
            self.header,
            self.text,
            self.url,
            actions=[(action, label) for action, label, _ in self.actions],
            actions_target=_single_target(self.actions),
            receipt=self.receipt,
            max_lines=self.max_lines,
        )


@dataclass(frozen=True)
class AccountFeedSpec:
    """A Dashboard shortcut feed: a title and the model it lists."""

    name: str
    context_model: str
    title: str


def _single_target(actions: tuple[tuple[str, str, str], ...]) -> str:
    targets = {target for _, _, target in actions if target}
    if len(targets) > 1:
        message = f"Feed actions use conflicting targets: {sorted(targets)!r}"
        raise ValueError(message)
    return targets.pop() if targets else ""


def _button(
    text: str,
    *,
    url: str,
    new_tab: bool = False,
) -> dict:
    return block(
        "button",
        {
            "text": text,
            "destination": [link_destination(url)],
            "open_in_new_tab": new_tab,
            "icon": "",
            "icon_after": True,
            "make_parent_clickable": False,
            "design": default_design(),
            "audience": {},
        },
    )


def _feed_action(action: str, text: str, target: str) -> dict:
    return block(
        "action",
        {
            "action": action,
            "target_expression": target,
            "button": {
                "text": text,
                "icon": "",
                "icon_after": True,
                "make_parent_clickable": False,
                "design": default_design(),
                "audience": {},
            },
            "confirmation": {},
        },
    )


def _text(value: str, *, max_lines: int | None = None) -> dict:
    design = default_design()
    if max_lines:
        design["max_lines"] = max_lines
    return block("text", {"text": value, "design": design, "audience": {}})


def _tag_badges(source: str) -> dict:
    """Return a badge row bound to a dynamic tag list."""
    return block(
        "text",
        {
            "text": source,
            "design": default_design(),
            "audience": {},
        },
    )


def _profile_image() -> dict:
    """Return the profile picture block, resolved from the member's URL field."""
    return block(
        "image",
        {
            "image": None,
            "image_source": "dynamic",
            "image_expression": (
                "{{ peer_profile.user.user_profile.profile_picture_url }}"
            ),
            "caption": "",
            "attribution": "",
            "rendition": "",
            "design": default_design(),
            "audience": {},
        },
    )


def feed_card(  # noqa: PLR0913
    header: str,
    text: str,
    url: str,
    *,
    actions: list[tuple[str, str]] | None = None,
    actions_target: str = "",
    receipt: bool = False,
    max_lines: int | None = None,
    extras: list[dict] | None = None,
) -> list[dict]:
    """Return a one-card feed item showing a title, text and links."""
    content = []
    content.extend(
        [
            block(
                "header",
                {"text": header, "design": default_design(), "audience": {}},
            ),
            _text(text, max_lines=max_lines),
        ],
    )
    content.extend(extras or [])
    if url:
        content.append(_button("View", url=url))
    if receipt:
        content.append(
            _button("Receipt", url="{{ my_bookings.receipt_url }}", new_tab=True),
        )
    for action, label in actions or []:
        content.append(_feed_action(action, label, actions_target))
    return [
        block(
            "card",
            {
                "content": content,
                "design": default_design(),
                "alignment": {},
                "audience": {},
            },
        ),
    ]


def care_provider_card() -> list[dict]:
    """Return the Care Providers card.

    Title, tag badges, languages, countries and the profile link are dynamic
    bindings, so each card resolves the member's own values. The profile
    picture is a URL on ``UserProfile``, rendered by the image block's dynamic
    source. The bio is clamped to three lines.
    """
    return feed_card(
        CARE_PROVIDER_HEADER,
        CARE_PROVIDER_TEXT,
        CARE_PROVIDER_URL,
        max_lines=3,
        extras=[
            _profile_image(),
            _tag_badges("{{ peer_profile.tags }}"),
            _text("Languages: {{ peer_profile.languages }}"),
            _text("Countries: {{ peer_profile.countries }}"),
        ],
    )


def feed_block(name: str, *, audience_keys: list[str] | None = None) -> dict | None:
    """Return a feed block for the feed *name*, or ``None`` when it is absent."""
    from wagtail_daisIE.feeds.models import Feed  # noqa: PLC0415

    feed = Feed.objects.filter(name=name).first()
    if feed is None:
        return None
    return block(
        "feed",
        {
            "feed": feed,
            "layout": {},
            "audience": {"audience": audience_keys or []},
        },
    )


#: Page feeds in creation order. ``care-providers`` must stay first so it owns
#: ``pk == 1`` when feeds are recreated from an empty table.
PAGE_FEEDS: tuple[FeedSpec, ...] = (
    FeedSpec(
        name="care-providers",
        context_model="peer_profile",
        title="Care Providers",
        header=CARE_PROVIDER_HEADER,
        text=CARE_PROVIDER_TEXT,
        url=CARE_PROVIDER_URL,
        preview=care_provider_card,
    ),
    FeedSpec(
        name="sessions",
        context_model="meeting",
        title="Sessions",
        header="{{ meeting.title }}",
        text="{{ meeting.description }}",
        url="{{ meeting.url }}",
    ),
    FeedSpec(
        name="my-bookings",
        context_model="my_bookings",
        title="My Bookings",
        header="{{ my_bookings.meeting.title }}",
        text="{{ my_bookings.status }} — {{ my_bookings.total_amount }} "
        "{{ my_bookings.currency }}",
        url="/my-bookings/",
        receipt=True,
        layout=LIST,
        max_lines=None,
    ),
    FeedSpec(
        name="unpaid-bookings",
        context_model="unpaid_bookings",
        title="Unpaid Bookings",
        header="{{ unpaid_bookings.meeting.title }}",
        text=(
            "{{ unpaid_bookings.meeting.peer.display_name }} — "
            "{{ unpaid_bookings.total_amount }} {{ unpaid_bookings.currency }}"
        ),
        url="{{ unpaid_bookings.meeting.url }}",
        actions=(("bookings.checkout", "Pay now", "{{ unpaid_bookings.pk }}"),),
        layout=LIST,
        max_lines=None,
        empty_message="You have no unpaid bookings.",
        filters=(
            {
                "type": "filter",
                "value": {
                    "key": "unpaid_bookings:currency",
                    "label": "Currency",
                    "collapsed": False,
                    "container_design": {},
                    "menu_item_design": {},
                    "button_appearance": {},
                    "input_design": {},
                    "label_design": {},
                },
            },
        ),
    ),
    FeedSpec(
        name="host-bookings",
        context_model="host_bookings",
        title="Host Bookings",
        header="{{ host_bookings.meeting.title }}",
        text="{{ host_bookings.status }} — {{ host_bookings.total_amount }} "
        "{{ host_bookings.currency }}",
        url="/provider-bookings/",
        layout=LIST,
        max_lines=None,
    ),
    FeedSpec(
        name="my-refunds",
        context_model="my_refunds",
        title="My Refunds",
        header="{{ my_refunds.reason }}",
        text="{{ my_refunds.status }}",
        url="/my-bookings/",
        layout=LIST,
        max_lines=None,
    ),
    FeedSpec(
        name="my-reviews",
        context_model="my_authored_reviews",
        title="My Reviews",
        header="{{ my_authored_reviews.rating }}",
        text="{{ my_authored_reviews.comment }}",
        url="{{ my_authored_reviews.url }}",
        layout=LIST,
        max_lines=None,
    ),
    FeedSpec(
        name="provider-reviews",
        context_model="my_reviews",
        title="Provider Reviews",
        header="{{ my_reviews.rating }}",
        text="{{ my_reviews.comment }}",
        url="{{ my_reviews.url }}",
        actions=(
            ("review.approve", "Approve", "{{ my_reviews.pk }}"),
            ("review.hide", "Hide", "{{ my_reviews.pk }}"),
        ),
    ),
    FeedSpec(
        name="bookmarked-care-providers",
        context_model="bookmarked_peer",
        title="Bookmarked Care Providers",
        header="{{ bookmarked_peer.display_title }}",
        text="{{ bookmarked_peer.bio }}",
        url="{{ bookmarked_peer.url }}",
    ),
    FeedSpec(
        name="bookmarked-meetings",
        context_model="bookmarked_meeting",
        title="Bookmarked Meetings",
        header="{{ bookmarked_meeting.title }}",
        text="{{ bookmarked_meeting.description }}",
        url="{{ bookmarked_meeting.url }}",
    ),
    FeedSpec(
        name="notifications",
        context_model="notification",
        title="Notifications",
        header="{{ notification.title }}",
        text="{{ notification.body }}",
        url="{{ notification.url }}",
        actions=(
            ("notifications.mark_read", "Mark as read", "{{ notification.pk }}"),
            ("notifications.delete", "Delete", "{{ notification.pk }}"),
        ),
        layout=LIST,
        max_lines=None,
        page_size=10,
        empty_message="You have no notifications yet.",
        filters=(
            {
                "type": "filter",
                "value": {
                    "key": "notification:unread",
                    "label": "Unread only",
                    "collapsed": False,
                    "container_design": {},
                    "menu_item_design": {},
                    "button_appearance": {},
                    "input_design": {},
                    "label_design": {},
                },
            },
        ),
    ),
    FeedSpec(
        name="host-meetings",
        context_model="host_meeting",
        title="Host Meetings",
        header="{{ host_meeting.title }}",
        text="{{ host_meeting.status }}",
        url="{{ host_meeting.url }}",
        actions=(
            ("meetings.publish", "Publish", "{{ host_meeting.pk }}"),
            ("meetings.unpublish", "Unpublish", "{{ host_meeting.pk }}"),
            ("meetings.archive", "Archive", "{{ host_meeting.pk }}"),
            ("meetings.delete", "Delete", "{{ host_meeting.pk }}"),
        ),
        layout=LIST,
        max_lines=None,
    ),
    FeedSpec(
        name="host-requests",
        context_model="host_request",
        title="Host Requests",
        header="{{ host_request.status }}",
        text="{{ host_request.requested_start_time }}",
        url="/provider-bookings/",
        actions=(
            ("bookings.approve", "Approve", "{{ host_request.pk }}"),
            ("bookings.reject", "Reject", "{{ host_request.pk }}"),
        ),
        layout=LIST,
        max_lines=None,
    ),
    FeedSpec(
        name="host-refunds",
        context_model="host_refund",
        title="Host Refunds",
        header="{{ host_refund.reason }}",
        text="{{ host_refund.status }}",
        url="/provider-bookings/",
        layout=LIST,
        max_lines=None,
    ),
    FeedSpec(
        name="peer-application-questions",
        context_model="peer_application_question",
        title="Peer Application Questions",
        header="{{ peer_application_question.question }}",
        text="{{ peer_application_question.answer }}",
        url="",
        layout=LIST,
        max_lines=None,
    ),
    FeedSpec(
        name="support-tickets",
        context_model="support_ticket",
        title="Support Tickets",
        header="{{ support_ticket.display_title }}",
        text="{{ support_ticket.get_status_display }}",
        url="{{ support_ticket.url }}",
        layout=LIST,
        max_lines=None,
        empty_message="You have no support tickets yet.",
    ),
)

#: Dashboard shortcut feeds that the page seeder already owns. Resolved from
#: ``PAGE_FEEDS`` so the spec is declared exactly once.
ACCOUNT_FEED_NAMES: tuple[str, ...] = (
    "my-bookings",
    "host-bookings",
    "my-refunds",
    "bookmarked-care-providers",
    "bookmarked-meetings",
)

#: Account feeds that only the Dashboard seeds.
EXTRA_ACCOUNT_FEEDS: tuple[AccountFeedSpec, ...] = (
    AccountFeedSpec("blocked-members", "blocked_user", "Blocked Members"),
)


def account_feeds() -> tuple[AccountFeedSpec, ...]:
    """Return the Dashboard's account feeds, sharing the page spec table."""
    by_name = {spec.name: spec for spec in PAGE_FEEDS}
    shared = tuple(
        AccountFeedSpec(name, by_name[name].context_model, by_name[name].title)
        for name in ACCOUNT_FEED_NAMES
    )
    return shared + EXTRA_ACCOUNT_FEEDS


ALL_FEEDS: tuple[FeedSpec | AccountFeedSpec, ...] = PAGE_FEEDS + EXTRA_ACCOUNT_FEEDS

#: Feeds whose definition is owned by code. They are reconciled on every seed
#: run, even without ``--force``, so a stale row cannot keep a retired context
#: model or filter set.
RECONCILED_FEED_NAMES: frozenset[str] = frozenset(
    {"unpaid-bookings", "support-tickets", "notifications"},
)

#: Feeds that must never be seeded. They are either retired or owned by another
#: story.
RETIRED_FEED_NAMES: frozenset[str] = frozenset(
    {
        "published-meetings",
        "bookings-upcoming",
        "reviews-published",
        "notifications-user",
        "payment-history",
        "bookmarked-peers",
        "blocked-users",
    },
)


def seed_page_feeds(*, force: bool = False) -> None:
    """Create or update the page feeds in :data:`PAGE_FEEDS` order."""
    from wagtail_daisIE.feeds.models import Feed  # noqa: PLC0415

    for spec in PAGE_FEEDS:
        values = {
            "title": spec.title,
            "context_model": spec.context_model,
            "order_by": spec.order_by,
            "page_size": spec.page_size,
            "infinite": False,
            "empty_message": spec.empty_message,
            "layout": spec.layout,
        }
        feed, created = Feed.objects.get_or_create(name=spec.name, defaults=values)
        if created or force or spec.name in RECONCILED_FEED_NAMES:
            for field, value in values.items():
                setattr(feed, field, value)
            feed.item = stream_data(spec.item_design())
            if spec.filters or spec.name in RECONCILED_FEED_NAMES:
                feed.filters = stream_data(list(spec.filters))
            feed.save()
    Feed.objects.filter(name__in=RETIRED_FEED_NAMES).delete()


def spec_values(spec: FeedSpec | AccountFeedSpec) -> dict[str, Any]:
    """Return the ``Feed`` column values a spec owns."""
    if isinstance(spec, AccountFeedSpec):
        return {"title": spec.title, "context_model": spec.context_model}
    return {
        "title": spec.title,
        "context_model": spec.context_model,
        "layout": spec.layout,
        "item": spec.item_design(),
    }
