"""Internal event bus.

``emit`` is the single entry point that domain code (or signal receivers) calls
when a business event happens. It appends a row to ``NotificationEventLog``
(the durable store / "webhook source") and then notifies every registered,
active ``EventSubscriber`` whose ``event_type`` matches.

The bus is deliberately failure-isolated: subscriber errors are logged, never
raised, so recording an event can never break the caller's transaction.
"""

from __future__ import annotations

import logging

from .links import notification_link
from .models.event_type import NotificationEventType
from .registry import get_subscriber_models
from .services import NotificationChannel
from .services import channels_for
from .services import notification_policy

logger = logging.getLogger(__name__)


class UnknownEventTypeError(ValueError):
    """Raised when ``emit`` is called with an unrecognized event type."""

    def __init__(self, event_type):
        super().__init__(f"Unknown event type: {event_type!r}")


def emit(event_type, *, payload=None, event_ref=""):
    """Record *event_type* and dispatch it to active subscribers.

    Parameters
    ----------
    event_type : str | NotificationEventType
        One of :class:`NotificationEventType`.
    payload : dict | None
        Normalized context snapshot; see ``NotificationEventLog.payload``.
    event_ref : str
        Optional stable reference for dedupe/idempotency, e.g.
        ``"meetingrequest.42.cancelled"``.

    Returns
    -------
    NotificationEventLog
        The stored event row (also handed to subscribers).

    Raises
    ------
    UnknownEventTypeError
        If *event_type* is not a known :class:`NotificationEventType`.
    """
    if event_type not in NotificationEventType.values:
        raise UnknownEventTypeError(event_type)

    from .models.event_log import NotificationEventLog  # noqa: PLC0415

    log_entry = NotificationEventLog.objects.create(
        event_type=event_type,
        payload=payload or {},
        event_ref=event_ref or "",
    )
    _dispatch(log_entry)
    return log_entry


def persist_notifications(log_entry) -> None:
    """Materialise one in-app ``Notification`` per opted-in recipient."""
    from django.contrib.auth import get_user_model  # noqa: PLC0415

    from .models.notification import Notification  # noqa: PLC0415

    payload = log_entry.payload or {}
    if payload.get("skip_in_app"):
        return
    ids = [pk for pk in (payload.get("recipient_user_ids") or []) if pk is not None]
    if not ids:
        return

    event_type = log_entry.event_type
    title = str(NotificationEventType(event_type).label)
    event_ref = log_entry.event_ref or f"nel:{log_entry.pk}"
    meta = payload.get("meta")
    meta = meta if isinstance(meta, dict) else {}
    body = str(meta.get("meeting_title") or meta.get("reason") or "")

    policy = notification_policy()
    users = (
        get_user_model()
        .objects.filter(pk__in=ids)
        .select_related(
            "notification_preference",
        )
    )
    recipients = [
        user
        for user in users
        if NotificationChannel.WEBSITE in channels_for(user, event_type, policy=policy)
    ]
    if not recipients:
        return

    existing = set(
        Notification.objects.filter(
            recipient__in=recipients,
            event_ref=event_ref,
        ).values_list("recipient_id", flat=True),
    )
    link_cache: dict = {}
    to_create = [
        Notification(
            recipient=user,
            event_type=event_type,
            title=title,
            body=body,
            link_url=notification_link(
                user,
                event_type,
                payload,
                _cache=link_cache,
            ),
            event_ref=event_ref,
        )
        for user in recipients
        if user.pk not in existing
    ]
    if to_create:
        Notification.objects.bulk_create(to_create, ignore_conflicts=True)


def _dispatch(log_entry) -> None:
    """Materialise in-app notifications, then call matching subscribers."""
    try:
        persist_notifications(log_entry)
    except Exception:
        logger.exception(
            "Could not persist notifications for event %s",
            log_entry.event_type,
        )
    for subscriber in collect_active_subscribers(log_entry.event_type):
        try:
            subscriber.handle_event(log_entry)
        except Exception:
            # Subscriber failures must never break the caller's transaction.
            logger.exception(
                "Subscriber %r failed handling event %s",
                subscriber,
                log_entry.event_type,
            )


def collect_active_subscribers(event_type):
    """Yield active subscriber instances registered for *event_type*."""
    for model in get_subscriber_models():
        manager = getattr(model, "_default_manager", None)
        if manager is None:
            manager = getattr(model, "objects", None)
        if manager is None:
            continue
        yield from manager.filter(is_active=True, event_type=event_type)
