"""Google Calendar OAuth and busy-window adapter."""

from __future__ import annotations

import datetime as dt
import hashlib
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

AUTHORIZATION_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
CALENDAR_SCOPE = "https://www.googleapis.com/auth/calendar.events.readonly"
SCOPES = f"openid email {CALENDAR_SCOPE}"
_EVENTS_URL = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
_MAX_PAGES = 20


def authorization_url(
    settings_obj: Any,
    *,
    state: str,
    code_challenge: str,
    redirect_uri: str,
) -> str:
    params = {
        "client_id": settings_obj.google_client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": SCOPES,
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    return f"{AUTHORIZATION_URL}?{urllib.parse.urlencode(params)}"


def _token_bundle(payload: dict, *, fallback_refresh: str = "") -> TokenBundle:
    access = str(payload.get("access_token") or "")
    if not access:
        message = "Google did not return an access token"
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
    payload = post_form_json(
        TOKEN_URL,
        {
            "client_id": settings_obj.google_client_id,
            "client_secret": settings_obj.google_client_secret,
            "code": code,
            "code_verifier": code_verifier,
            "grant_type": "authorization_code",
            "redirect_uri": redirect_uri,
        },
    )
    return _token_bundle(payload)


def refresh(settings_obj: Any, *, refresh_token: str) -> TokenBundle:
    payload = post_form_json(
        TOKEN_URL,
        {
            "client_id": settings_obj.google_client_id,
            "client_secret": settings_obj.google_client_secret,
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
    return str(payload.get("email") or "")


def revoke(connection: Any) -> None:
    token = connection.refresh_token or connection.access_token
    if not token:
        return
    post_form_json(REVOKE_URL, {"token": token})


def _parse_event_time(value: dict) -> tuple[dt.datetime, bool]:
    if value.get("date"):
        parsed = dt.date.fromisoformat(str(value["date"]))
        return dt.datetime.combine(parsed, dt.time.min, tzinfo=dt.UTC), True
    raw = str(value.get("dateTime") or "")
    if not raw:
        message = "Google event has no start or end time"
        raise ProviderError(message)
    parsed = date_parser.isoparse(raw)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.UTC)
    return parsed.astimezone(dt.UTC), False


def _opaque_id(value: Any) -> str:
    raw = str(value or "")
    if not raw:
        raw = hashlib.sha256(str(value).encode("utf-8")).hexdigest()
    if len(raw) > PROVIDER_EVENT_ID_MAX_LENGTH:
        raw = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return raw


def fetch_busy_blocks(  # noqa: C901
    connection: Any,
    *,
    window_start: dt.datetime,
    window_end: dt.datetime,
) -> list[BusyWindow]:
    if not connection.access_token:
        message = "Google Calendar is not connected"
        raise ProviderError(message)
    headers = {"Authorization": f"Bearer {connection.access_token}"}
    params = {
        "timeMin": window_start.astimezone(dt.UTC).isoformat().replace("+00:00", "Z"),
        "timeMax": window_end.astimezone(dt.UTC).isoformat().replace("+00:00", "Z"),
        "singleEvents": "true",
        "orderBy": "startTime",
        "maxResults": "2500",
        "showDeleted": "false",
        "fields": "nextPageToken,items(id,status,transparency,start,end)",
    }
    blocks: list[BusyWindow] = []
    page_token = ""
    for _page in range(_MAX_PAGES):
        page_params = dict(params)
        if page_token:
            page_params["pageToken"] = page_token
        payload = get_json(
            f"{_EVENTS_URL}?{urllib.parse.urlencode(page_params)}",
            headers=headers,
        )
        for item in payload.get("items") or []:
            if not isinstance(item, dict):
                continue
            if str(item.get("status") or "").lower() == "cancelled":
                continue
            if str(item.get("transparency") or "").lower() == "transparent":
                continue
            try:
                start, is_all_day = _parse_event_time(item.get("start") or {})
                end, _end_all_day = _parse_event_time(item.get("end") or {})
            except ProviderError, ValueError:
                continue
            if end <= start:
                continue
            blocks.append(
                BusyWindow(
                    provider_event_id=_opaque_id(item.get("id")),
                    start=start,
                    end=end,
                    is_all_day=is_all_day,
                    availability="busy",
                ),
            )
        page_token = str(payload.get("nextPageToken") or "")
        if not page_token:
            break
    return blocks
