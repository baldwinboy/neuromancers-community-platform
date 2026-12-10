"""Action handlers for peer applications and Stripe Connect onboarding."""

from __future__ import annotations

import logging
from datetime import datetime

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.dateparse import parse_datetime
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext_lazy as _

from neuromancers_network.core.actions import redirect_back
from neuromancers_network.core.actions import require_authenticated
from neuromancers_network.payments.services import StripeBalanceError
from neuromancers_network.payments.services import ensure_payment_profile
from neuromancers_network.peers.models import PeerApplication
from neuromancers_network.peers.models import PeerAvailability
from neuromancers_network.peers.models.profile import PROVIDER_AGREEMENT_VERSION

logger = logging.getLogger(__name__)


def _require_provider_agreement(user):
    profile = getattr(user, "peer_profile", None)
    if profile is None or not profile.has_accepted_provider_agreement:
        message = "Accept the care provider agreement first"
        raise PermissionDenied(message)
    return profile


def _onboarding_url(request, candidate, fallback):
    if not candidate:
        return fallback
    absolute = request.build_absolute_uri(candidate)
    if url_has_allowed_host_and_scheme(
        absolute,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return absolute
    return fallback


def peer_connect_stripe(request, data):
    from neuromancers_network.core.audience import can_connect_stripe  # noqa: PLC0415
    from neuromancers_network.core.models import StripeSettings  # noqa: PLC0415

    user = require_authenticated(request)
    _require_provider_agreement(user)
    if not can_connect_stripe(request):
        message = "Stripe is already connected or is not available yet"
        raise PermissionDenied(message)
    payment_profile = ensure_payment_profile(user)

    stripe_settings = StripeSettings.load(request)
    fallback = request.build_absolute_uri(user.get_absolute_url())
    refresh_url = stripe_settings.onboarding_refresh_url or _onboarding_url(
        request,
        data.get("refresh_url"),
        fallback,
    )
    return_url = stripe_settings.onboarding_redirect_url or _onboarding_url(
        request,
        data.get("return_url"),
        fallback,
    )
    link = payment_profile.create_stripe_onboarding_link(
        refresh_url=refresh_url,
        return_url=return_url,
    )
    return HttpResponseRedirect(link.url)


def peer_subscribe(request, data):
    """Start the peer subscription checkout (Stripe test mode)."""
    from neuromancers_network.core.models import StripeSettings  # noqa: PLC0415
    from neuromancers_network.payments.services import create_subscription_checkout  # noqa: PLC0415

    user = require_authenticated(request)
    if not StripeSettings.load(request).subscription_enabled:
        message = "Subscriptions are disabled"
        raise PermissionDenied(message)
    from neuromancers_network.core.audience import can_start_plan  # noqa: PLC0415

    _require_provider_agreement(user)
    if not can_start_plan(request):
        message = "A plan is already active or the provider is not ready"
        raise PermissionDenied(message)
    payment_profile = ensure_payment_profile(user)
    return HttpResponseRedirect(create_subscription_checkout(payment_profile, request))


def peer_open_stripe_dashboard(request, data):
    """Open the peer's Stripe Express dashboard, onboarding the account first."""
    from neuromancers_network.core.audience import can_open_stripe_dashboard  # noqa: PLC0415
    from neuromancers_network.payments.services import ensure_stripe_account  # noqa: PLC0415

    user = require_authenticated(request)
    _require_provider_agreement(user)
    if not can_open_stripe_dashboard(request):
        message = (
            "Only eligible, connected care providers can open the Stripe dashboard"
        )
        raise PermissionDenied(message)

    ensure_stripe_account(user)
    payment_profile = getattr(user, "payment_profile", None)
    if payment_profile is None:
        message = "No payment profile for this user"
        raise PermissionDenied(message)
    return HttpResponseRedirect(payment_profile.create_express_dashboard_link())


def peer_open_customer_portal(request, data):
    """Open the provider's Stripe Customer Portal."""
    from neuromancers_network.core.audience import is_peer  # noqa: PLC0415
    from neuromancers_network.payments.services import ensure_payment_profile  # noqa: PLC0415

    user = require_authenticated(request)
    if not is_peer(request):
        message = "Only care providers can manage a subscription"
        raise PermissionDenied(message)

    payment_profile = ensure_payment_profile(user)
    return_url = request.build_absolute_uri("/dashboard/")
    return HttpResponseRedirect(
        payment_profile.create_customer_portal_link(return_url=return_url),
    )


def peer_accept_provider_agreement(request, data):
    from neuromancers_network.core.audience import can_accept_provider_agreement  # noqa: PLC0415

    user = require_authenticated(request)
    if not can_accept_provider_agreement(request):
        message = "The provider agreement cannot be accepted"
        raise PermissionDenied(message)
    profile = getattr(user, "peer_profile", None)
    if profile is None:
        message = "Only care providers can accept the provider agreement"
        raise PermissionDenied(message)
    profile.provider_agreement_accepted_at = timezone.now()
    profile.provider_agreement_version = PROVIDER_AGREEMENT_VERSION
    profile.save(
        update_fields=[
            "provider_agreement_accepted_at",
            "provider_agreement_version",
            "updated_at",
        ],
    )
    return redirect_back(request)


def peer_stripe_disconnect(request, data):
    """Delete the peer's connected Stripe account and unlink the local profile."""
    from neuromancers_network.core.audience import can_disconnect_stripe  # noqa: PLC0415
    from neuromancers_network.payments.services import disconnect_stripe_account  # noqa: PLC0415

    user = require_authenticated(request)
    if not can_disconnect_stripe(request):
        message = "No connected Stripe account to disconnect"
        raise PermissionDenied(message)
    payment_profile = getattr(user, "payment_profile", None)
    if payment_profile is None:
        message = "No connected Stripe account to disconnect"
        raise PermissionDenied(message)
    try:
        disconnect_stripe_account(payment_profile)
    except StripeBalanceError:
        messages.error(
            request,
            _("Withdraw any remaining funds from Stripe before disconnecting."),
        )
        return redirect_back(request)
    except ValueError as exc:
        logger.warning("Stripe disconnect failed for user %s: %s", user.pk, exc)
        messages.error(
            request,
            _("We could not disconnect Stripe. Please try again or contact support."),
        )
        return redirect_back(request)
    messages.success(request, _("Stripe has been disconnected."))
    return redirect_back(request)


def _parse_dt(value):
    """Parse an ISO datetime/date string into an aware datetime, or ``None``."""
    if value in (None, ""):
        return None
    parsed = parse_datetime(str(value))
    if parsed is None:
        as_date = parse_date(str(value))
        if as_date is None:
            return None
        parsed = datetime.combine(as_date, datetime.min.time())
    if timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed)
    return parsed


