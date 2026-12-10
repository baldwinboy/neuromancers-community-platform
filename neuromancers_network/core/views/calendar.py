from __future__ import annotations

import contextlib
from urllib.parse import quote

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.cache import cache
from django.db.models import Q
from django.http import Http404
from django.http import HttpResponse
from django.http import HttpResponseBadRequest
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.shortcuts import redirect
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.translation import gettext_lazy as _
from django.views import View
from django.views.generic import TemplateView
from django_smart_ratelimit import rate_limit
from django_smart_ratelimit import user_or_ip_key

from neuromancers_network.core.actions import calendar_revoke_token
from neuromancers_network.core.actions import calendar_rotate_token
from neuromancers_network.core.calendar_sync.constants import (
    MANUAL_SYNC_COOLDOWN_SECONDS,
)
from neuromancers_network.core.calendar_sync.providers.base import CalendarError
from neuromancers_network.core.calendar_sync.providers.base import CalendarLinkError
from neuromancers_network.core.calendar_sync.providers.base import (
    CalendarOAuthStateError,
)
from neuromancers_network.core.calendar_sync.providers.base import ProviderConfigError
from neuromancers_network.core.calendar_sync.services import begin_oauth
from neuromancers_network.core.calendar_sync.services import cancel_oauth
from neuromancers_network.core.calendar_sync.services import complete_oauth
from neuromancers_network.core.calendar_sync.services import connect_public_calendar
from neuromancers_network.core.calendar_sync.services import disconnect_connection
from neuromancers_network.core.ical import build_ics
from neuromancers_network.core.models import CalendarConflict
from neuromancers_network.core.models import CalendarConflictStatus
from neuromancers_network.core.models import CalendarConnection
from neuromancers_network.core.models import CalendarConnectionStatus
from neuromancers_network.core.models import CalendarFeedToken
from neuromancers_network.core.models import CalendarProvider
from neuromancers_network.core.models import IntegrationSettings
from neuromancers_network.meetings.models import Booking
from neuromancers_network.meetings.models import BookingStatus
from neuromancers_network.meetings.models import MeetingStatus
from neuromancers_network.meetings.selectors import booking_for_viewer

_FEED_FILENAME = "neuromancers.ics"


def _rate_limit_key(request, *args, **kwargs):
    """Adapt the string-only key helper to views that receive URL kwargs."""
    return user_or_ip_key(request)


def _feed_response(content: bytes, *, download: bool) -> HttpResponse:
    disposition = "attachment" if download else "inline"
    response = HttpResponse(content, content_type="text/calendar; charset=utf-8")
    response["Content-Disposition"] = f'{disposition}; filename="{_FEED_FILENAME}"'
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


class CalendarFeedView(View):
    """Serve a read-only ICS feed for the token owner's bookings."""

    def get(self, request, token):
        feed_token = (
            CalendarFeedToken.objects.filter(
                token=token,
                is_active=True,
                user__is_active=True,
            )
            .select_related("user")
            .first()
        )
        if feed_token is None:
            raise Http404

        download = request.GET.get("download") in {"1", "true", "yes"}
        cache_key = f"calendar.ics:{token}"
        cached = cache.get(cache_key)
        if cached is not None:
            return _feed_response(cached, download=download)

        bookings = (
            Booking.objects.filter(
                Q(support_seeker=feed_token.user) | Q(meeting__peer=feed_token.user),
                status__in=[BookingStatus.PENDING, BookingStatus.PAID],
                meeting__status=MeetingStatus.PUBLISHED,
            )
            .select_related("meeting", "meeting__peer")
            .prefetch_related("sessions")
            .distinct()
        )
        ics = build_ics(bookings)
        cache.set(cache_key, ics, 45)
        return _feed_response(ics, download=download)


class BookingCalendarDownloadView(LoginRequiredMixin, View):
    """Participant-scoped download of one booking as an ICS file."""

    def get(self, request, pk):
        booking = booking_for_viewer(request, pk)
        if booking is None:
            raise Http404
        if booking.status not in {BookingStatus.PENDING, BookingStatus.PAID}:
            raise Http404
        if booking.meeting.status != MeetingStatus.PUBLISHED:
            raise Http404
        response = HttpResponse(
            build_ics([booking]),
            content_type="text/calendar; charset=utf-8",
        )
        response["Content-Disposition"] = (
            f'attachment; filename="neuromancers-booking-{booking.pk}.ics"'
        )
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        return response


