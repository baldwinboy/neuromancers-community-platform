"""Seed the cookie registry with the cookies the site actually sets."""

from __future__ import annotations

from django.conf import settings

CookieSpec = tuple[str, str, str, str, str]


def cookie_specs() -> tuple[CookieSpec, ...]:
    """Return the registry rows derived from the active cookie settings.

    Production renames the session and CSRF cookies to ``__Secure-*`` names and
    adds the signed consent cookie; deriving the registry here keeps the policy
    page and the cookies actually set from drifting apart.
    """
    from neuromancers_network.core.consent import COOKIE_NAME as CONSENT_COOKIE_NAME  # noqa: PLC0415

    return (
        (
            settings.LANGUAGE_COOKIE_NAME,
            "This site",
            "Remembers the language you selected.",
            "1 year",
            "necessary",
        ),
        (
            "daisie_theme",
            "This site",
            "Remembers your colour theme preference.",
            "1 year",
            "necessary",
        ),
        (
            settings.SESSION_COOKIE_NAME,
            "This site",
            "Keeps you signed in and protects your session.",
            "2 weeks",
            "necessary",
        ),
        (
            settings.CSRF_COOKIE_NAME,
            "This site",
            "Protects forms against cross-site request forgery.",
            "1 year",
            "necessary",
        ),
        (
            CONSENT_COOKIE_NAME,
            "This site",
            "Remembers your cookie choices.",
            "1 year",
            "necessary",
        ),
    )


def seed_cookies(*, force: bool = False) -> None:
    """Create the code-owned cookie rows, optionally overwriting existing ones."""
    from neuromancers_network.core.models.cookies import Cookie  # noqa: PLC0415

    names = [spec[0] for spec in cookie_specs()]
    Cookie.objects.filter(provider="This site").exclude(name__in=names).update(
        is_active=False,
    )
    for name, provider, purpose, duration, category in cookie_specs():
        cookie, created = Cookie.objects.get_or_create(
            name=name,
            defaults={
                "provider": provider,
                "purpose": purpose,
                "duration": duration,
                "category": category,
                "is_active": True,
            },
        )
        if created or not force:
            continue
        cookie.provider = provider
        cookie.purpose = purpose
        cookie.duration = duration
        cookie.category = category
        cookie.is_active = True
        cookie.save()


__all__ = ["CookieSpec", "cookie_specs", "seed_cookies"]
