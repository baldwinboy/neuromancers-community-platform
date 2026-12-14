"""Account service helpers for identity and lifecycle changes."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from django.db import transaction
from django.utils import timezone

from neuromancers_network.core.audit import record_audit
from neuromancers_network.inbox.events import emit
from neuromancers_network.inbox.payloads import account_lifecycle_payload
from neuromancers_network.inbox.payloads import identity_change_payload
from neuromancers_network.users.utils import normalize_email

if TYPE_CHECKING:
    from allauth.account.models import EmailAddress

    from neuromancers_network.users.models import User as UserType


logger = logging.getLogger(__name__)


def _announce(  # noqa: PLR0913
    event_type: str,
    action: str,
    user,
    *,
    payload: dict,
    actor=None,
    request=None,
    reason: str = "",
) -> None:
    """Emit a bus event and write an audit row, both best-effort.

    The domain write that preceded this call is already committed, so a
    notification or audit failure must never roll it back or raise.
    """
    try:
        emit(
            event_type,
            payload=payload,
            event_ref=f"user.{user.pk}.{event_type}.{timezone.now().isoformat()}",
        )
    except Exception:
        logger.exception("Failed to emit %s for user %s", event_type, user.pk)
    try:
        record_audit(
            action=action,
            actor=actor,
            user=user,
            request=request,
            event_type=event_type,
            reason=reason,
        )
    except Exception:
        logger.exception("Failed to audit %s for user %s", action, user.pk)


def record_username_change(user, old_username: str) -> None:
    """Stamp the username cooldown, then announce and audit the change.

    Stamping is mandatory (it drives the cooldown); the notification and audit
    side effects are best-effort so they can never break the member's save.
    """
    user.username_changed_at = timezone.now()
    user.save(update_fields=["username_changed_at"])

    _announce(
        "username_changed",
        "account.username_change",
        user,
        payload=identity_change_payload(
            user,
            field="username",
            actor=user,
            recipients=[user],
        ),
        actor=user,
    )


def _unpublish_meetings(user) -> None:
    from neuromancers_network.meetings.models import Meeting  # noqa: PLC0415
    from neuromancers_network.meetings.models import MeetingStatus  # noqa: PLC0415

    published = Meeting.objects.filter(peer=user, status=MeetingStatus.PUBLISHED)
    for meeting in published:
        meeting.unpublish()
        meeting.save(validate=False, update_fields=["status", "updated_at"])


def _cancel_bookings_for_peer(user) -> None:
    """Cancel the departing peer's active bookings and refund paid sessions."""
    from neuromancers_network.meetings.services import cancel_and_refund_for_peer  # noqa: PLC0415

    cancel_and_refund_for_peer(user)


def _set_calendar_token_active(user, *, active: bool) -> None:
    token = getattr(user, "calendar_feed_token", None)
    if token is not None and token.is_active != active:
        token.is_active = active
        token.save(update_fields=["is_active", "updated_at"])


def _delete_calendar_connections(user) -> None:
    """Remove external calendar connections and their cached data."""
    from neuromancers_network.core.models import CalendarConnection  # noqa: PLC0415

    try:
        CalendarConnection.objects.filter(user=user).delete()
    except Exception:
        logger.exception("Failed to delete calendar connections for user %s", user.pk)


