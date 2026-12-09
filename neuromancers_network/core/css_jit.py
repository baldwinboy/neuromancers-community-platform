"""Runtime Tailwind CSS compilation with a distributed single-flight lock.

The browser JIT path in ``wagtail-daisIE`` compiles the stylesheet in the
visitor's browser. That works, but it recompiles the same class set for every
visitor and cannot be shared safely between processes.

This adapter keeps the browser contract (the page receives a JIT config and
``tailwind_jit.js`` emits ``daisie:tailwind-ready`` when the stylesheet is
filled) while moving compilation to the server:

* a content-addressed token identifies the exact input stylesheet;
* the Go sidecar compiles over the internal HTTP endpoint;
* the compiled CSS is stored in the project cache with the existing DaisIE
  artifact TTL;
* ``cache.add`` serialises concurrent compiles for the same token.

The middleware only replaces ``wagtail_daisIE.middleware.TailwindCSSMiddleware``
for its response decoding/encoding helpers. The planning logic is intentionally
owned here so the cache and lock behaviour is explicit and testable.
"""

from __future__ import annotations

import hashlib
import logging
import time
from dataclasses import replace
from typing import TYPE_CHECKING

from django.conf import settings
from django.core.cache import cache
from wagtail_daisIE.middleware import TailwindCSSMiddleware
from wagtail_daisIE.tailwindcss import api as daisie_api
from wagtail_daisIE.tailwindcss import artifacts
from wagtail_daisIE.tailwindcss import compiler
from wagtail_daisIE.tailwindcss import executor
from wagtail_daisIE.tailwindcss import placeholder
from wagtail_daisIE.tailwindcss import server as daisie_server
from wagtail_daisIE.tailwindcss.compiler import TailwindCompilationError
from wagtail_daisIE.tailwindcss.validators import CssValidationError
from wagtail_daisIE.tailwindcss.validators import validate_css

if TYPE_CHECKING:
    from django.http import HttpRequest
    from django.http import HttpResponseBase
    from wagtail_daisIE.models import DaisyUITheme


logger = logging.getLogger(__name__)

LOCK_PREFIX = "core.css_jit.lock"
LOCK_TTL = 120
ERROR_MESSAGE = "compilation failed"


def _cache_add(key: str, value: str, timeout: int) -> bool:
    try:
        return cache.add(key, value, timeout)
    except Exception:  # cache backend boundary
        logger.warning("Tailwind lock cache write failed", exc_info=True)
        # Without a shared lock every process would compile the same token.
        # Fail closed for compilation; the browser's poll will time out and
        # reveal the page instead of stampeding the sidecar.
        return False


def _cache_delete(key: str) -> None:
    try:
        cache.delete(key)
    except Exception:  # cache backend boundary
        logger.warning("Tailwind lock cache delete failed", exc_info=True)


def _lock_key(token: str) -> str:
    return f"{LOCK_PREFIX}:{artifacts.CACHE_VERSION}:{token}"


def _int_setting(name: str, default: int) -> int:
    try:
        value = int(getattr(settings, name, default))
    except TypeError, ValueError:
        return default
    return value if value > 0 else default


def _poll_config() -> dict[str, int]:
    return {
        "initial": _int_setting("WAGTAIL_DAISIE_TAILWIND_POLL_INTERVAL", 250),
        "max": _int_setting("WAGTAIL_DAISIE_TAILWIND_POLL_MAX_INTERVAL", 2000),
        "timeout": _int_setting("WAGTAIL_DAISIE_TAILWIND_POLL_TIMEOUT", 60000),
    }


def _artifact_config(mode: str, token: str, poll: dict[str, int]) -> dict:
    url = artifacts.output_url(token)
    if not url:
        return {"mode": "error", "poll": poll}
    return {"mode": mode, "poll": poll, "cssUrl": url}


def prepare_html(request: HttpRequest, html_text: str, *, fragment: bool):
    """Return ``html_text`` with a JIT config, or ``None`` when nothing to do."""
    classnames = compiler.extract_class_names(html_text, fragment=fragment)
    if not classnames:
        return None

    input_stylesheet = compiler.build_input_stylesheet(
        classnames,
        fragment=fragment,
    )
    if not input_stylesheet:
        return None

    token = artifacts.store_input(input_stylesheet)
    poll = _poll_config()

    if artifacts.get_output(token) is not None:
        config = _artifact_config("fetch", token, poll)
    elif artifacts.get_error(token) is not None:
        # A recent failure should not cause a compile stampede against the
        # sidecar. The error entry expires on the DaisIE error TTL.
        config = {"mode": "error", "poll": poll}
    else:
        lock_key = _lock_key(token)
        if _cache_add(lock_key, "1", LOCK_TTL):
            queued = executor.submit_background(
                _compile_and_store,
                token,
                lock_key,
            )
            if not queued:
                logger.warning(
                    "Tailwind executor unavailable; compiling %s synchronously",
                    token[:12],
                )
                _compile_and_store(token, lock_key)
        config = _artifact_config("poll", token, poll)

    return placeholder.inject_config(
        html_text,
        config,
        fragment=fragment,
        key=token,
    )


