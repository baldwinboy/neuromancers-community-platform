"""Seeded allauth page overrides (SEED-11).

No content snapshot exists for these rows in the repository, so this module is
the code-owned source. ``ensure_defaults`` still creates a row for every
account view; the views in :data:`AUTH_PAGE_SPECS` are activated with the
default theme and chrome menus.
"""

from __future__ import annotations

from neuromancers_network.core.seeds.blocks import stream_data
from neuromancers_network.core.seeds.compose import header


class AuthPageSeedError(RuntimeError):
    """Raised when the auth pages cannot be seeded."""


#: ``(view, heading, kind)`` for the activated account pages.
AUTH_PAGE_SPECS: tuple[tuple[str, str, str], ...] = (
    ("account_login", "Sign in", "form"),
    ("account_signup", "Sign up", "form"),
    ("account_logout", "You have signed out", "text"),
    ("account_email", "Email addresses", "form"),
    ("account_change_password", "Change password", "form"),
    ("account_reset_password", "Reset password", "form"),
)


def _form_body(view: str, heading: str) -> list:
    from wagtail_daisIE.allauth_ui.catalogue import get_allauth_field_choices  # noqa: PLC0415

    fields = [name for name, _label in get_allauth_field_choices(view)]
    if not fields:
        message = f"No allauth fields discovered for {view!r}."
        raise AuthPageSeedError(message)

    # Explicit placement keeps every input on the bound-field path; auth_form
    # then renders only the hidden fields and the submit button.
    return stream_data(
        [
            header(heading),
            *[{"type": "auth_field", "value": {"field": name}} for name in fields],
            {
                "type": "auth_form",
                "value": {
                    "submit_label": "",
                    "submit_appearance": {},
                    "container_design": {},
                },
            },
        ],
    )


def _text_body(heading: str) -> list:
    return stream_data([header(heading)])


def _chrome():
    from wagtail_daisIE.menus.models import DaisyUIMenu  # noqa: PLC0415
    from wagtail_daisIE.models import DaisyUITheme  # noqa: PLC0415

    theme = DaisyUITheme.objects.filter(name="neuromancers").first()
    if theme is None:
        message = "Seed theme 'neuromancers' is missing."
        raise AuthPageSeedError(message)
    navigation = (
        DaisyUIMenu.objects.filter(name__in=["Navigation", "Main navigation"])
        .order_by("pk")
        .first()
    )
    footer = DaisyUIMenu.objects.filter(name="Footer").first()
    return theme, navigation, footer


def seed_auth_pages(*, force: bool = False) -> None:
    """Create or update the activated allauth page overrides."""
    from wagtail_daisIE.allauth_ui.models import AllauthPageOverride  # noqa: PLC0415

    theme, navigation, footer = _chrome()
    AllauthPageOverride.ensure_defaults()

    for view, heading, kind in AUTH_PAGE_SPECS:
        page = AllauthPageOverride.objects.get(view=view)
        page.is_active = True
        page.site = None
        page.theme = theme
        page.header_menu = navigation
        page.footer_menu = footer
        if force or not page.body:
            page.body = (
                _form_body(view, heading) if kind == "form" else _text_body(heading)
            )
        page.save()

    # Views outside the code-owned set must fall back to the stock allauth
    # template, even if an earlier seed activated an override for them.
    AllauthPageOverride.objects.exclude(
        view__in=[spec[0] for spec in AUTH_PAGE_SPECS],
    ).update(is_active=False)


__all__ = ["AUTH_PAGE_SPECS", "AuthPageSeedError", "seed_auth_pages"]
