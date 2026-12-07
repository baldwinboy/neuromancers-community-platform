"""Tests for cached base-template chrome and the JIT loading screen."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from django.core.cache import cache
from django.template.loader import render_to_string
from django.test import RequestFactory
from wagtail.models import Site
from wagtail_daisIE.models import DaisyUITheme
from wagtail_daisIE.models import DaisyUIThemeColors

from neuromancers_network.core import chrome
from neuromancers_network.core.context_processors import site_chrome

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def theme():
    theme, _created = DaisyUITheme.objects.get_or_create(
        name="neuromancers",
        defaults={"default": True},
    )
    if not theme.colors.exists():
        DaisyUIThemeColors.objects.create(theme=theme)
    return theme


def test_theme_payload_matches_package_rendering(theme):
    payload = chrome.theme_payload(theme.name)

    assert payload["full_css"] == render_to_string(
        "wagtail_daisIE/tags/full_css.html",
        {"theme": theme},
    )
    assert payload["css"] == render_to_string(
        "wagtail_daisIE/tags/theme.html",
        {"theme": theme},
    )
    assert payload["primary_content"] == theme.colors.first().primary_content


def test_theme_payload_is_cached(theme, django_assert_num_queries):
    chrome.theme_payload("neuromancers")

    with django_assert_num_queries(0):
        payload = chrome.theme_payload("neuromancers")

    assert payload["full_css"]


def test_theme_save_invalidates_chrome(theme):
    first = chrome.theme_payload("neuromancers")

    theme.save()

    second = chrome.theme_payload("neuromancers")
    assert second is not first
    assert second["full_css"]


def test_spinner_background_uses_selected_theme_primary_content(theme):
    colors = theme.colors.first()
    colors.primary_content = "#112233ff"
    colors.save()

    assert chrome.spinner_background_color("neuromancers") == "#112233ff"


def test_spinner_background_falls_back_to_default_theme(theme):
    colors = theme.colors.first()
    colors.primary_content = "#445566ff"
    colors.save()

    assert chrome.spinner_background_color(None) == "#445566ff"


def test_spinner_background_uses_white_only_without_themes():
    DaisyUITheme.objects.all().delete()
    cache.clear()

    assert (
        chrome.spinner_background_color("missing")
        == chrome.SPINNER_FALLBACK_BACKGROUND_COLOR
    )


def test_alternate_theme_name_is_cached(django_assert_num_queries):
    chrome.alternate_theme_name()

    with django_assert_num_queries(0):
        chrome.alternate_theme_name()


def test_favicon_payload_uses_128_rendition(monkeypatch):
    request = RequestFactory().get("/", HTTP_HOST="localhost")
    fake_favicon = SimpleNamespace(
        image_id=1,
        rendition_url=lambda size: f"/media/favicon-{size}.png",
        apple_icons=list,
        icons=list,
        tile_image=lambda: "",
        theme_color="#ffffff",
        background_color="#ffffff",
    )
    fake_site = SimpleNamespace(site_name="Test Site")

    monkeypatch.setattr(
        Site,
        "find_for_request",
        staticmethod(lambda _request: fake_site),
    )
    monkeypatch.setattr(
        "wagtail_daisIE.assets.models.DaisyUIFavicon.for_request",
        classmethod(lambda _cls, _request: fake_favicon),
    )

    payload = chrome.favicon_payload(request)

    assert payload["spinner_favicon_url"] == "/media/favicon-128x128.png"
    assert payload["site_name"] == "Test Site"


def test_favicon_payload_is_cached(monkeypatch, django_assert_num_queries):
    request = RequestFactory().get("/", HTTP_HOST="localhost")
    monkeypatch.setattr(
        Site,
        "find_for_request",
        staticmethod(lambda _request: SimpleNamespace(site_name="Test Site")),
    )
    monkeypatch.setattr(
        "wagtail_daisIE.assets.models.DaisyUIFavicon.for_request",
        classmethod(lambda _cls, _request: None),
    )

    chrome.favicon_payload(request)

    with django_assert_num_queries(0):
        chrome.favicon_payload(request)


def test_site_chrome_context_is_cached(
    settings,
    monkeypatch,
    django_assert_num_queries,
):
    settings.CSS_JIT_ENABLED = True
    request = RequestFactory().get("/", HTTP_HOST="localhost")
    monkeypatch.setattr(
        Site,
        "find_for_request",
        staticmethod(lambda _request: SimpleNamespace(site_name="Test Site")),
    )
    monkeypatch.setattr(
        "wagtail_daisIE.assets.models.DaisyUIFavicon.for_request",
        classmethod(lambda _cls, _request: None),
    )
    site_chrome(request)

    with django_assert_num_queries(0):
        context = site_chrome(request)

    assert context["site_name"] == "Test Site"
    assert context["css_jit_enabled"] is True
    assert "daisyui_alternate_theme_name" in context


def test_jit_loader_uses_theme_background_and_accessible_text():
    html = render_to_string(
        "core/includes/jit_loader.html",
        {
            "css_jit_enabled": True,
            "spinner_background_color": "#112233ff",
            "jit_spinner_timeout_ms": 20000,
        },
    )

    assert "background-color: #112233ff" in html
    assert "daisie:tailwind-ready" in html
    assert "daisie:tailwind-error" in html
    assert "prefers-reduced-motion" in html
    assert "aria-busy" not in html


def test_jit_loader_body_has_128_favicon_and_status_text():
    html = render_to_string(
        "core/includes/jit_loader_body.html",
        {
            "css_jit_enabled": True,
            "spinner_favicon_url": "/media/favicon-128x128.png",
            "site_name": "Test Site",
        },
    )

    assert 'role="status"' in html
    assert 'width="128"' in html
    assert 'height="128"' in html
    assert 'alt="Test Site"' in html
    assert "Loading..." in html
    assert "aria-busy" not in html


def test_base_template_and_loader_templates_compile():
    from django.template.loader import get_template  # noqa: PLC0415

    assert get_template("base.html")
    assert get_template("core/includes/jit_loader.html")
    assert get_template("core/includes/jit_loader_body.html")
