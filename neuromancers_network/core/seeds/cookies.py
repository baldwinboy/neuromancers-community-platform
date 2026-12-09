"""Seed the cookie registry with the cookies the site actually sets."""

from __future__ import annotations

#: (name, provider, purpose, duration, category) for every cookie the site sets.
SEED_COOKIES = (
    (
        "django_language",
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
        "sessionid",
        "This site",
        "Keeps you signed in and protects your session.",
        "2 weeks",
        "necessary",
    ),
    (
        "csrftoken",
        "This site",
        "Protects forms against cross-site request forgery.",
        "1 year",
        "necessary",
    ),
)


def seed_cookies(*, force: bool = False) -> None:
    """Create the code-owned cookie rows, optionally overwriting existing ones."""
    from neuromancers_network.core.models.cookies import Cookie  # noqa: PLC0415

    for name, provider, purpose, duration, category in SEED_COOKIES:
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


__all__ = ["SEED_COOKIES", "seed_cookies"]