def availability_create(request, data):
    user = require_authenticated(request)
    window = PeerAvailability(
        peer=user,
        start=_parse_dt(data.get("start") or data.get("starts_at")),
        end=_parse_dt(data.get("end") or data.get("ends_at")),
        occurrence=(data.get("occurrence") or ""),
        occurrence_starts_at=_parse_dt(data.get("occurrence_starts_at")),
        occurrence_ends_at=_parse_dt(data.get("occurrence_ends_at")),
        reason=(data.get("reason") or ""),
    )
    window.full_clean()
    window.save()
    return redirect_back(request)


def availability_delete(request, data):
    user = require_authenticated(request)
    pk = (
        data.get("window")
        or data.get("availability")
        or data.get("pk")
        or data.get("target")
    )
    window = get_object_or_404(PeerAvailability, pk=pk)
    if window.peer_id != user.pk and not user.is_moderator:
        message = "You cannot manage this availability window"
        raise PermissionDenied(message)
    window.delete()
    return redirect_back(request)


def peer_answer_question(request, data):
    """Answer the applicant's single open clarification question."""
    user = require_authenticated(request)
    application = PeerApplication.objects.filter(user=user).first()
    if application is None:
        msg = "You do not have a peer application."
        raise PermissionDenied(msg)

    question = application.questions.filter(answered_at__isnull=True).first()
    if question is None:
        msg = "There is no open question to answer."
        raise PermissionDenied(msg)

    try:
        question.record_answer(
            data.get("answer") or "",
            answered_by=user,
        )
    except ValueError as exc:
        raise PermissionDenied(str(exc)) from exc

    messages.success(request, _("Your answer has been sent."))
    return redirect_back(request)
