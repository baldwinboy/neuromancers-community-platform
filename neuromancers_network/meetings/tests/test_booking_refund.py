"""Booking-level refunds for sessionless group purchases."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from neuromancers_network.core.models import StripeSettings
from neuromancers_network.meetings.models import Booking
from neuromancers_network.meetings.models import BookingStatus
from neuromancers_network.meetings.models import MeetingRequest
from neuromancers_network.meetings.models import MeetingRequestStatus
from neuromancers_network.meetings.tests.factories import create_meeting
from neuromancers_network.payments.services import refund_booking
from neuromancers_network.peers.tests.factories import make_peer
from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

PAID_AMOUNT = Decimal("25.00")
PAID_MINOR = 2500


def _booking(*, status=BookingStatus.PAID):
    peer = make_peer()
    return Booking.objects.create(
        meeting=create_meeting(peer),
        support_seeker=UserFactory(),
        status=status,
        total_amount=PAID_AMOUNT,
        currency="GBP",
        stripe_payment_intent_id="pi_group",
    )


def test_refunds_a_paid_sessionless_booking():
    config = StripeSettings.load()
    config.secret_key = "sk_test_123"  # noqa: S105
    config.save()
    booking = _booking()

    with (
        patch(
            "neuromancers_network.payments.services.stripe.Refund.create",
        ) as create_refund,
        patch(
            "neuromancers_network.payments.services.StripeRefund.sync_from_stripe_data",
        ),
    ):
        create_refund.return_value = SimpleNamespace(id="re_one")
        refund_booking(booking, "Care provider cancelled")

    booking.refresh_from_db()
    assert booking.status == BookingStatus.REFUNDED
    assert create_refund.call_args.kwargs["payment_intent"] == "pi_group"
    assert create_refund.call_args.kwargs["amount"] == PAID_MINOR


def test_refuses_a_booking_with_sessions():
    booking = _booking()
    MeetingRequest.objects.create(
        meeting=booking.meeting,
        support_seeker=booking.support_seeker,
        booking=booking,
        status=MeetingRequestStatus.PAID,
    )

    with pytest.raises(ValueError, match="request-level refunds"):
        refund_booking(booking)


def test_refuses_an_unpaid_booking():
    booking = _booking(status=BookingStatus.PENDING)

    with pytest.raises(ValueError, match="Only a paid booking"):
        refund_booking(booking)


def test_refuses_a_booking_without_a_payment_intent():
    booking = _booking()
    booking.stripe_payment_intent_id = ""
    booking.save(update_fields=["stripe_payment_intent_id"])

    with pytest.raises(ValueError, match="no payment intent"):
        refund_booking(booking)