def deactivate_account(user, *, actor=None, request=None, reason: str = "") -> None:
    """Deactivate *user*: block sign-in, withdraw content, revoke feeds/sessions.

    Idempotent. Meetings are unpublished (not deleted) so they can be
    republished after reactivation; the calendar feed token is deactivated and
    every tracked and untracked session is ended. A repeat call still revokes
    sessions, repairing a previous attempt that saved the flags but failed to
    revoke.
    """
    if user is None:
        return

    from neuromancers_network.users.sessions import end_sessions_for_user  # noqa: PLC0415

    if user.deactivated_at is not None:
        end_sessions_for_user(user, request=request)
        # Repair a previous attempt that saved the flags but failed before
        # withdrawing content or requesting refunds.
        _unpublish_meetings(user)
        _cancel_bookings_for_peer(user)
        _set_calendar_token_active(user, active=False)
        _delete_calendar_connections(user)
        return

    user.is_active = False
    user.deactivated_at = timezone.now()
    user.deactivation_reason = (reason or "").strip()
    user.save(update_fields=["is_active", "deactivated_at", "deactivation_reason"])

    end_sessions_for_user(user, request=request)

    _unpublish_meetings(user)
    _cancel_bookings_for_peer(user)
    _set_calendar_token_active(user, active=False)
    _delete_calendar_connections(user)

    _announce(
        "account_deactivated",
        "account.deactivate",
        user,
        payload=account_lifecycle_payload(
            user,
            actor=actor,
            recipients=[user],
            reason=user.deactivation_reason,
        ),
        actor=actor,
        request=request,
        reason=user.deactivation_reason,
    )


def _cancel_pending_deletion(user) -> bool:
    """Cancel a pending account deletion, returning whether one existed."""
    from neuromancers_network.moderation.models import AccountDeletionRequest  # noqa: PLC0415
    from neuromancers_network.moderation.models import DeletionStatus  # noqa: PLC0415

    deletion = AccountDeletionRequest.objects.filter(
        user=user,
        status=DeletionStatus.PENDING,
    ).first()
    if deletion is None:
        return False
    deletion.status = DeletionStatus.CANCELLED
    deletion.save(update_fields=["status", "updated_at"])
    return True


def reactivate_account(user, *, actor=None, request=None) -> None:
    """Reactivate *user*: restore sign-in and the calendar feed token.

    Cancels any pending deletion so a reactivated account is never purged.
    Meetings stay unpublished; the member republishes them deliberately.
    Idempotent.
    """
    if user is None or user.deactivated_at is None:
        return

    cancelled_deletion = _cancel_pending_deletion(user)

    user.is_active = True
    user.deactivated_at = None
    user.deactivation_reason = ""
    user.save(update_fields=["is_active", "deactivated_at", "deactivation_reason"])

    _set_calendar_token_active(user, active=True)

    if cancelled_deletion:
        _announce(
            "account_deletion_cancelled",
            "account.deletion.cancel",
            user,
            payload=account_lifecycle_payload(
                user,
                actor=actor,
                recipients=[user],
            ),
            actor=actor,
            request=request,
        )
    _announce(
        "account_reactivated",
        "account.reactivate",
        user,
        payload=account_lifecycle_payload(
            user,
            actor=actor,
            recipients=[user],
        ),
        actor=actor,
        request=request,
    )


def sync_email_address(user: UserType) -> EmailAddress | None:
    """Ensure ``user.email`` has a canonical primary allauth EmailAddress row.

    The matching address is made primary, demoting any other primary. Existing
    verification state is never downgraded. Idempotent and serialized per user.
    """
    from allauth.account.models import EmailAddress  # noqa: PLC0415
    from django.contrib.auth import get_user_model  # noqa: PLC0415

    if user.pk is None:
        return None

    with transaction.atomic():
        locked_user = get_user_model().objects.select_for_update().get(pk=user.pk)
        email = normalize_email(locked_user.email)
        if not email:
            return None

        address = (
            EmailAddress.objects.filter(user_id=user.pk, email__iexact=email)
            .order_by("-verified", "-primary", "pk")
            .first()
        )
        if address is None:
            address = EmailAddress.objects.create(
                user_id=user.pk,
                email=email,
                verified=False,
                primary=False,
            )
        elif address.email != email:
            address.email = email
            address.save(update_fields=["email"])

        EmailAddress.objects.filter(
            user_id=user.pk,
            primary=True,
        ).exclude(pk=address.pk).update(primary=False)

        if not address.primary:
            address.primary = True
            address.save(update_fields=["primary"])

        return address
