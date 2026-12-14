"""IP-ban enforcement middleware.

Enforcement is off by default (``BanSettings.ip_enforcement_enabled``) so the
app only records bans until trusted proxies (``RATELIMIT_TRUSTED_PROXIES``) are
configured — forwarded headers are otherwise spoofable.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from django.http import HttpRequest

from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.db import DatabaseError

logger = logging.getLogger(__name__)

BAN_ENFORCEMENT_CACHE_KEY = "moderation.ban_settings.ip_enforcement_enabled"
BAN_ENFORCEMENT_CACHE_TTL = 60
_MISSING = object()


class _EnforcementState:
    """Last successfully read IP-enforcement flag, shared across requests."""

    value: bool | None = None


_enforcement_state = _EnforcementState()


def _load_ip_enforcement_flag(request: HttpRequest | None) -> bool | None:
    """Read the flag from the database, or return ``None`` on failure."""
    from .models import BanSettings  # noqa: PLC0415

    try:
        settings_obj = (
            BanSettings.load(request) if request is not None else BanSettings.load()
        )
    except DatabaseError:
        logger.warning("Could not load BanSettings", exc_info=True)
        return None
    value = bool(getattr(settings_obj, "ip_enforcement_enabled", False))
    _enforcement_state.value = value
    return value


def ip_enforcement_enabled(request: HttpRequest | None = None) -> bool:
    """Return the cached enforcement flag, falling back to the database.

    A settings read failure never disables enforcement: the last value read is
    reused, and with no known value the middleware fails closed.
    """
    redis_errors: tuple[type[BaseException], ...] = (OSError,)
    try:
        import redis.exceptions  # noqa: PLC0415
    except ImportError:  # pragma: no cover
        pass
    else:
        redis_errors = (redis.exceptions.RedisError, OSError)

    try:
        cached = cache.get(BAN_ENFORCEMENT_CACHE_KEY, _MISSING)
    except redis_errors:
        logger.warning("Ban enforcement cache read failed", exc_info=True)
        cached = _MISSING
    if cached is not _MISSING:
        cached_value = bool(cached)
        _enforcement_state.value = cached_value
        return cached_value

    value = _load_ip_enforcement_flag(request)
    if value is None:
        last_known = _enforcement_state.value
        if last_known is not None:
            logger.warning(
                "BanSettings unavailable; using last known enforcement=%s",
                last_known,
            )
            return last_known
        logger.warning("BanSettings unavailable; failing closed")
        return True

    try:
        cache.set(BAN_ENFORCEMENT_CACHE_KEY, value, BAN_ENFORCEMENT_CACHE_TTL)
    except redis_errors:
        logger.warning("Ban enforcement cache write failed", exc_info=True)
    return value


def bust_ban_enforcement_cache(sender=None, instance=None, **kwargs) -> None:
    """Drop the cached enforcement flag (called on settings save/delete)."""
    cache.delete(BAN_ENFORCEMENT_CACHE_KEY)


class BanMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if self._should_block(request):
            message = "Access from this address is blocked"
            raise PermissionDenied(message)
        return self.get_response(request)

    @staticmethod
    def _should_block(request) -> bool:
        from neuromancers_network.core.audit import client_ip  # noqa: PLC0415
        from neuromancers_network.moderation.banning import ip_is_banned  # noqa: PLC0415

        if not ip_enforcement_enabled(request):
            return False
        return ip_is_banned(client_ip(request))
