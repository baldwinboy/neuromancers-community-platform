from django.core.cache import cache
from django.http import Http404
from django.http import HttpResponse
from django.views import View

from neuromancers_network.core.ical import build_ics
from neuromancers_network.core.models import CalendarFeedToken


class CalendarFeedView(View):
    """Serve a read-only ICS feed for the token owner's bookings."""

    def get(self, request, token):
        feed_token = (
            CalendarFeedToken.objects.filter(token=token, is_active=True)
            .select_related("user")
            .first()
        )
        if feed_token is None:
            raise Http404

        from neuromancers_network.meetings.models import BookingStatus  # noqa: PLC0415
        from neuromancers_network.meetings.models import MeetingStatus  # noqa: PLC0415

        cache_key = f"calendar.ics:{token}"
        cached = cache.get(cache_key)
        if cached is not None:
            response = HttpResponse(cached, content_type="text/calendar")
            response["Content-Disposition"] = 'attachment; filename="neuromancers.ics"'
            return response

        bookings = (
            feed_token.user.bookings.filter(
                status__in=[BookingStatus.PENDING, BookingStatus.PAID],
                meeting__status=MeetingStatus.PUBLISHED,
            )
            .select_related("meeting")
            .prefetch_related("sessions")
        )
        ics = build_ics(bookings)
        cache.set(cache_key, ics, 45)
        response = HttpResponse(ics, content_type="text/calendar")
        response["Content-Disposition"] = 'attachment; filename="neuromancers.ics"'
        return response
