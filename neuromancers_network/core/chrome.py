"""Cached base-template chrome: theme CSS, alternate theme and favicon.

The base template is rendered for almost every response. Without a cache it
reloads the active theme's related rows, the alternate theme and the favicon
renditions on every request. This module stores only plain strings/dicts and
invalidates them with a generation key whenever a chrome model changes.

Request-dependent values (consent, audience rules, admin scripts) are
deliberately not cached here.
"""

from __future__ import annotations

import logging
import uuid
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version
from typing import TYPE_CHECKING
from typing import TypedDict
from typing import cast

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import DisallowedHost
from django.template.loader import render_to_string
from django.templatetags.static import static
from django.urls import NoReverseMatch
from django.urls import reverse

if TYPE_CHECKING:
    from django.http import HttpRequest

logger = logging.getLogger(__name__)

CHROME_CACHE_VERSION = "v1"
CHROME_CACHE_TTL = 300
GENERATION_KEY = "core.chrome.generation"
SPINNER_FALLBACK_BACKGROUND_COLOR = "#ffffff"
STATIC_FALLBACK_FAVICON = "images/favicons/favicon.ico"

try:
    DAISIE_VERSION = version("wagtail-daisie")
except PackageNotFoundError:  # pragma: no cover - installed in all deployments
    DAISIE_VERSION = "unknown"

_THEME_PREFETCH = (
    "colors",
    "radii",
    "sizes",
    "effects",
    "background",
    "background__layers",
    "background__layers__stops",
    "background__layers__image",
    "fonts",
    "fonts__font_families",
    "fonts__font_families__fallbacks",
    "font_cdns",
)

_EMPTY_THEME_PAYLOAD = {
    "full_css": "",
    "css": "",
    "font_css": "",
    "background_css": "",
    "primary_content": "",
}


class ThemeIndex(TypedDict):
    default: str
    themes: list[str]


def _generation() -> str:
    try:
        value = cache.get(GENERATION_KEY)
        if value:
            return str(value)
        value = uuid.uuid4().hex
        cache.add(GENERATION_KEY, value, None)
        return str(cache.get(GENERATION_KEY) or value)
    except Exception:  # cache backend boundary
        logger.warning("Chrome cache generation read failed", exc_info=True)
        return "0"


def bust_chrome_cache(**kwargs) -> None:
    """Invalidate every cached chrome value (connected to model signals)."""
    try:
        cache.set(GENERATION_KEY, uuid.uuid4().hex, None)
    except Exception:  # cache backend boundary
        logger.warning("Chrome cache invalidation failed", exc_info=True)


def _key(kind: str, *parts: object) -> str:
    suffix = ":".join(str(part) for part in parts)
    return (
        f"core.chrome:{CHROME_CACHE_VERSION}:{DAISIE_VERSION}:"
        f"{_generation()}:{kind}:{suffix}"
    )


def _cache_get(key: str):
    try:
        return cache.get(key)
    except Exception:  # cache backend boundary
        logger.warning("Chrome cache read failed", exc_info=True)
        return None


def _cache_set(key: str, value) -> None:
    try:
        cache.set(key, value, CHROME_CACHE_TTL)
    except Exception:  # cache backend boundary
        logger.warning("Chrome cache write failed", exc_info=True)


def _empty_theme_payload() -> dict[str, str]:
    return dict(_EMPTY_THEME_PAYLOAD)


def theme_payload(name: str | None) -> dict[str, str]:
    """Return cached rendering inputs for one theme name."""
    if not name:
        return _empty_theme_payload()

    key = _key("theme", name)
    cached = _cache_get(key)
    if isinstance(cached, dict):
        return cached

    from wagtail_daisIE.models import DaisyUITheme  # noqa: PLC0415

    try:
        theme = (
            DaisyUITheme.objects.prefetch_related(*_THEME_PREFETCH)
            .filter(name=name)
            .first()
        )
    except Exception:  # database boundary (e.g. error page with DB down)
        logger.warning("Could not load theme %r", name, exc_info=True)
        return _empty_theme_payload()

    if theme is None:
        payload = _empty_theme_payload()
        _cache_set(key, payload)
        return payload

    try:
        colors = theme.colors.first()
        payload = {
            "full_css": render_to_string(
                "wagtail_daisIE/tags/full_css.html",
                {"theme": theme},
            ),
            "css": render_to_string(
                "wagtail_daisIE/tags/theme.html",
                {"theme": theme},
            ),
            "font_css": render_to_string(
                "wagtail_daisIE/tags/font_css.html",
                {"theme": theme},
            ),
            "background_css": render_to_string(
                "wagtail_daisIE/tags/background_css.html",
                {"theme": theme},
            ),
            "primary_content": colors.primary_content if colors else "",
        }
    except Exception:  # template/database boundary
        logger.warning("Could not render theme %r", name, exc_info=True)
        return _empty_theme_payload()

    _cache_set(key, payload)
    return payload


