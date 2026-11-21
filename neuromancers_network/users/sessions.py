"""Active-session helpers for the DB-backed session store.

This module provides the true session-revocation service used by the account
lifecycle and (via SESS-4) the session endpoints. ``UserSession`` is the primary,
indexed source; the ``django_session`` scan is a fallback for sessions created
before ``allauth.usersessions`` was installed or through login paths that bypass
allauth.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from allauth.account.internal.flows.logout import logout as allauth_logout
from allauth.usersessions.adapter import get_adapter as get_usersessions_adapter
from allauth.usersessions.models import UserSession
from django.conf import settings
from django.contrib.auth import SESSION_KEY
from django.contrib.sessions.models import Session
from django.utils import timezone

if TYPE_CHECKING:
    from collections.abc import Iterator

    from django.contrib.auth.base_user import AbstractBaseUser
    from django.http import HttpRequest

logger = logging.getLogger(__name__)

# Engines whose state lives in the ``django_session`` table. ``cached_db`` is
# included because it still stores and deletes DB rows (and clears the cache).
_DB_SESSION_ENGINES = frozenset(
    {
        "django.contrib.sessions.backends.db",
        "django.contrib.sessions.backends.cached_db",
    },
)

# Keep each scan bounded so a single revocation never loads the whole table.
_SESSION_SCAN_BATCH_SIZE = 500


def _is_db_backed_engine() -> bool:
    return settings.SESSION_ENGINE in _DB_SESSION_ENGINES


def _session_store(session_key: str | None = None):
    """Return a store instance for the *configured* (possibly cached) engine."""
    from importlib import import_module  # noqa: PLC0415

    engine = import_module(settings.SESSION_ENGINE)
    return engine.SessionStore(session_key)


def _decode_owned_session(
    store,
    raw_data: str,
    session_key: str,
    user: AbstractBaseUser,
) -> bool:
    """Return whether *session_key*'s decoded payload belongs to *user*."""
    try:
        decoded = store.decode(raw_data)
    except Exception:
        logger.exception(
            "Skipping undecodable session %s for user %s",
            session_key,
            user.pk,
        )
        return False
    if not isinstance(decoded, dict):
        logger.warning(
            "Skipping session %s with non-dict payload for user %s",
            session_key,
            user.pk,
        )
        return False
    return str(decoded.get(SESSION_KEY)) == str(user.pk)


def _iter_owned_session_keys(
    user: AbstractBaseUser,
    *,
    skip_keys: frozenset[str] = frozenset(),
) -> Iterator[str]:
    """Yield DB-backed session keys owned by *user*, in bounded batches.

    Expired rows are never considered. Corrupt/undecodable rows are logged and
    skipped. Returns nothing when the configured engine is not DB-backed.
    """
    if user is None or not getattr(user, "is_authenticated", False):
        return
    if getattr(user, "pk", None) is None:
        return

    if not _is_db_backed_engine():
        logger.warning(
            "Skipping untracked session scan for user %s: "
            "SESSION_ENGINE %r is not DB-backed",
            user.pk,
            settings.SESSION_ENGINE,
        )
        return

    store = _session_store()
    cutoff = timezone.now()
    last_key: str | None = None
    while True:
        query = Session.objects.filter(expire_date__gt=cutoff).order_by(
            "session_key",
        )
        if last_key is not None:
            query = query.filter(session_key__gt=last_key)
        rows = list(
            query.values_list("session_key", "session_data")[:_SESSION_SCAN_BATCH_SIZE],
        )
        if not rows:
            break
        last_key = rows[-1][0]
        for session_key, raw_data in rows:
            if session_key in skip_keys:
                continue
            if _decode_owned_session(store, raw_data, session_key, user):
                yield session_key


def active_session_keys(user: AbstractBaseUser) -> list[str]:
    """Session keys owned by *user*.

    The DB session store has no user index, so keys are found by decoding
    non-expired rows. Results are streamed in batches; there is no cap.
    """
    return list(_iter_owned_session_keys(user))


def _end_sessions(
    user: AbstractBaseUser,
    *,
    exclude_keys: set[str] | None = None,
) -> int:
    """End all of *user*'s sessions, optionally sparing the supplied keys.

    Tracked ``UserSession`` rows are ended first (via the usersessions
    adapter), which also deletes their underlying session-store rows. The
    remaining DB-backed (untracked) rows are then scanned and deleted through
    ``SessionStore(key).delete()``. Returns the number of sessions ended.
    """
    if user is None or not getattr(user, "is_authenticated", False):
        return 0
    if getattr(user, "pk", None) is None:
        return 0

    excluded: set[str] = set(exclude_keys or ())
    ended = 0

    tracked = list(
        UserSession.objects.filter(user=user).exclude(
            session_key__in=excluded,
        ),
    )
    if tracked:
        get_usersessions_adapter().end_sessions(tracked)
        ended += len(tracked)
        for session in tracked:
            excluded.add(session.session_key)

    for key in _iter_owned_session_keys(user, skip_keys=frozenset(excluded)):
        _session_store(key).delete()
        ended += 1

    return ended


def end_sessions_for_user(
    user: AbstractBaseUser,
    *,
    request: HttpRequest | None = None,
) -> int:
    """End every session owned by *user*.

    Tracked and untracked DB-backed sessions are both removed. When *request*
    belongs to the target user, the current request is logged out through the
    allauth logout flow. When *request* belongs to another user, only the
    target's sessions are ended. Returns the number of sessions ended.
    """
    ended = _end_sessions(user)

    if request is not None:
        request_user = getattr(request, "user", None)
        if (
            request_user is not None
            and getattr(request_user, "is_authenticated", False)
            and getattr(request_user, "pk", None) is not None
            and request_user.pk == user.pk
        ):
            allauth_logout(request, show_message=False)

    return ended


def end_other_sessions(request: HttpRequest, user: AbstractBaseUser) -> int:
    """End all of *user*'s sessions except the one backing *request*.

    The current session key is excluded from both tracked and untracked
    deletion. The request itself is never logged out.
    """
    current_key = None
    session = getattr(request, "session", None)
    if session is not None:
        current_key = getattr(session, "session_key", None)

    excluded = {current_key} if current_key else set()
    return _end_sessions(user, exclude_keys=excluded)


def revoke_sessions(
    user: AbstractBaseUser,
    *,
    keep_current: str | None = None,
) -> int:
    """Deprecated shim retained for the pre-SESS-4 action handlers.

    Prefer ``end_sessions_for_user`` / ``end_other_sessions``.
    """
    excluded = {keep_current} if keep_current else set()
    return _end_sessions(user, exclude_keys=excluded)
