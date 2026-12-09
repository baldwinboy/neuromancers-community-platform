"""Notification delivery policy helpers."""

from __future__ import annotations

import logging

from django.db import DatabaseError
from django.db import models
from django.utils.translation import gettext_lazy as _

logger = logging.getLogger(__name__)

#: Event types that are always delivered, regardless of opt-out settings.
TRANSACTIONAL_EVENT_TYPES = frozenset(
    {
        "account_created",
        "account_deleted",
        "account_deactivated",
        "account_reactivated",
        "account_deletion_scheduled",
        "account_deletion_cancelled",
        "booking_paid",
        "booking_cancelled",
        "refund_approved",
        "refund_rejected",
        "refund_refunded",
        "subscription_created",
        "subscription_cancelled",
        "subscription_paused",
        "subscription_resumed",
        "payment_succeeded",
        "payment_failed",
        "ip_banned",
        "ip_unbanned",
        "email_banned",
        "email_unbanned",
        "report_resolved",
        "data_export_ready",
    },
)


class NotificationChannel(models.TextChoices):
    """A delivery channel a notification can use."""

    WEBSITE = "website", _("Website")
    EMAIL = "email", _("Email")


def notification_policy() -> tuple[set[str], set[str]]:
    """Return (transactional, default_disabled) for the current policy."""
    transactional = set(TRANSACTIONAL_EVENT_TYPES)
    default_disabled: set[str] = set()
    try:
        from neuromancers_network.core.models import NotificationSettings  # noqa: PLC0415

        settings_obj = NotificationSettings.load()
        transactional |= set(settings_obj.transactional_events or [])
        default_disabled = set(settings_obj.default_disabled_event_types or [])
    except DatabaseError:
        logger.debug(
            "Notification settings unavailable; using built-in policy.",
            exc_info=True,
        )
    return transactional, default_disabled


def effective_transactional_event_types() -> set[str]:
    """The fixed transactional events plus admin-added transactional events."""
    return notification_policy()[0]


def member_optout_choices(*, policy=None):
    """Event choices a member can actually opt out of."""
    from neuromancers_network.inbox.models import NotificationEventType  # noqa: PLC0415

    transactional, _default_disabled = policy or notification_policy()
    return [
        (value, label)
        for value, label in NotificationEventType.choices
        if value not in transactional
    ]


def default_channels(event_type: str, policy) -> set[NotificationChannel]:
    """Return the admin-default channels when no member preference exists."""
    _transactional, default_disabled = policy
    if event_type in default_disabled:
        return set()
    return {NotificationChannel.WEBSITE, NotificationChannel.EMAIL}


def channels_for(
    user,
    event_type: str,
    *,
    policy=None,
) -> set[NotificationChannel]:
    """Return the channels enabled for *user* and *event_type*.

    Order matters: authentication, transactional events, explicit member
    preferences, then admin defaults.
    """
    if user is None or not getattr(user, "is_authenticated", False):
        return set()

    transactional, default_disabled = policy or notification_policy()
    if event_type in transactional:
        return {NotificationChannel.WEBSITE, NotificationChannel.EMAIL}

    preference = getattr(user, "notification_preference", None)
    explicit = preference.explicit_channels(event_type) if preference else None
    if explicit is not None:
        return {
            channel
            for channel, key in (
                (NotificationChannel.WEBSITE, "website"),
                (NotificationChannel.EMAIL, "email"),
            )
            if explicit[key]
        }

    if event_type in default_disabled:
        return set()
    return {NotificationChannel.WEBSITE, NotificationChannel.EMAIL}


def should_notify(
    user,
    event_type: str,
    channel: NotificationChannel = NotificationChannel.WEBSITE,
) -> bool:
    """Whether *user* should receive *event_type* on *channel*."""
    return channel in channels_for(user, event_type)
