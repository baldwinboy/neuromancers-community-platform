"""Resolve the destination URL for an inbox notification."""

from __future__ import annotations

import logging

from django.core.exceptions import ObjectDoesNotExist
from wagtail_daisIE.detail_pages.exceptions import DetailPageConfigurationError

logger = logging.getLogger(__name__)

#: Expected failures that must fall back instead of suppressing notification rows.
LINK_RESOLUTION_ERRORS = (ObjectDoesNotExist, DetailPageConfigurationError)

#: Stable fallback page seeded by ``seed_pages``.
NOTIFICATIONS_PAGE_PATH = "/notifications/"
MY_BOOKINGS_PATH = "/my-bookings/"
PROVIDER_BOOKINGS_PATH = "/provider-bookings/"
MY_REVIEWS_PATH = "/my-reviews/"
PROVIDER_REVIEWS_PATH = "/provider-reviews/"
DASHBOARD_PATH = "/dashboard/"
CALENDAR_PATH = "/dashboard/calendar/"

#: Account, identity, moderation, data-export and report events.
DASHBOARD_EVENT_TYPES = frozenset(
    {
        "account_created",
        "account_deleted",
        "account_degraded",
        "account_deactivated",
        "account_reactivated",
        "account_deletion_scheduled",
        "account_deletion_cancelled",
        "email_changed",
        "username_changed",
        "user_blocked",
        "user_unblocked",
        "ip_banned",
        "ip_unbanned",
        "email_banned",
        "email_unbanned",
        "report_created",
        "report_resolved",
        "report_rejected",
        "data_export_requested",
        "data_export_ready",
    },
)

_BOOKING_OBJECT_TYPES = frozenset({"meetingrequest", "booking", "refundrequest"})


def _same_user(value, user) -> bool:
    if value is None or user is None:
        return False
    return str(value) == str(user.pk)


def _usable_url(url: str) -> bool:
    return bool(url) and url != "/"


def _meta(payload) -> dict:
    if not isinstance(payload, dict):
        return {}
    meta = payload.get("meta")
    return meta if isinstance(meta, dict) else {}


def _meeting_url(meeting_id, cache) -> str:
    key = ("meeting", meeting_id)
    if key in cache:
        return cache[key]
    from neuromancers_network.meetings.models import Meeting  # noqa: PLC0415

    # Do not use .only("pk"): Meeting.__init__ reads scheduled_at/status,
    # and deferred fields trigger its refresh_from_db() recursively.
    meeting = Meeting.objects.filter(pk=meeting_id).first()
    url = meeting.get_absolute_url() if meeting is not None else ""
    cache[key] = url if _usable_url(url) else ""
    return cache[key]


def _review_url(review_id, cache) -> str:
    key = ("review", review_id)
    if key in cache:
        return cache[key]
    from neuromancers_network.meetings.models import Review  # noqa: PLC0415

    review = Review.objects.filter(pk=review_id).first()
    url = review.get_absolute_url() if review is not None else ""
    cache[key] = url if _usable_url(url) else ""
    return cache[key]


def _review_fallback(user, meta) -> str:
    if _same_user(meta.get("peer_user_id"), user):
        return PROVIDER_REVIEWS_PATH
    return MY_REVIEWS_PATH


def notification_link(  # noqa: C901, PLR0911
    user,
    event_type: str,
    payload,
    *,
    _cache: dict | None = None,
) -> str:
    """Return the best destination for a notification.

    Link resolution is best-effort. Expected lookup failures fall back to the
    notifications page and are logged; they never raise.
    """
    meta = _meta(payload)
    cache = {} if _cache is None else _cache
    payload = payload if isinstance(payload, dict) else {}
    object_type = payload.get("object_type") or ""

    try:
        if event_type in DASHBOARD_EVENT_TYPES:
            return DASHBOARD_PATH

        if event_type == "calendar_conflict":
            return CALENDAR_PATH

        if object_type == "meeting":
            meeting_id = meta.get("meeting_id") or payload.get("object_id")
            if meeting_id:
                url = _meeting_url(meeting_id, cache)
                if url:
                    return url
            return NOTIFICATIONS_PAGE_PATH

        if object_type == "review":
            review_id = meta.get("review_id") or payload.get("object_id")
            if review_id:
                url = _review_url(review_id, cache)
                if url:
                    return url
            return _review_fallback(user, meta)

        if object_type in _BOOKING_OBJECT_TYPES:
            if _same_user(meta.get("peer_user_id"), user):
                return PROVIDER_BOOKINGS_PATH
            return MY_BOOKINGS_PATH
    except LINK_RESOLUTION_ERRORS:
        logger.warning(
            "Could not resolve notification link for %s (%s/%s)",
            event_type,
            object_type,
            payload.get("object_id"),
            exc_info=True,
        )
        return NOTIFICATIONS_PAGE_PATH

    return NOTIFICATIONS_PAGE_PATH


__all__ = [
    "CALENDAR_PATH",
    "DASHBOARD_EVENT_TYPES",
    "DASHBOARD_PATH",
    "MY_BOOKINGS_PATH",
    "MY_REVIEWS_PATH",
    "NOTIFICATIONS_PAGE_PATH",
    "PROVIDER_BOOKINGS_PATH",
    "PROVIDER_REVIEWS_PATH",
    "notification_link",
]
