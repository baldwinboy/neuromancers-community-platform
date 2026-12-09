"""Factories shared by calendar tests."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from neuromancers_network.core.models import CalendarBusyBlock
from neuromancers_network.core.models import CalendarConnection
from neuromancers_network.meetings.models import ApprovalPolicy
from neuromancers_network.meetings.models import Meeting
from neuromancers_network.meetings.models import MeetingRequest
from neuromancers_network.meetings.models import MeetingRequestStatus
from neuromancers_network.meetings.models import MeetingStatus
from neuromancers_network.meetings.models import MeetingType
from neuromancers_network.meetings.models import PricingType
from neuromancers_network.meetings.tests.factories import create_meeting
from neuromancers_network.peers.tests.factories import make_peer
from neuromancers_network.users.tests.factories import UserFactory


def make_connection(user, *, provider="google", status="active", **kwargs):
    return CalendarConnection.objects.create(
        user=user,
        provider=provider,
        status=status,
        **kwargs,
    )


def make_block(  # noqa: PLR0913
    connection,
    *,
    start,
    end,
    is_all_day=False,
    availability="busy",
    event_id="evt-1",
):
    return CalendarBusyBlock.objects.create(
        connection=connection,
        provider_event_id=event_id,
        start=start,
        end=end,
        is_all_day=is_all_day,
        availability=availability,
    )


def make_session_for(  # noqa: PLR0913
    user,
    *,
    start=None,
    duration=60,
    status=MeetingRequestStatus.APPROVED,
    peer=None,
    seeker=None,
    meeting_type=MeetingType.ONE_ON_ONE,
):
    peer = peer or make_peer()
    seeker = seeker or (user if user != peer else UserFactory())
    start = start or (timezone.now() + timedelta(hours=24))
    if meeting_type == MeetingType.GROUP:
        meeting = Meeting(
            peer=peer,
            title="Group session",
            description="Test",
            meeting_type=MeetingType.GROUP,
            pricing_type=PricingType.FIXED,
            price=Decimal("10.00"),
            approval_policy=ApprovalPolicy.PAY_AFTER_JOIN,
            currency="GBP",
            scheduled_at=start,
            duration_minutes=duration,
            max_participants=5,
            status=MeetingStatus.PUBLISHED,
        )
        meeting.save(validate=False)
        request = MeetingRequest(
            meeting=meeting,
            support_seeker=seeker,
            status=status,
        )
    else:
        meeting = create_meeting(peer=peer)
        request = MeetingRequest(
            meeting=meeting,
            support_seeker=seeker,
            requested_start_time=start,
            requested_duration_minutes=duration,
            status=status,
        )
    request.save(validate=False)
    return request
