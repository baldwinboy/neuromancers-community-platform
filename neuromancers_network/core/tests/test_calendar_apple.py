"""Apple/public calendar link validation and ICS parsing."""

from __future__ import annotations

from datetime import UTC
from datetime import datetime
from datetime import timedelta
from http import HTTPStatus
from unittest.mock import patch

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from neuromancers_network.core.calendar_sync.http import normalize_public_url
from neuromancers_network.core.calendar_sync.http import validate_public_host
from neuromancers_network.core.calendar_sync.providers.apple import parse_busy_blocks
from neuromancers_network.core.calendar_sync.providers.base import CalendarLinkError
from neuromancers_network.core.models import CalendarConnection
from neuromancers_network.core.models import IntegrationSettings
from neuromancers_network.core.tests.calendar_factories import make_connection
from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

PUBLIC_ADDRESS = (2, 1, 6, "", ("93.184.216.34", 443))
ICS = b"""BEGIN:VCALENDAR\r
VERSION:2.0\r
PRODID:-//test//EN\r
BEGIN:VEVENT\r
UID:one@example.test\r
DTSTAMP:20260101T000000Z\r
DTSTART;TZID=Europe/London:20260105T100000\r
DTEND;TZID=Europe/London:20260105T110000\r
RRULE:FREQ=WEEKLY;COUNT=3\r
EXDATE;TZID=Europe/London:20260112T100000\r
SUMMARY:Busy\r
END:VEVENT\r
BEGIN:VEVENT\r
UID:all-day@example.test\r
DTSTAMP:20260101T000000Z\r
DTSTART;VALUE=DATE:20260106\r
DTEND;VALUE=DATE:20260107\r
SUMMARY:All day\r
END:VEVENT\r
END:VCALENDAR\r
"""


def _window():
    start = datetime(2026, 1, 1, tzinfo=UTC)
    end = datetime(2026, 2, 1, tzinfo=UTC)
    return start, end


