"""Microsoft 365 / Outlook OAuth and busy-window adapter."""

from __future__ import annotations

import datetime as dt
import hashlib
import logging
import urllib.parse
from typing import Any

from dateutil import parser as date_parser

from neuromancers_network.core.calendar_sync.constants import (
    PROVIDER_EVENT_ID_MAX_LENGTH,
)
from neuromancers_network.core.calendar_sync.http import get_json
from neuromancers_network.core.calendar_sync.http import post_form_json
from neuromancers_network.core.calendar_sync.providers.base import BusyWindow
from neuromancers_network.core.calendar_sync.providers.base import ProviderError
from neuromancers_network.core.calendar_sync.providers.base import TokenBundle

AUTHORIZATION_URL = "https://login.microsoftonline.com/{tenant}/oauth2/v2.0/authorize"
OAUTH_ENDPOINT = "https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token"
USERINFO_URL = "https://graph.microsoft.com/oidc/userinfo"
CALENDAR_VIEW_URL = "https://graph.microsoft.com/v1.0/me/calendarView"
SCOPES = (
    "openid profile email offline_access https://graph.microsoft.com/Calendars.Read"
)
_MAX_PAGES = 20

logger = logging.getLogger(__name__)


def _tenant(settings_obj: Any) -> str:
    return str(getattr(settings_obj, "microsoft_tenant", "") or "common")


def authorization_url(
    settings_obj: Any,
    *,
    state: str,
    code_challenge: str,
    redirect_uri: str,
) -> str:
    tenant = urllib.parse.quote(_tenant(settings_obj), safe="")
    params = {
        "client_id": settings_obj.microsoft_client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "response_mode": "query",
        "scope": SCOPES,
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    return f"{AUTHORIZATION_URL.format(tenant=tenant)}?{urllib.parse.urlencode(params)}"


def _token_bundle(payload: dict, *, fallback_refresh: str = "") -> TokenBundle:
    access = str(payload.get("access_token") or "")
    if not access:
        message = "Microsoft did not return an access token"
        raise ProviderError(message)
    refresh = str(payload.get("refresh_token") or fallback_refresh or "")
    expires_at = None
    expires_in = payload.get("expires_in")
    if expires_in is not None:
        try:
            expires_at = dt.datetime.now(dt.UTC) + dt.timedelta(
                seconds=int(expires_in),
            )
        except TypeError, ValueError:
            expires_at = None
    return TokenBundle(
        access_token=access,
        refresh_token=refresh,
        expires_at=expires_at,
    )


def exchange_code(
    settings_obj: Any,
    *,
    code: str,
    code_verifier: str,
    redirect_uri: str,
) -> TokenBundle:
    tenant = urllib.parse.quote(_tenant(settings_obj), safe="")
    payload = post_form_json(
        OAUTH_ENDPOINT.format(tenant=tenant),
        {
            "client_id": settings_obj.microsoft_client_id,
            "client_secret": settings_obj.microsoft_client_secret,
            "code": code,
            "code_verifier": code_verifier,
            "grant_type": "authorization_code",
            "redirect_uri": redirect_uri,
        },
    )
    return _token_bundle(payload)


def refresh(settings_obj: Any, *, refresh_token: str) -> TokenBundle:
    tenant = urllib.parse.quote(_tenant(settings_obj), safe="")
    payload = post_form_json(
        OAUTH_ENDPOINT.format(tenant=tenant),
        {
            "client_id": settings_obj.microsoft_client_id,
            "client_secret": settings_obj.microsoft_client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
    )
    return _token_bundle(payload, fallback_refresh=refresh_token)


def fetch_account_email(tokens: TokenBundle) -> str:
    payload = get_json(
        USERINFO_URL,
        headers={"Authorization": f"Bearer {tokens.access_token}"},
    )
    return str(payload.get("email") or payload.get("preferred_username") or "")


def revoke(connection: Any) -> None:
    """Revoke the Microsoft sign-in sessions associated with the connection."""
    import urllib.request  # noqa: PLC0415

    from neuromancers_network.core.models import IntegrationSettings  # noqa: PLC0415

    token = connection.access_token
    if connection.refresh_token:
        # The stored access token is usually expired by the time a member
        # disconnects; exchange the refresh token for a live one. Revocation
        # stays best-effort, so fall back to the stored token on failure.
        try:
            token = refresh(
                IntegrationSettings.load(),
                refresh_token=connection.refresh_token,
            ).access_token
        except Exception:
            logger.warning(
                "Could not refresh the Microsoft token before revoking sessions",
                exc_info=True,
            )
    if not token:
        return
    request = urllib.request.Request(
        "https://graph.microsoft.com/v1.0/me/revokeSignInSessions",
        data=b"",
        method="POST",
        headers={"Authorization": f"Bearer {token}"},
    )
    with urllib.request.urlopen(request, timeout=15) as response:  # noqa: S310
        response.read()


def _parse_graph_time(value: dict) -> dt.datetime:
    raw = str(value.get("dateTime") or "")
    if not raw:
        message = "Microsoft event has no start or end time"
        raise ProviderError(message)
    parsed = date_parser.isoparse(raw)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.UTC)
    return parsed.astimezone(dt.UTC)


def _opaque_id(value: Any) -> str:
    raw = str(value or "")
    if not raw:
        raw = hashlib.sha256(str(value).encode("utf-8")).hexdigest()
    if len(raw) > PROVIDER_EVENT_ID_MAX_LENGTH:
        raw = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return raw


def _availability(show_as: str) -> str | None:
    value = show_as.lower()
    if value == "tentative":
        return "tentative"
    if value in {"busy", "oof", "workingelsewhere"}:
        return "busy"
    return None


def fetch_busy_blocks(
    connection: Any,
    *,
    window_start: dt.datetime,
    window_end: dt.datetime,
) -> list[BusyWindow]:
    if not connection.access_token:
        message = "Microsoft Calendar is not connected"
        raise ProviderError(message)
    headers = {
        "Authorization": f"Bearer {connection.access_token}",
        "Prefer": 'outlook.timezone="UTC"',
    }
    params = {
        "startDateTime": window_start.astimezone(dt.UTC).isoformat(),
        "endDateTime": window_end.astimezone(dt.UTC).isoformat(),
        "$select": "id,start,end,isAllDay,showAs,isCancelled",
        "$top": "100",
    }
    url: str | None = f"{CALENDAR_VIEW_URL}?{urllib.parse.urlencode(params, safe='$')}"
    blocks: list[BusyWindow] = []
    for _page in range(_MAX_PAGES):
        if not url:
            break
        payload = get_json(url, headers=headers)
        for item in payload.get("value") or []:
            if not isinstance(item, dict):
                continue
            if item.get("isCancelled"):
                continue
            availability = _availability(str(item.get("showAs") or ""))
            if availability is None:
                continue
            try:
                start = _parse_graph_time(item.get("start") or {})
                end = _parse_graph_time(item.get("end") or {})
            except ProviderError, ValueError:
                continue
            if end <= start:
                continue
            blocks.append(
                BusyWindow(
                    provider_event_id=_opaque_id(item.get("id")),
                    start=start,
                    end=end,
                    is_all_day=bool(item.get("isAllDay")),
                    availability=availability,
                ),
            )
        next_link = payload.get("@odata.nextLink")
        url = str(next_link) if next_link else None
    return blocks