def _compile_and_store(token: str, lock_key: str) -> None:
    """Compile one cached input and store the result; always release the lock."""
    started = time.monotonic()
    try:
        input_stylesheet = artifacts.get_input(token)
        if input_stylesheet is None:
            logger.warning("Tailwind input artifact %s is missing", token[:12])
            artifacts.store_error(token, "input missing")
            return
        output = compiler.compile_input_stylesheet(input_stylesheet)
        artifacts.store_output(token, output)
    except TailwindCompilationError:
        logger.warning(
            "Tailwind compilation failed for %s",
            token[:12],
            exc_info=True,
        )
        artifacts.store_error(token, ERROR_MESSAGE)
    except Exception:  # worker boundary: never fail the page or thread
        logger.exception(
            "Unexpected Tailwind compilation failure for %s",
            token[:12],
        )
        artifacts.store_error(token, ERROR_MESSAGE)
    finally:
        _cache_delete(lock_key)
        logger.info(
            "Tailwind artifact %s compile finished in %.2fs",
            token[:12],
            time.monotonic() - started,
        )


def _input_token(html: str, *, fragment: bool) -> str:
    classnames = compiler.extract_class_names(html, fragment=fragment)
    if not classnames:
        return ""
    input_stylesheet = compiler.build_input_stylesheet(
        classnames,
        fragment=fragment,
    )
    if not input_stylesheet:
        return ""
    return artifacts.token_for(input_stylesheet)


def _server_lock_key(token: str, theme: DaisyUITheme | None) -> str:
    from wagtail_daisIE.theme_css import all_themes_css  # noqa: PLC0415

    theme_css = all_themes_css(theme)
    theme_name = getattr(theme, "name", "") if theme is not None else ""
    theme_hash = hashlib.sha256(theme_css.encode("utf-8")).hexdigest()[:16]
    return (
        f"{LOCK_PREFIX}:server:{daisie_server.SERVER_CACHE_VERSION}:"
        f"{theme_name}:{theme_hash}:{token or 'theme'}"
    )


def _compile_with_timeout(
    html: str,
    *,
    theme: DaisyUITheme | None,
    fragment: bool,
    timeout: float,
) -> str:
    """Compile with an explicit HTTP timeout instead of the shared setting."""
    api = daisie_api.get_tailwind_api()
    if api is None:
        # Local/unsafe compilation uses django-tailwind-cli and its own timeout.
        return daisie_server.compile_css_for_html(
            html,
            theme=theme,
            fragment=fragment,
        )

    from wagtail_daisIE.theme_css import all_themes_css  # noqa: PLC0415

    classnames = compiler.extract_class_names(html, fragment=fragment)
    theme_css = all_themes_css(theme)
    if not classnames:
        return theme_css

    input_stylesheet = compiler.build_input_stylesheet(classnames, fragment=fragment)
    if not input_stylesheet:
        return theme_css

    try:
        utilities = daisie_api.compile_via_http(
            input_stylesheet,
            replace(api, timeout=timeout),
        )
    except daisie_api.TailwindAPIError as exc:
        raise TailwindCompilationError(str(exc)) from exc

    output = f"{theme_css}\n\n{utilities}" if theme_css else utilities
    try:
        validate_css(output)
    except CssValidationError as exc:
        message = "Compiled stylesheet is invalid."
        raise TailwindCompilationError(message) from exc
    return output


def compile_css_for_html(
    html: str,
    *,
    theme: DaisyUITheme | None = None,
    fragment: bool = False,
    timeout: float | None = None,
) -> str:
    """Compile complete CSS for a self-contained page, with a single-flight lock.

    This is the adapter the bootstrap/freeze story uses. It delegates the
    actual compilation and the versioned theme/input cache to DaisIE, and only
    adds the lock DaisIE does not provide. An explicit ``timeout`` is used by
    the freeze path so it can wait longer than a live request.
    """
    token = _input_token(html, fragment=fragment)
    lock_key = _server_lock_key(token, theme) if token else ""
    if lock_key and not _cache_add(lock_key, "1", LOCK_TTL):
        message = "Tailwind compilation already in progress"
        raise TailwindCompilationError(message)
    try:
        if timeout is None:
            return daisie_server.compile_css_for_html(
                html,
                theme=theme,
                fragment=fragment,
            )
        return _compile_with_timeout(
            html,
            theme=theme,
            fragment=fragment,
            timeout=timeout,
        )
    finally:
        if lock_key:
            _cache_delete(lock_key)


class JITCSSMiddleware(TailwindCSSMiddleware):
    """Compile Tailwind on the server and let the browser fetch the artifact."""

    def __call__(self, request: HttpRequest) -> HttpResponseBase:
        response = self.get_response(request)
        if not getattr(settings, "CSS_JIT_ENABLED", True):
            return response
        if not self._should_process(response):
            return response

        html_text = self._decode(response)
        if html_text is None:
            return response

        try:
            updated = prepare_html(
                request,
                html_text,
                fragment=bool(getattr(request, "htmx", False)),
            )
        except TailwindCompilationError:
            logger.warning("JIT CSS configuration failed", exc_info=True)
            return response

        if updated is None:
            return response

        self._encode(response, updated)
        return response


__all__ = [
    "JITCSSMiddleware",
    "compile_css_for_html",
    "prepare_html",
]