def _connect_ics() -> bytes:
    """A valid event inside the current sync window."""
    start = timezone.now() + timedelta(days=1)
    end = start + timedelta(hours=1)
    return (
        "BEGIN:VCALENDAR\r\n"
        "VERSION:2.0\r\n"
        "PRODID:-//test//EN\r\n"
        "BEGIN:VEVENT\r\n"
        "UID:connect@example.test\r\n"
        f"DTSTART:{start.strftime('%Y%m%dT%H%M%SZ')}\r\n"
        f"DTEND:{end.strftime('%Y%m%dT%H%M%SZ')}\r\n"
        "SUMMARY:Busy\r\n"
        "END:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    ).encode()


class TestPublicUrlValidation:
    def test_webcal_and_webcals_are_normalized(self):
        assert normalize_public_url("webcal://example.test/a.ics").startswith(
            "https://",
        )
        assert normalize_public_url("webcals://example.test/a.ics").startswith(
            "https://",
        )

    @pytest.mark.parametrize(
        "value",
        [
            "http://example.test/a.ics",
            "https://user:pass@example.test/a.ics",
            "https://example.test/a.ics#fragment",
            "https://example.test:8443/a.ics",
        ],
    )
    def test_rejected_urls(self, value):
        with pytest.raises(CalendarLinkError):
            normalize_public_url(value)

    @pytest.mark.parametrize(
        "address",
        [
            (2, 1, 6, "", ("127.0.0.1", 443)),
            (2, 1, 6, "", ("10.0.0.1", 443)),
            (2, 1, 6, "", ("169.254.169.254", 443)),
            (2, 1, 6, "", ("224.0.0.1", 443)),
        ],
    )
    def test_private_and_special_addresses_rejected(self, address):
        with (
            patch(
                "neuromancers_network.core.calendar_sync.http.socket.getaddrinfo",
                return_value=[address],
            ),
            pytest.raises(CalendarLinkError),
        ):
            validate_public_host("example.test")

    def test_public_address_accepted(self):
        with patch(
            "neuromancers_network.core.calendar_sync.http.socket.getaddrinfo",
            return_value=[PUBLIC_ADDRESS],
        ):
            validate_public_host("example.test")


class TestAppleParsing:
    def test_rrule_and_exdate_and_all_day(self):
        start, end = _window()

        blocks = parse_busy_blocks(
            ICS,
            user_timezone="Europe/London",
            window_start=start,
            window_end=end,
        )

        assert any(b.start == datetime(2026, 1, 5, 10, tzinfo=UTC) for b in blocks)
        assert not any(b.start == datetime(2026, 1, 12, 10, tzinfo=UTC) for b in blocks)
        assert any(b.is_all_day for b in blocks)

    def test_cancelled_and_transparent_skipped(self):
        body = b"""BEGIN:VCALENDAR\r
VERSION:2.0\r
BEGIN:VEVENT\r
UID:cancelled@example.test\r
DTSTART:20260105T100000Z\r
DTEND:20260105T110000Z\r
STATUS:CANCELLED\r
END:VEVENT\r
BEGIN:VEVENT\r
UID:transparent@example.test\r
DTSTART:20260105T100000Z\r
DTEND:20260105T110000Z\r
TRANSP:TRANSPARENT\r
END:VEVENT\r
END:VCALENDAR\r
"""
        start, end = _window()

        blocks = parse_busy_blocks(
            body,
            user_timezone="UTC",
            window_start=start,
            window_end=end,
        )

        assert blocks == []


class TestAppleConnect:
    def test_connect_stores_masked_url(self):
        settings_obj = IntegrationSettings.load()
        settings_obj.calendar_sync_enabled = True
        settings_obj.save()
        user = UserFactory()
        client = Client()
        client.force_login(user)

        with (
            patch(
                "neuromancers_network.core.calendar_sync.http.validate_public_host",
            ),
            patch(
                "neuromancers_network.core.calendar_sync.services.validate_public_host",
            ),
            patch(
                "neuromancers_network.core.calendar_sync.providers.apple.fetch_calendar_bytes",
                return_value=_connect_ics(),
            ),
        ):
            response = client.post(
                reverse("calendar_connect_apple"),
                {"public_feed_url": "webcal://example.test/calendar.ics"},
            )

        assert response.status_code == HTTPStatus.FOUND
        connection = CalendarConnection.objects.get(user=user, provider="apple")
        assert connection.status == "active"
        assert connection.masked_public_url == "https://example.test/…"
        assert connection.busy_blocks.exists()

    def test_invalid_replacement_keeps_active_link(self):
        settings_obj = IntegrationSettings.load()
        settings_obj.calendar_sync_enabled = True
        settings_obj.save()
        user = UserFactory()
        connection = make_connection(
            user,
            provider="apple",
            status="active",
            public_feed_url="https://example.test/old.ics",
        )
        client = Client()
        client.force_login(user)

        with (
            patch(
                "neuromancers_network.core.calendar_sync.http.fetch_calendar_bytes",
                side_effect=CalendarLinkError("bad link"),
            ),
            patch(
                "neuromancers_network.core.calendar_sync.providers.apple.fetch_calendar_bytes",
                side_effect=CalendarLinkError("bad link"),
            ),
            patch(
                "neuromancers_network.core.calendar_sync.http.validate_public_host",
            ),
            patch(
                "neuromancers_network.core.calendar_sync.services.validate_public_host",
            ),
        ):
            client.post(
                reverse("calendar_connect_apple"),
                {"public_feed_url": "https://example.test/new.ics"},
            )

        connection.refresh_from_db()
        assert connection.status == "active"
        assert connection.public_feed_url == "https://example.test/old.ics"

    def test_disconnect_deletes_link(self):
        user = UserFactory()
        connection = make_connection(
            user,
            provider="apple",
            public_feed_url="https://example.test/old.ics",
        )
        client = Client()
        client.force_login(user)

        response = client.post(reverse("calendar_disconnect", args=["apple"]))

        assert response.status_code == HTTPStatus.FOUND
        assert not CalendarConnection.objects.filter(pk=connection.pk).exists()
