"""Feeds seeded by ``seed_pages`` and ``seed_dashboard``.

One spec table so the two seeders never keep divergent lists. The order is
significant: ``care-providers`` is created first and owns ``pk == 1`` after a
content reset.

``FeedSpec`` describes a page feed with its item design. ``AccountFeedSpec``
describes a Dashboard shortcut feed that only needs a title and context model.
"""

from __future__ import annotations

from dataclasses import dataclass

from neuromancers_network.core.seeds.blocks import block
from neuromancers_network.core.seeds.blocks import default_design
from neuromancers_network.core.seeds.blocks import link_destination


#: Feeds are seeded in this order; ``care-providers`` must stay first.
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

    def as_legacy_tuple(self) -> tuple[str, str, str, str, str]:
        """Return the pre-spec ``(name, model, header, text, url)`` shape."""
        return (
            self.name,
            self.context_model,
            self.header,
            self.text,
            self.url,
        )

    def item_design(self) -> list[dict]:
        """Return the ``Feed.item`` stream for this feed."""
        return feed_card(
            self.header,
            self.text,
            self.url,
            actions=[(action, label) for action, label, _ in self.actions],
            actions_target=_single_target(self.actions),
            receipt=self.receipt,
        )


def _single_target(actions: tuple[tuple[str, str, str], ...]) -> str:
    targets = {target for _, _, target in actions if target}
    if len(targets) > 1:
        message = f"Feed actions use conflicting targets: {sorted(targets)!r}"
        raise ValueError(message)
    return targets.pop() if targets else ""


@dataclass(frozen=True)
class AccountFeedSpec:
    """A Dashboard shortcut feed: a title and the model it lists."""

    name: str
    context_model: str
    title: str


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


def feed_card(  # noqa: PLR0913
    header: str,
    text: str,
    url: str,
    *,
    actions: list[tuple[str, str]] | None = None,
    actions_target: str = "",
    receipt: bool = False,
) -> list[dict]:
    """Return a one-card feed item showing a header, text and links."""
    content = [
        block(
            "header",
            {"text": header, "design": default_design(), "audience": {}},
        ),
        block("text", {"text": text, "design": default_design(), "audience": {}}),
    ]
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


#: The page feeds, in creation order. ``care-providers`` must stay first.
PAGE_FEEDS: tuple[FeedSpec, ...] = (
    FeedSpec(
        name="sessions",
        context_model="meeting",
        title="Sessions",
        header="{{ meeting.title }}",
        text="{{ meeting.description }}",
        url="{{ meeting.url }}",
    ),
    FeedSpec(
        name="care-providers",
        context_model="peer_profile",
        title="Care Providers",
        header="{{ peer_profile.display_title }}",
        text="{{ peer_profile.bio }}",
        url="{{ peer_profile.url }}",
    ),
    FeedSpec(
        name="my-bookings",
        context_model="my_bookings",
        title="My Bookings",
        header="{{ my_bookings.meeting.title }}",
        text="{{ my_bookings.url }}",
        url="",
        receipt=True,
    ),
    FeedSpec(
        name="host-bookings",
        context_model="host_bookings",
        title="Host Bookings",
        header="{{ host_bookings.meeting.title }}",
        text="{{ host_bookings.url }}",
        url="",
    ),
    FeedSpec(
        name="my-refunds",
        context_model="my_refunds",
        title="My Refunds",
        header="{{ my_refunds.reason }}",
        text="{{ my_refunds.status }}",
        url="{{ my_refunds.url }}",
    ),
    FeedSpec(
        name="my-reviews",
        context_model="my_authored_reviews",
        title="My Reviews",
        header="{{ my_authored_reviews.rating }}",
        text="{{ my_authored_reviews.comment }}",
        url="{{ my_authored_reviews.url }}",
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
        name="bookmarked-peers",
        context_model="bookmarked_peer",
        title="Bookmarked Peers",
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
        url="",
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
    ),
    FeedSpec(
        name="host-requests",
        context_model="host_request",
        title="Host Requests",
        header="{{ host_request.status }}",
        text="{{ host_request.requested_start_time }}",
        url="",
        actions=(
            ("bookings.approve", "Approve", "{{ host_request.pk }}"),
            ("bookings.reject", "Reject", "{{ host_request.pk }}"),
        ),
    ),
    FeedSpec(
        name="host-refunds",
        context_model="host_refund",
        title="Host Refunds",
        header="{{ host_refund.reason }}",
        text="{{ host_refund.status }}",
        url="",
    ),
    FeedSpec(
        name="peer-application-questions",
        context_model="peer_application_question",
        title="Peer Application Questions",
        header="{{ peer_application_question.question }}",
        text="{{ peer_application_question.answer }}",
        url="",
    ),
)

#: Dashboard shortcut feeds that the page seeder already owns. Resolved from
#: ``PAGE_FEEDS`` so the spec is declared exactly once.
ACCOUNT_FEED_NAMES: tuple[str, ...] = (
    "my-bookings",
    "host-bookings",
    "my-refunds",
    "bookmarked-peers",
    "bookmarked-meetings",
)

#: Account feeds that only the Dashboard seeds.
EXTRA_ACCOUNT_FEEDS: tuple[AccountFeedSpec, ...] = (
    AccountFeedSpec("blocked-users", "blocked_user", "Blocked Users"),
)


def account_feeds() -> tuple[AccountFeedSpec, ...]:
    """Return the Dashboard's account feeds, sharing the page spec table."""
    by_name = {spec.name: spec for spec in PAGE_FEEDS}
    shared = tuple(
        AccountFeedSpec(name, by_name[name].context_model, by_name[name].title)
        for name in ACCOUNT_FEED_NAMES
    )
    return shared + EXTRA_ACCOUNT_FEEDS


ALL_FEEDS = PAGE_FEEDS + EXTRA_ACCOUNT_FEEDS
