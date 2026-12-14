"""Stripe Connect and webhook helpers for the platform."""

from __future__ import annotations

import logging
import uuid
from decimal import Decimal
from typing import TYPE_CHECKING

import stripe
from django.core.cache import cache
from django.core.exceptions import ObjectDoesNotExist
from djstripe.enums import SubscriptionStatus
from djstripe.models import Account as StripeAccount
from djstripe.models import Customer as StripeCustomer
from djstripe.models import Refund as StripeRefund
from djstripe.models import Session as StripeSession
from djstripe.models import WebhookEndpoint as StripeWebhookEndpoint

from neuromancers_network.core.models import StripeSettings

if TYPE_CHECKING:
    from neuromancers_network.payments.models import PaymentProfile

logger = logging.getLogger(__name__)

DEFAULT_WEBHOOK_EVENTS = [
    "account.updated",
    "checkout.session.completed",
    "checkout.session.async_payment_succeeded",
    "checkout.session.async_payment_failed",
    "payment_intent.succeeded",
    "charge.refunded",
    "charge.dispute.created",
    "charge.dispute.closed",
    "customer.subscription.created",
    "customer.subscription.updated",
    "customer.subscription.deleted",
    "invoice.payment_succeeded",
    "invoice.paid",
    "invoice.payment_failed",
]


def _individual_payload(user) -> dict:
    parts = (user.name or "").split(" ", 1)
    individual = {
        "first_name": parts[0] if parts else "",
        "last_name": parts[1] if len(parts) > 1 else "",
    }
    date_of_birth = getattr(user, "date_of_birth", None)
    if date_of_birth is not None:
        individual["dob"] = {
            "day": date_of_birth.day,
            "month": date_of_birth.month,
            "year": date_of_birth.year,
        }
    return individual


def ensure_payment_profile(user) -> PaymentProfile:
    """Return the user's payment profile, bootstrapping it lazily if missing.

    Creates the local ``PaymentProfile`` and its dj-stripe ``Customer`` on first
    use. Idempotent: an existing profile is returned untouched.
    """
    from neuromancers_network.payments.models import PaymentProfile  # noqa: PLC0415

    existing = getattr(user, "payment_profile", None)
    if existing is not None:
        return existing

    stripe_settings = StripeSettings.load()
    if not stripe_settings.secret_key:
        message = "Stripe secret key is not configured"
        raise ValueError(message)

    stripe.api_key = stripe_settings.secret_key
    customer = stripe.Customer.create(
        email=user.email,
        name=user.name or user.get_username(),
        metadata={"user_id": str(user.pk)},
        idempotency_key=f"customer:{user.pk}",
    )
    stripe_customer = StripeCustomer.sync_from_stripe_data(
        customer,
        api_key=stripe_settings.secret_key,
    )
    profile, _created = PaymentProfile.objects.get_or_create(
        user=user,
        defaults={"stripe_customer_id": stripe_customer},
    )
    return profile


def ensure_stripe_account(user) -> StripeAccount:
    """Return the user's connected account, creating an express account if needed."""
    profile = ensure_payment_profile(user)
    if profile.stripe_connect_account_id:
        try:
            existing = profile.stripe_connect_account_id
        except ObjectDoesNotExist:
            existing = None
        if existing is not None:
            return existing

    stripe_settings = StripeSettings.load()
    if not stripe_settings.secret_key:
        message = "Stripe secret key is not configured"
        raise ValueError(message)

    country = (
        getattr(getattr(user, "user_profile", None), "country", "")
        or stripe_settings.connect_country
        or "GB"
    )

    stripe.api_key = stripe_settings.secret_key
    account = stripe.Account.create(
        type="express",
        country=country,
        email=user.email,
        business_type="individual",
        individual=_individual_payload(user),  # type: ignore[arg-type]
        capabilities={
            "transfers": {"requested": True},
            "card_payments": {"requested": True},
        },
        idempotency_key=f"connect-account:{user.pk}",
    )
    stripe_account = StripeAccount.sync_from_stripe_data(
        account,
        api_key=stripe_settings.secret_key,
    )
    profile.stripe_connect_account_id = stripe_account
    profile.save(update_fields=["stripe_connect_account_id", "updated_at"])
    return stripe_account


