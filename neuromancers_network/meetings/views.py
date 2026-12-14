"""Small htmx fragments for meeting form pages."""

from __future__ import annotations

from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.http import Http404
from django.http import HttpResponseRedirect
from django.shortcuts import render
from django.views.generic import TemplateView

from neuromancers_network.core.actions import require_authenticated
from neuromancers_network.meetings.join import join_url_for
from neuromancers_network.meetings.join import resolve_join_target
from neuromancers_network.meetings.models import Booking
from neuromancers_network.meetings.models import BookingStatus
from neuromancers_network.meetings.models import MeetingRequest
from neuromancers_network.meetings.models import MeetingRequestStatus

DEFAULT_TIER_FIELD_NAME = "duration_tiers"


def join_meeting(request, kind, pk):
    """Redirect a participant to the provider's role-appropriate join link."""
    user = require_authenticated(request)
    if kind == "request":
        target = resolve_join_target(user, request_pk=pk)
    elif kind == "meeting":
        target = resolve_join_target(user, meeting_pk=pk)
    else:
        raise Http404
    if target is None:
        message = "You cannot join this session"
        raise PermissionDenied(message)
    return HttpResponseRedirect(join_url_for(user, target))


def tier_row(request):
    """Return one blank duration/price row for the tier repeater."""
    require_authenticated(request)
    name = request.GET.get("name") or DEFAULT_TIER_FIELD_NAME
    return render(request, "meetings/widgets/_tier_row.html", {"name": name})


class PaymentSuccessView(TemplateView):
    """Stripe Checkout return page shown after a successful payment."""

    template_name = "meetings/payment_success.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = getattr(self.request, "user", None)
        session_id = (self.request.GET.get("session_id") or "").strip()
        context["payment_state"] = "pending"
        if (
            not session_id
            or user is None
            or not getattr(user, "is_authenticated", False)
        ):
            return context

        booking = (
            Booking.objects.filter(stripe_checkout_session_id=session_id)
            .filter(Q(support_seeker=user) | Q(meeting__peer=user))
            .first()
        )
        if booking is not None:
            context["payment_state"] = (
                "confirmed" if booking.status == BookingStatus.PAID else "pending"
            )
            context["booking"] = booking
            return context

        meeting_request = (
            MeetingRequest.objects.filter(stripe_checkout_session_id=session_id)
            .filter(Q(support_seeker=user) | Q(meeting__peer=user))
            .first()
        )
        if meeting_request is not None:
            context["payment_state"] = (
                "confirmed"
                if meeting_request.status == MeetingRequestStatus.PAID
                else "pending"
            )
            context["meeting_request"] = meeting_request
            return context

        # Subscription checkouts are not tied to a booking; their local
        # dj-stripe Session row is created when checkout starts.
        from djstripe.models import Session as StripeSession  # noqa: PLC0415

        from neuromancers_network.payments.models import PaymentProfile  # noqa: PLC0415

        stripe_session = StripeSession.objects.filter(id=session_id).first()
        session_data = (
            stripe_session.stripe_data if stripe_session is not None else None
        )
        if session_data and session_data.get("mode") == "subscription":
            profile_id = str(
                (session_data.get("metadata") or {}).get("payment_profile_id") or "",
            )
            profile = (
                PaymentProfile.objects.filter(pk=int(profile_id), user=user).first()
                if profile_id.isdigit()
                else None
            )
            if (
                profile is not None
                and getattr(
                    profile,
                    "peer_subscription",
                    None,
                )
                is not None
            ):
                context["payment_state"] = "confirmed"
        return context


class PaymentCancelledView(TemplateView):
    """Stripe Checkout return page shown when payment is abandoned."""

    template_name = "meetings/payment_cancelled.html"