def _management_context(request) -> dict:
    integration = IntegrationSettings.load(request)
    token = getattr(request.user, "calendar_feed_token", None)
    feed_active = bool(token and token.is_active)
    if feed_active and token is not None:
        feed_url = request.build_absolute_uri(
            reverse("calendar_feed", args=[token.token]),
        )
    else:
        feed_url = ""
    webcal_url = feed_url.replace("https://", "webcal://").replace(
        "http://",
        "webcal://",
    )
    connections = {
        connection.provider: connection
        for connection in request.user.calendar_connections.all()
    }
    cards = []
    for provider, label in (
        (CalendarProvider.GOOGLE, _("Google Calendar")),
        (CalendarProvider.MICROSOFT, _("Microsoft 365 / Outlook")),
        (CalendarProvider.APPLE, _("Apple / public calendar")),
    ):
        connection = connections.get(provider)
        configured = integration.calendar_sync_enabled
        if provider == CalendarProvider.GOOGLE:
            configured = configured and integration.google_calendar_configured
        elif provider == CalendarProvider.MICROSOFT:
            configured = configured and integration.microsoft_calendar_configured
        cards.append(
            {
                "key": provider,
                "label": label,
                "configured": configured,
                "connection": connection,
                "connect_url": (
                    reverse(f"calendar_connect_{provider}")
                    if provider != CalendarProvider.APPLE
                    else ""
                ),
                "disconnect_url": reverse(
                    "calendar_disconnect",
                    args=[provider],
                ),
                "sync_url": (
                    reverse("calendar_connection_sync", args=[connection.pk])
                    if connection is not None
                    else ""
                ),
            },
        )
    return {
        "integration": integration,
        "feed_active": feed_active,
        "feed_url": feed_url,
        "download_url": f"{feed_url}?download=1" if feed_url else "",
        "webcal_url": webcal_url,
        "google_url": (
            "https://calendar.google.com/calendar/r?cid=" + quote(webcal_url, safe="")
            if webcal_url
            else ""
        ),
        "outlook_url": (
            "https://outlook.live.com/calendar/0/addfromweb?url="
            + quote(webcal_url, safe="")
            if webcal_url
            else ""
        ),
        "apple_url": webcal_url,
        "provider_cards": cards,
        "open_conflicts": CalendarConflict.objects.filter(
            user=request.user,
            status=CalendarConflictStatus.OPEN,
        ).select_related("meeting_request", "meeting_request__meeting", "connection"),
    }


class CalendarManagementView(LoginRequiredMixin, TemplateView):
    """Single home for feed controls and connected calendars."""

    template_name = "core/calendar_management.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(_management_context(self.request))
        return context


class CalendarTokenActionView(LoginRequiredMixin, View):
    """Rotate or revoke the feed token after an explicit no-JS confirmation."""

    template_name = "core/calendar_management.html"

    def post(self, request, action):
        if action not in {"rotate", "revoke"}:
            raise Http404
        if request.POST.get("confirm") != "1":
            context = _management_context(request)
            context["confirm_action"] = {
                "kind": action,
                "url": request.path,
                "title": (
                    _("Rotate your calendar feed link?")
                    if action == "rotate"
                    else _("Disconnect your calendar feed?")
                ),
                "body": (
                    _(
                        "The old link stops working immediately. You will need "
                        "to re-subscribe with the new link.",
                    )
                    if action == "rotate"
                    else _("Anyone using the old link will lose access immediately.")
                ),
            }
            return render(request, self.template_name, context)
        if action == "rotate":
            calendar_rotate_token(request, request.POST)
        else:
            calendar_revoke_token(request, request.POST)
        return redirect("calendar_management")


class OAuthConnectView(LoginRequiredMixin, View):
    """Start a Google or Microsoft OAuth connection."""

    @method_decorator(rate_limit(key=_rate_limit_key, rate="30/m"), name="dispatch")
    def dispatch(self, *args, **kwargs):
        return super().dispatch(*args, **kwargs)

    def get(self, request, provider):
        if provider not in {
            CalendarProvider.GOOGLE,
            CalendarProvider.MICROSOFT,
        }:
            raise Http404
        try:
            url = begin_oauth(provider, request)
        except ProviderConfigError as exc:
            messages.error(request, str(exc))
            return redirect("calendar_management")
        return HttpResponseRedirect(url)