def receipt_url_for(payment_intent_id: str) -> str:
    """Return the Stripe hosted receipt URL for a synced payment intent, if any."""
    from djstripe.models import Charge as StripeCharge  # noqa: PLC0415

    if not payment_intent_id:
        return ""
    charge = StripeCharge.objects.filter(payment_intent_id=payment_intent_id).first()
    if charge is None:
        return ""
    return charge.receipt_url or ""


class StripeBalanceError(ValueError):
    """A connected account still holds funds and cannot be deleted."""


def _balance_minor_units(balance) -> int:
    total = 0
    for bucket in ("available", "pending"):
        for entry in getattr(balance, bucket, None) or []:
            total += int(entry.get("amount", 0))
    return total


def _cancel_active_subscription(profile: PaymentProfile) -> None:
    peer_subscription = getattr(profile, "peer_subscription", None)
    if peer_subscription is None:
        return
    subscription_id = peer_subscription.subscription_id
    if not subscription_id:
        return
    try:
        subscription = stripe.Subscription.retrieve(subscription_id)
    except stripe.InvalidRequestError as exc:
        if getattr(exc, "code", None) == "resource_missing":
            logger.info("Stripe subscription %s is already gone", subscription_id)
            return
        logger.exception(
            "Failed to read the Stripe subscription for profile %s",
            profile.pk,
        )
        message = "Could not read the Stripe subscription"
        raise ValueError(message) from exc
    except stripe.StripeError as exc:
        logger.exception(
            "Failed to read the Stripe subscription for profile %s",
            profile.pk,
        )
        message = "Could not read the Stripe subscription"
        raise ValueError(message) from exc
    if subscription.status in {
        SubscriptionStatus.canceled,
        SubscriptionStatus.incomplete_expired,
    }:
        return
    try:
        cancel_subscription(profile, at_period_end=False)
    except stripe.StripeError as exc:
        logger.exception(
            "Failed to cancel the Stripe subscription for profile %s",
            profile.pk,
        )
        message = "Could not cancel the Stripe subscription"
        raise ValueError(message) from exc


def disconnect_stripe_account(profile: PaymentProfile) -> None:
    """Cancel billing, then delete the peer's Stripe account and unlink it."""
    account_id = profile.stripe_connect_account_id_id  # type: ignore[attr-defined]
    if not account_id:
        return

    stripe_settings = StripeSettings.load()
    if not stripe_settings.secret_key:
        message = "Stripe secret key is not configured"
        raise ValueError(message)

    stripe.api_key = stripe_settings.secret_key
    try:
        balance = stripe.Balance.retrieve(stripe_account=account_id)
    except stripe.InvalidRequestError as exc:
        if getattr(exc, "code", None) == "resource_missing":
            logger.info("Stripe account %s is already gone", account_id)
            profile.stripe_connect_account_id = None
            profile.kyc_completed = False
            profile.save(
                update_fields=[
                    "stripe_connect_account_id",
                    "kyc_completed",
                    "updated_at",
                ],
            )
            return
        logger.exception("Failed to read Stripe balance for account %s", account_id)
        message = "Could not verify the Stripe account balance"
        raise ValueError(message) from exc
    except stripe.StripeError as exc:
        logger.exception("Failed to read Stripe balance for account %s", account_id)
        message = "Could not verify the Stripe account balance"
        raise ValueError(message) from exc

    if _balance_minor_units(balance) > 0:
        message = "The Stripe account still holds funds; withdraw them first"
        raise StripeBalanceError(message)

    _cancel_active_subscription(profile)

    try:
        stripe.Account.delete(account_id)
    except stripe.InvalidRequestError as exc:
        if getattr(exc, "code", None) != "resource_missing":
            logger.exception("Failed to delete Stripe account %s", account_id)
            message = "Could not delete the connected Stripe account"
            raise ValueError(message) from exc
    except stripe.StripeError as exc:
        logger.exception("Failed to delete Stripe account %s", account_id)
        message = "Could not delete the connected Stripe account"
        raise ValueError(message) from exc

    profile.stripe_connect_account_id = None
    profile.kyc_completed = False
    profile.save(
        update_fields=[
            "stripe_connect_account_id",
            "kyc_completed",
            "updated_at",
        ],
    )


