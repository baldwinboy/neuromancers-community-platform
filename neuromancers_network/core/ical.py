"""iCalendar generation and add-to-calendar links."""

from __future__ import annotations

from datetime import UTC
from datetime import datetime
from datetime import timedelta
from urllib.parse import urlsplit

from django.conf import settings
from django.utils import timezone
from icalendar import Calendar
from icalendar import Event

DEFAULT_DURATION_MINUTES = 60


def calendar_uid_domain() -> str:
    """Return a stable domain for calendar event UIDs."""
    canonical = getattr(settings, "CANONICAL_DOMAIN", None)
    if canonical:
        return canonical
    host = urlsplit(getattr(settings, "WAGTAILADMIN_BASE_URL", "")).hostname
    return host or "localhost"


def _as_utc(value: datetime) -> datetime:
    if timezone.is_naive(value):
        value = timezone.make_aware(value, timezone.get_default_timezone())
    return value.astimezone(UTC)


def _session_window(booking):
    from neuromancers_network.meetings.models import MeetingRequestStatus  # noqa: PLC0415

    meeting = booking.meeting
    active = {MeetingRequestStatus.APPROVED, MeetingRequestStatus.PAID}
    for session in booking.sessions.all():
        if session.status not in active:
            continue
        start = session.requested_start_time or meeting.scheduled_at
        if start is None:
            continue
        duration = session.requested_duration_minutes
        if duration is None:
            duration = meeting.duration_minutes
        if duration is None:
            duration = DEFAULT_DURATION_MINUTES
        if duration <= 0:
            continue
        end = start + timedelta(minutes=duration)
        if end <= start:
            continue
        yield session, start, end


def build_ics(bookings) -> bytes:
    """Build an ICS calendar for the given bookings (one event per session)."""
    calendar = Calendar()
    calendar.add("prodid", "-//NEUROMANCERS//Calendar//EN")
    calendar.add("version", "2.0")
    calendar.add("calscale", "GREGORIAN")
    calendar.add("x-wr-calname", "NEUROMANCERS")
    stamp = _as_utc(timezone.now())

    for booking in bookings:
        for session, start, end in _session_window(booking):
            event = Event()
            event.add("summary", booking.meeting.title)
            event.add("dtstart", _as_utc(start))
            event.add("dtend", _as_utc(end))
            event.add("dtstamp", stamp)
            event.add(
                "uid",
                (f"booking-{booking.pk}-session-{session.pk}@{calendar_uid_domain()}"),
            )
            event.add("status", "CONFIRMED")
            event.add("transp", "OPAQUE")
            event.add("sequence", 0)
            if booking.meeting.meeting_link:
                event.add("url", booking.meeting.meeting_link)
                event.add("location", booking.meeting.meeting_link)
            calendar.add_component(event)

    return calendar.to_ical()
