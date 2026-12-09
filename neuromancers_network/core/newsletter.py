"""Newsletter audience membership and signed unsubscribe links."""

from __future__ import annotations

from typing import TYPE_CHECKING
from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.signing import BadSignature
from django.core.signing import SignatureExpired
from django.core.signing import dumps
from django.core.signing import loads
from django.core.validators import validate_email
from django.db.models import Q
from django.urls import reverse

if TYPE_CHECKING:
    from django.http import HttpRequest
    from wagtail_daisIE.notifications.models import Audience


NEWSLETTER_AUDIENCE_NAME = "Newsletter"
UNSUBSCRIBE_SALT = "ourcarenetwork.newsletter.unsubscribe"


def normalise_email(value: str) -> str:
    return value.strip().lower()


def newsletter_audience() -> Audience:
    """Return the manual audience used by the footer signup."""
    from wagtail_daisIE.notifications.models import Audience  # noqa: PLC0415

    audience, _created = Audience.objects.get_or_create(
        name=NEWSLETTER_AUDIENCE_NAME,
        defaults={
            "kind": Audience.Kind.MANUAL,
            "description": "Footer newsletter signups.",
            "is_active": True,
        },
    )
    updates = []
    if audience.kind != Audience.Kind.MANUAL:
        audience.kind = Audience.Kind.MANUAL
        updates.append("kind")
    if not audience.is_active:
        audience.is_active = True
        updates.append("is_active")
    if updates:
        audience.save(update_fields=updates)
    return audience


def _request_user(request: HttpRequest | None):
    if request is None:
        return None
    user = getattr(request, "user", None)
    if user is None or not getattr(user, "is_authenticated", False):
        return None
    return user


def is_newsletter_subscriber(request: HttpRequest | None) -> bool:
    """Return True when the signed-in user's email is actively subscribed."""
    from wagtail_daisIE.notifications.models import AudienceMember  # noqa: PLC0415

    user = _request_user(request)
    if user is None:
        return False
    email = normalise_email(getattr(user, "email", "") or "")
    if not email:
        return False
    return (
        AudienceMember.objects.filter(
            audience__name=NEWSLETTER_AUDIENCE_NAME,
            is_active=True,
        )
        .filter(Q(email__iexact=email) | Q(user_id=user.pk))
        .exists()
    )


def is_not_newsletter_subscriber(request: HttpRequest | None) -> bool:
    """Return True for anonymous visitors and unsubscribed signed-in users."""
    return not is_newsletter_subscriber(request)


def build_unsubscribe_token(email: str) -> str:
    normalised = normalise_email(email)
    validate_email(normalised)
    return dumps(normalised, salt=UNSUBSCRIBE_SALT, compress=True)


def parse_unsubscribe_token(token: str) -> str | None:
    try:
        value = loads(token, salt=UNSUBSCRIBE_SALT, max_age=None)
    except BadSignature, SignatureExpired, TypeError, ValueError:
        return None
    if not isinstance(value, str):
        return None
    email = normalise_email(value)
    try:
        validate_email(email)
    except ValidationError:
        return None
    return email


def recipient_email(recipient: Any) -> str:
    if recipient is None:
        return ""
    value = recipient if isinstance(recipient, str) else getattr(recipient, "email", "")
    return normalise_email(str(value or ""))


def unsubscribe_url_for_recipient(recipient: Any) -> str:
    """Return a signed unsubscribe URL for an email or user recipient."""
    email = recipient_email(recipient)
    if not email:
        return ""
    try:
        token = build_unsubscribe_token(email)
    except ValidationError:
        return ""

    path = reverse("newsletter_unsubscribe", args=[token])
    from wagtail.models import Site  # noqa: PLC0415

    site = Site.objects.filter(is_default_site=True).first() or Site.objects.first()
    root = getattr(site, "root_url", "") if site is not None else ""
    if not root:
        root = getattr(settings, "WAGTAILADMIN_BASE_URL", "") or ""
    return f"{root.rstrip('/')}{path}" if root else path


def deactivate_subscriptions_for_email(email: str) -> int:
    """Deactivate every active membership matching the normalised email."""
    from wagtail_daisIE.notifications.models import AudienceMember  # noqa: PLC0415

    normalised = normalise_email(email)
    if not normalised:
        return 0
    return (
        AudienceMember.objects.filter(is_active=True)
        .filter(Q(email__iexact=normalised) | Q(user__email__iexact=normalised))
        .update(is_active=False)
    )


__all__ = [
    "NEWSLETTER_AUDIENCE_NAME",
    "UNSUBSCRIBE_SALT",
    "build_unsubscribe_token",
    "deactivate_subscriptions_for_email",
    "is_newsletter_subscriber",
    "is_not_newsletter_subscriber",
    "newsletter_audience",
    "normalise_email",
    "parse_unsubscribe_token",
    "recipient_email",
    "unsubscribe_url_for_recipient",
]
