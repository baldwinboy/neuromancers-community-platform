"""SEED-11: auth page overrides, error pages and reusable blocks."""

from __future__ import annotations

import pytest
from wagtail_daisIE.allauth_ui.catalogue import get_allauth_view_choices
from wagtail_daisIE.allauth_ui.models import AllauthPageOverride
from wagtail_daisIE.errors.models import ErrorPage
from wagtail_daisIE.models import DaisyUITheme
from wagtail_daisIE.models import ReusableBlock

from neuromancers_network.core.seeds.auth_pages import AUTH_PAGE_SPECS
from neuromancers_network.core.seeds.auth_pages import seed_auth_pages
from neuromancers_network.core.seeds.content import _clear_reusable_blocks
from neuromancers_network.core.seeds.errors import ERROR_PAGES
from neuromancers_network.core.seeds.errors import seed_error_pages
from neuromancers_network.core.seeds.pages import seed_pages
from neuromancers_network.core.seeds.themes import seed_themes

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def seeded(home):
    seed_themes()
    seed_pages()


@pytest.fixture
def home():
    from neuromancers_network.core.models import HomePage  # noqa: PLC0415

    return HomePage.objects.live().first().specific


@pytest.fixture
def theme():
    return DaisyUITheme.objects.get(name="neuromancers")


def test_auth_pages_are_recreated(theme):
    seed_auth_pages(force=True)

    assert AllauthPageOverride.objects.count() == len(get_allauth_view_choices())
    active = set(
        AllauthPageOverride.objects.filter(is_active=True).values_list(
            "view",
            flat=True,
        ),
    )
    assert active == {view for view, _heading, _kind in AUTH_PAGE_SPECS}
    active_rows = AllauthPageOverride.objects.filter(is_active=True)
    assert not active_rows.exclude(theme=theme).exists()
    assert not active_rows.filter(header_menu__isnull=True).exists()
    assert not active_rows.filter(footer_menu__isnull=True).exists()


def test_error_pages_are_recreated(theme):
    seed_error_pages(force=True)

    assert set(ErrorPage.objects.values_list("status_code", flat=True)) == set(
        ERROR_PAGES,
    )
    assert not ErrorPage.objects.filter(is_active=False).exists()
    assert not ErrorPage.objects.exclude(page_theme=theme).exists()


def test_reusable_blocks_are_empty():
    _clear_reusable_blocks()
    assert ReusableBlock.objects.count() == 0


def test_auth_and_error_seeding_is_idempotent():
    seed_auth_pages(force=True)
    seed_error_pages(force=True)
    before = (AllauthPageOverride.objects.count(), ErrorPage.objects.count())

    seed_auth_pages(force=True)
    seed_error_pages(force=True)

    assert (AllauthPageOverride.objects.count(), ErrorPage.objects.count()) == before
