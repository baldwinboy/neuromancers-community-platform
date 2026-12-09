"""Read-only ICS calendar feed."""

from __future__ import annotations

from datetime import timedelta
from http import HTTPStatus

import pytest
from django.test import Client
from django.utils import timezone

from neuromancers_network.core.models import CalendarFeedToken
from neuromancers_network.meetings.models import BookingStatus
from neuromancers_network.meetings.models import MeetingStatus
from neuromancers_network.meetings.services import create_booking
from neuromancers_network.meetings.tests.factories import create_meeting
from neuromancers_network.peers.tests.factories import make_peer
from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def make_booking(*, status=BookingStatus.PENDING):
    seeker = UserFactory()
    booking = create_booking(
        meeting=create_meeting(peer=make_peer()),
        seeker=seeker,
        sessions=[
            {
                "requested_start_time": timezone.now() + timedelta(hours=24),
                "requested_duration_minutes": 30,
            },
        ],
    )
    booking.status = status
    booking.save(update_fields=["status"])
    token = CalendarFeedToken.objects.create(user=seeker)
    return booking, token


class TestCalendarFeedView:
    def test_active_booking_is_included(self, client):
        booking, token = make_booking()

        response = client.get(f"/calendar/{token.token}.ics")

        text = response.content.decode()
        assert response.status_code == HTTPStatus.OK
        assert "SUMMARY:Meeting" in text
        assert f"booking-{booking.pk}" in text

    def test_peer_booking_is_included(self, client):
        booking, _token = make_booking()
        peer_token = CalendarFeedToken.objects.create(user=booking.meeting.peer)

        response = client.get(f"/calendar/{peer_token.token}.ics")

        assert response.status_code == HTTPStatus.OK
        assert f"booking-{booking.pk}" in response.content.decode()

    def test_event_metadata_and_headers(self, client):
        booking, token = make_booking()

        response = client.get(f"/calendar/{token.token}.ics")

        text = response.content.decode()
        assert "CALSCALE:GREGORIAN" in text
        assert "X-WR-CALNAME:NEUROMANCERS" in text
        assert "DTSTAMP:" in text
        assert "STATUS:CONFIRMED" in text
        assert "TRANSP:OPAQUE" in text
        assert "SEQUENCE:0" in text
        assert f"UID:booking-{booking.pk}-" in text
        assert response["Content-Disposition"].startswith("inline;")
        assert response["Cache-Control"] == "private, no-store"
        assert response["X-Content-Type-Options"] == "nosniff"

    def test_download_is_attachment(self, client):
        _booking, token = make_booking()

        response = client.get(f"/calendar/{token.token}.ics?download=1")

        assert response["Content-Disposition"].startswith("attachment;")

    def test_cancelled_booking_is_excluded(self, client):
        booking, token = make_booking(status=BookingStatus.CANCELLED)

        response = client.get(f"/calendar/{token.token}.ics")

        text = response.content.decode()
        assert f"booking-{booking.pk}" not in text

    def test_non_published_meeting_is_excluded(self, client):
        booking, token = make_booking()
        booking.meeting.status = MeetingStatus.ARCHIVED
        booking.meeting.save(validate=False)

        response = client.get(f"/calendar/{token.token}.ics")

        text = response.content.decode()
        assert f"booking-{booking.pk}" not in text

    def test_inactive_token_is_404(self, client):
        _booking, token = make_booking()
        token.is_active = False
        token.save(update_fields=["is_active"])

        response = client.get(f"/calendar/{token.token}.ics")

        assert response.status_code == HTTPStatus.NOT_FOUND

    def test_unknown_token_is_404(self, client):
        response = client.get("/calendar/00000000-0000-0000-0000-000000000000.ics")

        assert response.status_code == HTTPStatus.NOT_FOUND


class TestBookingDownload:
    def test_participant_can_download(self):
        booking, _token = make_booking()
        client = Client()
        client.force_login(booking.support_seeker)

        response = client.get(f"/calendar/bookings/{booking.pk}.ics")

        assert response.status_code == HTTPStatus.OK
        assert response["Content-Disposition"].startswith("attachment;")

    def test_peer_can_download(self):
        booking, _token = make_booking()
        client = Client()
        client.force_login(booking.meeting.peer)

        response = client.get(f"/calendar/bookings/{booking.pk}.ics")

        assert response.status_code == HTTPStatus.OK

    def test_non_participant_is_404(self):
        booking, _token = make_booking()
        client = Client()
        client.force_login(UserFactory())

        response = client.get(f"/calendar/bookings/{booking.pk}.ics")

        assert response.status_code == HTTPStatus.NOT_FOUND

    def test_anonymous_redirects(self, client):
        booking, _token = make_booking()

        response = client.get(f"/calendar/bookings/{booking.pk}.ics")

        assert response.status_code == HTTPStatus.FOUND
        assert "login" in response["Location"]
