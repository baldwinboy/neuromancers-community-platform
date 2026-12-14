"""Refund request form page: only paid, owned requests may be refunded."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

import pytest

from neuromancers_network.meetings.forms_pages import FormSubmissionError
from neuromancers_network.meetings.forms_pages import RefundRequestFormPage
from neuromancers_network.meetings.models import MeetingRequest
from neuromancers_network.meetings.models import MeetingRequestStatus
from neuromancers_network.meetings.models import RefundRequest
from neuromancers_network.meetings.tests.factories import create_meeting
from neuromancers_network.peers.tests.factories import make_peer
from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def _paid_request(*, payment_intent="pi_refund"):
    peer = make_peer()
    meeting = create_meeting(peer)
    meeting.refund_requires_approval = True
    meeting.save(update_fields=["refund_requires_approval"])
    seeker = UserFactory()
    request_row = MeetingRequest.objects.create(
        meeting=meeting,
        support_seeker=seeker,
        status=MeetingRequestStatus.PAID,
        price_paid=Decimal("25.00"),
        price_paid_currency="GBP",
        stripe_payment_intent_id=payment_intent,
    )
    return request_row, seeker


def _page(user):
    page = RefundRequestFormPage(title="Refund")
    page._daisie_request = SimpleNamespace(user=user)  # noqa: SLF001
    return page


def _form(request_row, *, amount=None):
    return SimpleNamespace(
        cleaned_data={
            "meeting_request": request_row.pk,
            "reason": "I can no longer attend",
            "amount": amount,
        },
    )


def test_paid_request_creates_a_refund_request():
    request_row, seeker = _paid_request()

    result = _page(seeker).create_instance_from_submission(_form(request_row))

    assert result == request_row
    refund = RefundRequest.objects.get(meeting_request=request_row)
    assert refund.reason == "I can no longer attend"


def test_request_without_a_payment_is_rejected():
    request_row, seeker = _paid_request(payment_intent="")

    with pytest.raises(FormSubmissionError, match="no payment"):
        _page(seeker).create_instance_from_submission(_form(request_row))

    assert not RefundRequest.objects.filter(meeting_request=request_row).exists()


def test_another_members_request_is_rejected():
    request_row, _seeker = _paid_request()

    with pytest.raises(FormSubmissionError, match="could not be found"):
        _page(UserFactory()).create_instance_from_submission(_form(request_row))

    assert not RefundRequest.objects.filter(meeting_request=request_row).exists()


def test_anonymous_submission_is_rejected():
    request_row, _seeker = _paid_request()

    with pytest.raises(FormSubmissionError, match="Sign in"):
        _page(None).create_instance_from_submission(_form(request_row))


def test_non_numeric_request_id_is_rejected():
    _request_row, seeker = _paid_request()
    form = SimpleNamespace(
        cleaned_data={
            "meeting_request": "not-a-pk",
            "reason": "Broken",
            "amount": None,
        },
    )

    with pytest.raises(FormSubmissionError, match="could not be found"):
        _page(seeker).create_instance_from_submission(form)