class OAuthCallbackView(LoginRequiredMixin, View):
    """Complete a Google or Microsoft OAuth connection."""

    @method_decorator(rate_limit(key=_rate_limit_key, rate="30/m"), name="dispatch")
    def dispatch(self, *args, **kwargs):
        return super().dispatch(*args, **kwargs)

    def get(self, request, provider):  # noqa: C901
        if provider not in {
            CalendarProvider.GOOGLE,
            CalendarProvider.MICROSOFT,
        }:
            raise Http404
        state = request.GET.get("state", "")
        error = request.GET.get("error", "")
        if error:
            try:
                if state:
                    cancel_oauth(provider, request, state=state)
            except CalendarOAuthStateError:
                pass
            messages.error(request, _("Calendar connection was cancelled."))
            return redirect("calendar_management")
        code = request.GET.get("code", "")
        if not code or not state:
            return HttpResponseBadRequest("Missing OAuth code or state.")
        try:
            connection = complete_oauth(provider, request, code=code, state=state)
        except CalendarOAuthStateError as exc:
            return HttpResponseBadRequest(str(exc))
        except CalendarError as exc:
            messages.error(request, str(exc))
            return redirect("calendar_management")
        except Exception:  # noqa: BLE001 - never leak provider details
            messages.error(request, _("Calendar connection failed."))
            return redirect("calendar_management")
        try:
            from django.db import transaction  # noqa: PLC0415

            from neuromancers_network.core.tasks import sync_calendar_connection  # noqa: PLC0415

            def _queue_first_sync() -> None:
                try:
                    sync_calendar_connection.delay(connection.pk)
                except Exception:  # noqa: BLE001 - connect must still succeed
                    messages.warning(
                        request,
                        _(
                            "Calendar connected, but the first sync could not "
                            "be queued.",
                        ),
                    )

            transaction.on_commit(_queue_first_sync)
        except Exception:  # noqa: BLE001 - connect must still succeed
            messages.warning(
                request,
                _("Calendar connected, but the first sync could not be queued."),
            )
        messages.success(request, _("Calendar connected."))
        return redirect("calendar_management")


class CalendarDisconnectView(LoginRequiredMixin, View):
    """Disconnect one provider for the authenticated user."""

    def post(self, request, provider):
        if provider not in CalendarProvider.values:
            raise Http404
        connection = CalendarConnection.objects.filter(
            user=request.user,
            provider=provider,
        ).first()
        if connection is not None:
            disconnect_connection(connection, request=request, actor=request.user)
            messages.success(request, _("Calendar disconnected."))
        return redirect("calendar_management")


class AppleCalendarConnectView(LoginRequiredMixin, View):
    """Connect or replace a public Apple Calendar link."""

    def post(self, request):
        raw_url = (request.POST.get("public_feed_url") or "").strip()
        if not raw_url:
            messages.error(request, _("Paste an Apple Calendar public link."))
            return redirect("calendar_management")
        try:
            connection = connect_public_calendar(request.user, raw_url)
        except ProviderConfigError as exc:
            messages.error(request, str(exc))
            return redirect("calendar_management")
        except CalendarLinkError as exc:
            messages.error(request, str(exc))
            return redirect("calendar_management")
        except Exception:  # noqa: BLE001 - never leak provider details
            messages.error(request, _("That calendar could not be connected."))
            return redirect("calendar_management")
        if connection.status == CalendarConnectionStatus.NEEDS_REAUTH:
            messages.warning(
                request,
                _("That link could not be read. Replace it to try again."),
            )
        else:
            messages.success(request, _("Public calendar connected."))
        return redirect("calendar_management")


class CalendarSyncNowView(LoginRequiredMixin, View):
    """Queue a manual sync for one owned connection."""

    def post(self, request, pk):
        connection = get_object_or_404(
            CalendarConnection,
            pk=pk,
            user=request.user,
        )
        integration = IntegrationSettings.load(request)
        if not integration.calendar_sync_enabled:
            messages.error(request, _("Calendar sync is turned off."))
            return redirect("calendar_management")
        key = f"calendar.sync.requested:{connection.pk}"
        try:
            allowed = cache.add(
                key,
                value=True,
                timeout=MANUAL_SYNC_COOLDOWN_SECONDS,
            )
        except Exception:  # noqa: BLE001 - cache failure must not block sync
            allowed = True
        if not allowed:
            messages.info(request, _("A sync was requested recently."))
            return redirect("calendar_management")
        connection.last_sync_requested_at = timezone.now()
        connection.save(update_fields=["last_sync_requested_at", "updated_at"])
        try:
            from neuromancers_network.core.tasks import sync_calendar_connection  # noqa: PLC0415

            sync_calendar_connection.delay(connection.pk)
        except Exception:  # noqa: BLE001 - show a safe failure
            with contextlib.suppress(Exception):
                cache.delete(key)
            messages.error(request, _("The sync could not be queued."))
            return redirect("calendar_management")
        messages.success(request, _("Sync started."))
        return redirect("calendar_management")


class CalendarConflictDismissView(LoginRequiredMixin, View):
    """Dismiss one owned calendar conflict."""

    def post(self, request, pk):
        conflict = get_object_or_404(
            CalendarConflict,
            pk=pk,
            user=request.user,
        )
        conflict.status = CalendarConflictStatus.DISMISSED
        conflict.save(update_fields=["status", "updated_at"])
        messages.success(request, _("Conflict dismissed."))
        return redirect("calendar_management")
