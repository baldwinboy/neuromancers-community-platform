"""Safe HTTP helpers for calendar providers and public ICS links."""

from __future__ import annotations

import ipaddress
import json
import logging
import socket
import ssl
import urllib.error
import urllib.parse
import urllib.request
from typing import Any
from typing import NoReturn

from neuromancers_network.core.calendar_sync.constants import (
    CALENDAR_FETCH_TIMEOUT_SECONDS,
)
from neuromancers_network.core.calendar_sync.constants import CALENDAR_MAX_BYTES
from neuromancers_network.core.calendar_sync.constants import CALENDAR_MAX_REDIRECTS
from neuromancers_network.core.calendar_sync.constants import MAX_PROVIDER_JSON_BYTES
from neuromancers_network.core.calendar_sync.providers.base import CalendarLinkError
from neuromancers_network.core.calendar_sync.providers.base import ProviderAuthError
from neuromancers_network.core.calendar_sync.providers.base import ProviderError
from neuromancers_network.core.calendar_sync.providers.base import (
    ProviderRateLimitError,
)
from neuromancers_network.core.calendar_sync.providers.base import (
    ProviderTransientError,
)

logger = logging.getLogger(__name__)

_USER_AGENT = "NEUROMANCERS-Calendar/1.0"
_FORM_CONTENT_TYPE = "application/x-www-form-urlencoded"
_HTTP_TOO_MANY_REQUESTS = 429
_HTTP_SERVER_ERROR_MIN = 500
_HTTP_SERVER_ERROR_MAX = 599


def _read_limited(response: Any, limit: int) -> bytes:
    body = response.read(limit + 1)
    if len(body) > limit:
        message = "Provider response was too large"
        raise ProviderError(message)
    return body


def _raise_for_status(status: int) -> NoReturn:
    if status in {400, 401, 403}:
        message = "The provider rejected the calendar credentials"
        raise ProviderAuthError(message)
    if status == _HTTP_TOO_MANY_REQUESTS:
        message = "The provider rate limited the calendar request"
        raise ProviderRateLimitError(message)
    if _HTTP_SERVER_ERROR_MIN <= status <= _HTTP_SERVER_ERROR_MAX:
        message = "The provider is temporarily unavailable"
        raise ProviderTransientError(message)
    message = "The provider returned an error"
    raise ProviderError(message)


def _request_json(
    request: urllib.request.Request,
    *,
    timeout: int,
) -> dict:
    try:
        # The URL is a fixed provider endpoint or a validated public URL.
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            body = _read_limited(response, MAX_PROVIDER_JSON_BYTES)
    except urllib.error.HTTPError as exc:
        _raise_for_status(exc.code)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        logger.warning("Calendar provider request failed: %s", type(exc).__name__)
        message = "The calendar provider could not be reached"
        raise ProviderTransientError(message) from exc
    try:
        payload = json.loads(body)
    except (TypeError, ValueError) as exc:
        message = "The calendar provider returned invalid JSON"
        raise ProviderError(message) from exc
    if not isinstance(payload, dict):
        message = "The calendar provider returned an unexpected response"
        raise ProviderError(message)
    return payload


def post_form_json(
    url: str,
    data: dict,
    *,
    timeout: int = CALENDAR_FETCH_TIMEOUT_SECONDS,
) -> dict:
    """POST form data and decode a JSON object response.

    Payloads contain OAuth codes, client secrets or tokens. Never log them.
    """
    encoded = urllib.parse.urlencode(data).encode("utf-8")
    request = urllib.request.Request(  # noqa: S310
        url,
        data=encoded,
        headers={
            "Accept": "application/json",
            "Content-Type": _FORM_CONTENT_TYPE,
            "User-Agent": _USER_AGENT,
        },
        method="POST",
    )
    return _request_json(request, timeout=timeout)


def get_json(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: int = CALENDAR_FETCH_TIMEOUT_SECONDS,
) -> dict:
    """GET a JSON object response from a fixed provider endpoint."""
    request_headers = {
        "Accept": "application/json",
        "User-Agent": _USER_AGENT,
        **(headers or {}),
    }
    request = urllib.request.Request(url, headers=request_headers)  # noqa: S310
    return _request_json(request, timeout=timeout)


