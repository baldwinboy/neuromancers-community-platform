"""Admin-configurable cooldowns for member identity changes.

The windows live on :class:`~neuromancers_network.core.models.AccountSettings`.
Moderators bypass the cooldown so support can act without waiting.
"""

from __future__ import annotations

import logging
import math
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import DatabaseError
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

logger = logging.getLogger(__name__)

#: Conservative defaults used when the settings row cannot be read.
DEFAULT_USERNAME_COOLDOWN_DAYS = 30
DEFAULT_EMAIL_COOLDOWN_DAYS = 30


def cooldown_remaining(last_changed, days: int) -> timedelta | None:
    """Return the time left in the cooldown, or ``None`` if it has elapsed."""
    if last_changed is None or days <= 0:
        return None
    remaining = timedelta(days=days) - (timezone.now() - last_changed)
    return remaining if remaining > timedelta(0) else None


def _remaining_days(remaining: timedelta) -> int:
    return max(1, math.ceil(remaining.total_seconds() / 86400))


def _account_settings():
    from neuromancers_network.core.models import AccountSettings  # noqa: PLC0415

    try:
        return AccountSettings.load()
    except DatabaseError:
        logger.warning(
            "AccountSettings unavailable; using conservative cooldown defaults",
            exc_info=True,
        )
        return None


def _cooldown_days(field: str, default: int) -> int:
    settings_obj = _account_settings()
    value = getattr(settings_obj, field, default)
    return int(value if value is not None else default)


def ensure_username_change_allowed(user) -> None:
    """Raise ``ValidationError`` while the username cooldown is active."""
    if user is None or getattr(user, "is_moderator", False):
        return
    remaining = cooldown_remaining(
        getattr(user, "username_changed_at", None),
        _cooldown_days(
            "username_change_cooldown_days",
            DEFAULT_USERNAME_COOLDOWN_DAYS,
        ),
    )
    if remaining is not None:
        raise ValidationError(
            _(
                "You can change your username again in %(days)s day(s).",
            )
            % {"days": _remaining_days(remaining)},
            code="username_cooldown",
        )


def ensure_email_change_allowed(user) -> None:
    """Raise ``ValidationError`` while the email cooldown is active."""
    if user is None or getattr(user, "is_moderator", False):
        return
    remaining = cooldown_remaining(
        getattr(user, "email_changed_at", None),
        _cooldown_days(
            "email_change_cooldown_days",
            DEFAULT_EMAIL_COOLDOWN_DAYS,
        ),
    )
    if remaining is not None:
        raise ValidationError(
            _(
                "You can change your email address again in %(days)s day(s).",
            )
            % {"days": _remaining_days(remaining)},
            code="email_cooldown",
        )
