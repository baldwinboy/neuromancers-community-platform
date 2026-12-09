"""Project policy for ``django-email-validators`` on user email addresses.

All package imports are confined to this module. Forms, models and tests call
these functions so the non-disposable, typo, MX and uniqueness rules cannot
drift apart.
"""

from __future__ import annotations

from django.conf import settings
from django_email_validators import get_queryset_by_email
from django_email_validators import get_user_queryset_by_email
from django_email_validators import validate_email_mx
from django_email_validators import validate_email_non_disposable
from django_email_validators import validate_email_provider_typo


def _normalise(value: str | None) -> str:
    return (value or "").strip().lower()


def _check_mx() -> bool:
    return bool(getattr(settings, "EMAIL_VALIDATION_CHECK_MX", False))


def _dot_insensitive() -> bool:
    return bool(getattr(settings, "EMAIL_VALIDATION_DOT_INSENSITIVE", True))


def _subaddress_insensitive() -> bool:
    return bool(getattr(settings, "EMAIL_VALIDATION_SUBADDRESS_INSENSITIVE", True))


def validate_user_email(value: str | None) -> None:
    """Validate syntax, disposability, likely typos and optional MX records."""
    email = _normalise(value)
    if not email:
        return
    validate_email_non_disposable(email)
    validate_email_provider_typo(email)
    if _check_mx():
        validate_email_mx(email)


def user_email_conflict_exists(value: str | None, *, exclude_pk=None) -> bool:
    """Return whether *value* maps to another user's inbox."""
    email = _normalise(value)
    if not email:
        return False
    return get_user_queryset_by_email(
        email,
        field="email",
        exclude_pk=exclude_pk,
        dot_insensitive=_dot_insensitive(),
        subaddress_insensitive=_subaddress_insensitive(),
    ).exists()


def email_address_conflict_exists(
    value: str | None,
    *,
    exclude_user_pk=None,
) -> bool:
    """Return whether allauth has an EmailAddress mapping to the same inbox."""
    email = _normalise(value)
    if not email:
        return False
    from allauth.account.models import EmailAddress  # noqa: PLC0415

    queryset = EmailAddress.objects.all()
    if exclude_user_pk is not None:
        queryset = queryset.exclude(user_id=exclude_user_pk)
    return get_queryset_by_email(
        email,
        queryset,
        field="email",
        dot_insensitive=_dot_insensitive(),
        subaddress_insensitive=_subaddress_insensitive(),
    ).exists()


def email_conflict_exists(value: str | None, *, exclude_user_pk=None) -> bool:
    """Return whether *value* conflicts with a User or allauth EmailAddress."""
    return user_email_conflict_exists(
        value,
        exclude_pk=exclude_user_pk,
    ) or email_address_conflict_exists(
        value,
        exclude_user_pk=exclude_user_pk,
    )


__all__ = [
    "email_address_conflict_exists",
    "email_conflict_exists",
    "user_email_conflict_exists",
    "validate_user_email",
]