def theme_index() -> ThemeIndex:
    """Return the cached default theme name and ordered theme names."""
    key = _key("theme-index")
    cached = _cache_get(key)
    if isinstance(cached, dict):
        return cast("ThemeIndex", cached)

    from wagtail_daisIE.models import DaisyUITheme  # noqa: PLC0415

    try:
        rows = list(
            DaisyUITheme.objects.order_by("name").values_list("name", "default"),
        )
    except Exception:  # database boundary
        logger.warning("Could not load theme index", exc_info=True)
        return {"default": "", "themes": []}

    payload: ThemeIndex = {
        "default": next((name for name, is_default in rows if is_default), ""),
        "themes": [name for name, _is_default in rows],
    }
    _cache_set(key, payload)
    return payload


def default_theme_name() -> str:
    index = theme_index()
    default = str(index.get("default") or "")
    if default:
        return default
    themes = list(index.get("themes") or [])
    return str(themes[0]) if themes else ""


def alternate_theme_name() -> str | None:
    index = theme_index()
    themes = list(index.get("themes") or [])
    if not themes:
        return None
    default = str(index.get("default") or "")
    if default:
        return next((name for name in themes if name != default), None)
    return themes[0]


def spinner_background_color(theme_name: str | None) -> str:
    """Return ``primary_content`` for the active/default theme.

    ``primary_content`` is the foreground colour paired with the theme's
    primary colour and is the requested default surface for the loading screen.
    Only a site with no theme or no colour data falls back to white.
    """
    candidates = [theme_name, default_theme_name()]
    for name in candidates:
        if not name:
            continue
        color = theme_payload(name).get("primary_content", "")
        if color:
            return color
    return SPINNER_FALLBACK_BACKGROUND_COLOR


def _request_host(request: HttpRequest | None) -> str:
    if request is None:
        return ""
    try:
        return request.get_host().lower()
    except DisallowedHost:
        return str(request.headers.get("host", "")).lower()


def _favicon_url(name: str) -> str:
    try:
        return reverse(f"wagtail_daisIE_favicon:{name}")
    except NoReverseMatch:
        return ""


def favicon_payload(request: HttpRequest | None) -> dict[str, str]:
    """Return cached favicon markup, 128px icon URL and site name."""
    key = _key("favicon", _request_host(request) or "default")
    cached = _cache_get(key)
    if isinstance(cached, dict):
        return cached

    from wagtail.models import Site  # noqa: PLC0415
    from wagtail_daisIE.assets.models import DaisyUIFavicon  # noqa: PLC0415

    site_name = getattr(settings, "WAGTAIL_SITE_NAME", "")
    icon_128 = static(STATIC_FALLBACK_FAVICON)
    favicon_html = ""
    loaded = True

    try:
        site = Site.find_for_request(request) if request is not None else None
        if site is not None and site.site_name:
            site_name = site.site_name

        favicon = DaisyUIFavicon.for_request(request) if request is not None else None
        if favicon is not None and favicon.image_id:
            icon_128 = favicon.rendition_url("128x128") or icon_128

        favicon_html = render_to_string(
            "wagtail_daisIE/tags/favicon.html",
            {
                "favicon": favicon,
                "manifest_url": _favicon_url("manifest"),
                "browser_config_url": _favicon_url("browser_config"),
            },
        )
    except Exception:  # database/template boundary; the page must still render
        loaded = False
        logger.warning("Could not load site favicon chrome", exc_info=True)

    payload = {
        "favicon_html": favicon_html,
        "spinner_favicon_url": icon_128,
        "site_name": site_name,
    }
    if loaded:
        _cache_set(key, payload)
    return payload


__all__ = [
    "SPINNER_FALLBACK_BACKGROUND_COLOR",
    "alternate_theme_name",
    "bust_chrome_cache",
    "default_theme_name",
    "favicon_payload",
    "spinner_background_color",
    "theme_index",
    "theme_payload",
]