def normalize_public_url(raw: str) -> str:
    """Validate and normalise a public calendar URL.

    ``webcal://`` and ``webcals://`` are normalised to ``https://``. Only the
    standard HTTPS port is allowed; credentials and fragments are rejected.
    """
    candidate = (raw or "").strip()
    if candidate.startswith("webcal://"):
        candidate = "https://" + candidate[len("webcal://") :]
    elif candidate.startswith("webcals://"):
        candidate = "https://" + candidate[len("webcals://") :]
    if not candidate:
        message = "Enter a calendar link."
        raise CalendarLinkError(message)
    parts = urllib.parse.urlsplit(candidate)
    if parts.scheme != "https":
        message = "Use an https or webcal calendar link."
        raise CalendarLinkError(message)
    if parts.username or parts.password:
        message = "Calendar links cannot include credentials."
        raise CalendarLinkError(message)
    if parts.fragment:
        message = "Calendar links cannot include fragments."
        raise CalendarLinkError(message)
    try:
        port = parts.port
    except ValueError as exc:
        message = "That calendar link has an invalid port."
        raise CalendarLinkError(message) from exc
    if port not in (None, 443):
        message = "Calendar links must use the standard port."
        raise CalendarLinkError(message)
    if not parts.hostname:
        message = "That calendar link has no host."
        raise CalendarLinkError(message)
    return urllib.parse.urlunsplit(
        ("https", parts.netloc, parts.path or "/", parts.query, ""),
    )


def validate_public_host(host: str) -> None:
    """Reject hosts that resolve to anything other than public addresses."""
    try:
        addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        message = "That calendar link could not be resolved."
        raise CalendarLinkError(message) from exc
    if not addresses:
        message = "That calendar link could not be resolved."
        raise CalendarLinkError(message)
    for info in addresses:
        ip = ipaddress.ip_address(info[4][0])
        if (
            not ip.is_global
            or ip.is_loopback
            or ip.is_private
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        ):
            message = "That link must point at a public calendar."
            raise CalendarLinkError(message)


class _PublicRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Cap redirects and re-validate every hop against the same SSRF rules."""

    max_redirections = CALENDAR_MAX_REDIRECTS

    def redirect_request(  # noqa: PLR0913, PLR0917
        self,
        req,
        fp,
        code,
        msg,
        headers,
        newurl,
    ):
        absolute = urllib.parse.urljoin(req.full_url, newurl)
        normalized = normalize_public_url(absolute)
        host = urllib.parse.urlsplit(normalized).hostname
        if not host:
            message = "That calendar link has no host."
            raise CalendarLinkError(message)
        validate_public_host(host)
        return super().redirect_request(req, fp, code, msg, headers, normalized)


def fetch_calendar_bytes(url: str) -> bytes:
    """Fetch a public ICS feed with SSRF, redirect, timeout and size limits."""
    normalized = normalize_public_url(url)
    host = urllib.parse.urlsplit(normalized).hostname
    if not host:
        message = "That calendar link has no host."
        raise CalendarLinkError(message)
    validate_public_host(host)

    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        _PublicRedirectHandler(),
    )
    request = urllib.request.Request(  # noqa: S310
        normalized,
        headers={
            "Accept": "text/calendar,text/plain;q=0.9,*/*;q=0.5",
            "User-Agent": _USER_AGENT,
        },
    )
    try:
        # The URL has been validated as public HTTPS above and on every redirect.
        with opener.open(
            request,
            timeout=CALENDAR_FETCH_TIMEOUT_SECONDS,
        ) as response:
            content_type = response.headers.get_content_type()
            body = response.read(CALENDAR_MAX_BYTES + 1)
    except urllib.error.HTTPError as exc:
        message = "That calendar link is not reachable."
        raise CalendarLinkError(message) from exc
    except (urllib.error.URLError, TimeoutError, ssl.SSLError, OSError) as exc:
        message = "That calendar link could not be read."
        raise CalendarLinkError(message) from exc

    if len(body) > CALENDAR_MAX_BYTES:
        message = "That calendar is too large to import."
        raise CalendarLinkError(message)
    if content_type not in {"text/calendar", "application/calendar"} and not (
        body.lstrip().startswith(b"BEGIN:VCALENDAR")
    ):
        message = "This does not look like a calendar link."
        raise CalendarLinkError(message)
    return body
