"""Seeded DaisIE error pages (SEED-11).

The status codes are fixed by the DaisIE error handler middleware.
"""

from __future__ import annotations

#: Status code to the page title seeded for it.
ERROR_PAGES: dict[int, str] = {
    400: "Bad request",
    401: "Not authorised",
    403: "Forbidden",
    404: "Page not found",
    429: "Too many requests",
    500: "Something went wrong",
}


class ErrorPageSeedError(RuntimeError):
    """Raised when the error pages cannot be seeded."""


def _default_theme():
    from wagtail_daisIE.models import DaisyUITheme  # noqa: PLC0415

    theme = DaisyUITheme.objects.filter(name="neuromancers").first()
    if theme is None:
        message = "Seed theme 'neuromancers' is missing."
        raise ErrorPageSeedError(message)
    return theme


def seed_error_pages(*, force: bool = False) -> None:
    """Create or update one ``ErrorPage`` per :data:`ERROR_PAGES` entry.

    ``force`` rewrites existing rows; without it the seeder only fills gaps.
    """
    from wagtail_daisIE.errors.models import ErrorPage  # noqa: PLC0415

    theme = _default_theme()
    for status_code, title in ERROR_PAGES.items():
        page, created = ErrorPage.objects.get_or_create(
            status_code=status_code,
            defaults={
                "title": title,
                "is_active": True,
                "page_theme": theme,
            },
        )
        if created:
            continue
        if force:
            page.title = title
            page.is_active = True
            page.page_theme = theme
            page.save()

    # Status codes are a closed set owned by the error handler; a row left
    # behind by an older seed would shadow the current title.
    ErrorPage.objects.exclude(status_code__in=ERROR_PAGES).delete()


__all__ = ["ERROR_PAGES", "ErrorPageSeedError", "seed_error_pages"]