def create_subscription_checkout(profile: PaymentProfile, request) -> str:
    """Create a Stripe Checkout session for the peer subscription plan.

    Uses the price IDs configured on ``PeerRequirementsSettings``. Intended for
    Stripe test mode during development.
    """
    from neuromancers_network.peers.models import PeerRequirementsSettings  # noqa: PLC0415

    stripe_settings = StripeSettings.load(request)
    if not stripe_settings.is_ready:
        message = "Stripe is not configured"
        raise ValueError(message)

    price_ids = PeerRequirementsSettings.load().peer_plan_price_ids or []
    if not price_ids:
        message = "No peer plan prices are configured"
        raise ValueError(message)

    lock_key = f"subscription.checkout:{profile.pk}"
    attempt_id = uuid.uuid4().hex
    if not cache.add(lock_key, attempt_id, 300):
        message = "A subscription checkout is already in progress"
        raise ValueError(message)

    try:
        stripe.api_key = stripe_settings.secret_key
        session = stripe.checkout.Session.create(
            mode="subscription",
            customer=profile.stripe_customer_id_id,  # type: ignore[attr-defined]
            line_items=[{"price": price_id, "quantity": 1} for price_id in price_ids],
            success_url=request.build_absolute_uri(
                "/pay/success/?session_id={CHECKOUT_SESSION_ID}",
            ),
            cancel_url=request.build_absolute_uri("/pay/cancelled/"),
            metadata={
                "payment_profile_id": str(profile.pk),
                "checkout_attempt": attempt_id,
            },
            idempotency_key=f"subscription-checkout:{profile.pk}:{attempt_id}",
        )
        StripeSession.sync_from_stripe_data(
            session,
            api_key=stripe_settings.secret_key,
        )
        url = session.url
    except Exception:
        cache.delete(lock_key)
        raise
    if url is None:
        cache.delete(lock_key)
        message = "Stripe did not return a checkout URL"
        raise ValueError(message)
    return url


def _peer_subscription_id(profile: PaymentProfile) -> str:
    peer_subscription = getattr(profile, "peer_subscription", None)
    subscription_id = (
        peer_subscription.subscription_id if peer_subscription is not None else ""
    )
    if not subscription_id:
        message = "Payment profile has no peer subscription"
        raise ValueError(message)
    return subscription_id


def cancel_subscription(profile: PaymentProfile, *, at_period_end: bool) -> None:
    """Cancel the peer's subscription immediately or at the period end."""
    stripe_settings = StripeSettings.load()
    if not stripe_settings.secret_key:
        message = "Stripe secret key is not configured"
        raise ValueError(message)

    subscription_id = _peer_subscription_id(profile)
    stripe.api_key = stripe_settings.secret_key
    if at_period_end:
        stripe.Subscription.modify(subscription_id, cancel_at_period_end=True)
        return
    try:
        stripe.Subscription.cancel(subscription_id)
    except stripe.InvalidRequestError as exc:
        if getattr(exc, "code", None) == "resource_missing":
            logger.info("Stripe subscription %s is already gone", subscription_id)
            return
        raise


