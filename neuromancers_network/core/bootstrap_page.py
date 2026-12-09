"""Render and read the self-contained bootstrap snapshot.

The gate imports this module on every request, so it must not import DaisIE or
the JIT adapter at module scope. The renderer imports ``css_jit`` lazily.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from typing import TYPE_CHECKING

from django.conf import settings
from django.core.files.storage import InvalidStorageError
from django.core.files.storage import storages
from django.template.loader import render_to_string

if TYPE_CHECKING:
    from wagtail.models import Page
    from wagtail.models import Revision

logger = logging.getLogger(__name__)

SNAPSHOT_NAME = "service-status.html"
SNAPSHOT_MAX_BYTES = 2_000_000
SNAPSHOT_CACHE_SECONDS = 30.0
CSS_MARKER = "<!--BOOTSTRAP_CSS-->"

#: Only these blocks survive into the frozen snapshot. Everything else (feeds,
#: calendars, actions, reusable content, images, embeds, cards and inputs) is
#: dropped silently. The editor is deliberately unrestricted.
SNAPSHOT_SAFE_BLOCK_TYPES = frozenset(
    {"header", "text", "rich_text", "list", "link_list", "divider"},
)

SYSTEM_FONT_CSS = """
:root, [data-theme] {
  --font-body: ui-sans-serif, system-ui, sans-serif;
  --font-heading: ui-sans-serif, system-ui, sans-serif;
  --font-subheading: ui-sans-serif, system-ui, sans-serif;
  --font-code: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  --default-font-family: ui-sans-serif, system-ui, sans-serif;
  --default-mono-font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}
"""

_FORBIDDEN_HTML_TOKENS = (
    "<link",
    "<script",
    "<form",
    "<input",
    "<button",
    "<select",
    "<textarea",
    "<img",
    "<iframe",
    "<video",
    "<audio",
    "<object",
    "<embed",
    "<canvas",
    "src=",
    "srcset=",
    "poster=",
    "/static/",
    "go:6060",
    "http://",
    "https://",
    "@import",
    "javascript:",
)

_URL_PATTERN = re.compile(
    r"url\(\s*(['\"]?)(.*?)\1\s*\)",
    re.IGNORECASE | re.DOTALL,
)

_SNAPSHOT_CACHE: dict[str, tuple[float, bytes | None]] = {}
_SNAPSHOT_CACHE_LOCK = threading.Lock()
_SNAPSHOT_CACHE_KEY = "snapshot"


class SnapshotValidationError(ValueError):
    """Raised when a candidate bootstrap snapshot is unsafe or malformed."""


def _monotonic() -> float:
    return time.monotonic()


def _max_bytes() -> int:
    return int(
        getattr(settings, "BOOTSTRAP_SNAPSHOT_MAX_BYTES", SNAPSHOT_MAX_BYTES),
    )


def reset_snapshot_cache() -> None:
    """Drop the in-process snapshot cache (used by tests)."""
    with _SNAPSHOT_CACHE_LOCK:
        _SNAPSHOT_CACHE.clear()


def validate_snapshot(html: str) -> str:
    """Return ``html`` unchanged, or raise if it is not a safe snapshot."""
    if not html.startswith(("<!DOCTYPE html", "<html")):
        message = "snapshot must start with <!DOCTYPE html or <html"
        raise SnapshotValidationError(message)

    if len(html.encode("utf-8")) > _max_bytes():
        message = "snapshot exceeds the configured size limit"
        raise SnapshotValidationError(message)

    lowered = html.lower()
    for token in _FORBIDDEN_HTML_TOKENS:
        if token in lowered:
            message = f"snapshot contains forbidden token: {token!r}"
            raise SnapshotValidationError(message)

    for match in _URL_PATTERN.finditer(html):
        target = match.group(2).lower()
        if not target.startswith(("data:", "#")):
            message = "snapshot contains an external url()"
            raise SnapshotValidationError(message)

    if html.count("<style") != 1 or html.count("</style>") != 1:
        message = "snapshot must contain exactly one <style> element"
        raise SnapshotValidationError(message)

    return html


def snapshot_blocks(page: Page) -> list:
    """Return the page body blocks that are safe for a static snapshot."""
    dropped = {
        block.block_type
        for block in page.body
        if block.block_type not in SNAPSHOT_SAFE_BLOCK_TYPES
    }
    if dropped:
        logger.debug("Dropping non-snapshot blocks: %s", sorted(dropped))
    return [
        block for block in page.body if block.block_type in SNAPSHOT_SAFE_BLOCK_TYPES
    ]


def render_service_status_snapshot(page: Page, revision: Revision | None = None) -> str:
    """Render the published page as a single self-contained HTML document."""
    if revision is not None:
        page = revision.as_object()

    theme = page.get_daisyui_theme()
    html: str = render_to_string(
        "core/service_status_page_frozen.html",
        {
            "page": page,
            "theme": theme,
            "snapshot_blocks": snapshot_blocks(page),
        },
    )

    if html.count(CSS_MARKER) != 1:
        message = "snapshot template must contain exactly one CSS marker"
        raise SnapshotValidationError(message)

    from neuromancers_network.core import css_jit  # noqa: PLC0415

    css = css_jit.compile_css_for_html(
        html,
        theme=theme,
        timeout=settings.TAILWIND_CSS_FREEZE_TIMEOUT,
    )
    css = f"{css}\n\n{SYSTEM_FONT_CSS}"
    html = html.replace(CSS_MARKER, f"<style>{css}</style>")
    return validate_snapshot(html)


def _load_snapshot_bytes() -> bytes | None:
    from botocore.exceptions import BotoCoreError  # noqa: PLC0415
    from botocore.exceptions import ClientError  # noqa: PLC0415

    try:
        storage = storages["bootstrap"]
    except InvalidStorageError:
        logger.exception("Bootstrap storage alias is not configured")
        return None

    try:
        with storage.open(SNAPSHOT_NAME, "rb") as handle:
            data = handle.read(_max_bytes() + 1)
    except FileNotFoundError:
        return None
    except BotoCoreError, ClientError, OSError:
        logger.warning("Could not read bootstrap snapshot", exc_info=True)
        return None

    if not data or len(data) > _max_bytes():
        return None

    try:
        validate_snapshot(data.decode("utf-8"))
    except UnicodeDecodeError, SnapshotValidationError:
        logger.warning("Bootstrap snapshot failed validation", exc_info=True)
        return None

    return data


def read_snapshot() -> bytes | None:
    """Return the cached snapshot bytes, or ``None`` when unavailable/invalid."""
    now = _monotonic()

    with _SNAPSHOT_CACHE_LOCK:
        cached = _SNAPSHOT_CACHE.get(_SNAPSHOT_CACHE_KEY)
        if cached is not None:
            expires_at, data = cached
            if now < expires_at:
                return data

    data = _load_snapshot_bytes()

    with _SNAPSHOT_CACHE_LOCK:
        _SNAPSHOT_CACHE[_SNAPSHOT_CACHE_KEY] = (
            now + SNAPSHOT_CACHE_SECONDS,
            data,
        )

    return data