def refund_booking(booking, reason: str = "") -> None:
    """Refund a sessionless paid group booking against its payment intent.

    Bookings with session requests use request-level refunds so a shared
    Checkout payment intent is never refunded twice.
    """
    from django_fsm import can_proceed  # noqa: PLC0415

    from neuromancers_network.analytics.services import record_activity  # noqa: PLC0415
    from neuromancers_network.analytics.services import record_refund  # noqa: PLC0415
    from neuromancers_network.core.audit import record_audit  # noqa: PLC0415
    from neuromancers_network.meetings.models import BookingStatus  # noqa: PLC0415
    from neuromancers_network.payments.charges import build_refund_kwargs  # noqa: PLC0415

    if booking.status != BookingStatus.PAID:
        message = "Only a paid booking can be refunded"
        raise ValueError(message)
    if booking.sessions.exists():
        message = "Use request-level refunds for bookings with sessions"
        raise ValueError(message)
    if not booking.stripe_payment_intent_id:
        message = "Booking has no payment intent to refund"
        raise ValueError(message)
    amount = booking.total_amount or Decimal("0")
    amount_minor = int(amount * 100)
    if amount_minor <= 0:
        message = "Booking has no amount to refund"
        raise ValueError(message)

    stripe_settings = StripeSettings.load()
    if not stripe_settings.secret_key:
        message = "Stripe secret key is not configured"
        raise ValueError(message)

    peer_profile = getattr(booking.meeting.peer, "payment_profile", None)
    destination = (
        peer_profile.stripe_connect_account_id_id if peer_profile is not None else None
    )
    refund_kwargs = {
        "payment_intent": booking.stripe_payment_intent_id,
        "amount": amount_minor,
        "idempotency_key": f"booking-refund:{booking.pk}:{amount_minor}",
    }
    refund_kwargs.update(
        build_refund_kwargs(
            stripe_settings=stripe_settings,
            destination=destination,
        ),
    )

    stripe.api_key = stripe_settings.secret_key
    refund = stripe.Refund.create(**refund_kwargs)
    StripeRefund.sync_from_stripe_data(
        refund,
        api_key=stripe_settings.secret_key,
    )
    if not can_proceed(booking.refund):
        message = "Booking cannot transition to refunded"
        raise ValueError(message)
    booking.refund()
    booking.save(update_fields=["status", "updated_at"])
    record_refund(
        refund_id=refund.id,
        amount_minor=amount_minor,
        currency=booking.currency,
        occurred_at=booking.updated_at,
        payer=booking.support_seeker,
        payee=booking.meeting.peer,
        provider_object_id=refund.id,
    )
    record_activity(
        event_type="booking_refund",
        object_type="booking",
        object_id=booking.pk,
        occurred_at=booking.updated_at,
    )
    record_audit(
        action="booking.refund",
        user=booking.support_seeker,
        actor=None,
        changes={"booking_id": booking.pk, "reason": reason},
        reason=reason,
    )


def create_express_dashboard_link(profile: PaymentProfile) -> str:
    """Create a Stripe Express dashboard login link for *profile*."""
    stripe_settings = StripeSettings.load()
    if not stripe_settings.secret_key:
        message = "Stripe secret key is not configured"
        raise ValueError(message)

    account_id = profile.stripe_connect_account_id_id  # type: ignore[attr-defined]
    if not account_id:
        message = "Payment profile has no connected Stripe account"
        raise ValueError(message)

    stripe.api_key = stripe_settings.secret_key
    link = stripe.Account.create_login_link(account_id)
    return link.url


def create_webhook_endpoint(
    *,
    url: str,
    enabled_events=None,
    djstripe_uuid=None,
) -> str:
    """Create the platform webhook endpoint, sync it and store its secret."""
    stripe_settings = StripeSettings.load()
    if not stripe_settings.secret_key:
        message = "Stripe secret key is not configured"
        raise ValueError(message)

    stripe.api_key = stripe_settings.secret_key
    endpoint = stripe.WebhookEndpoint.create(
        url=url,
        enabled_events=enabled_events or DEFAULT_WEBHOOK_EVENTS,  # type: ignore[arg-type]
    )
    secret = endpoint.secret
    if secret is None:
        message = "Stripe did not return a webhook secret"
        raise ValueError(message)

    local_endpoint = StripeWebhookEndpoint.sync_from_stripe_data(
        endpoint,
        api_key=stripe_settings.secret_key,
    )
    if djstripe_uuid is not None:
        local_endpoint.djstripe_uuid = djstripe_uuid
        local_endpoint.save(update_fields=["djstripe_uuid"])

    StripeSettings.objects.filter(pk=stripe_settings.pk).update(
        webhook_secret=secret,
    )
    stripe_settings.refresh_from_db(fields=["webhook_secret"])
    return secret
