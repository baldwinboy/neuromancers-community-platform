"""Calendar conflict detection and notifications."""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.utils import timezone

from neuromancers_network.core.calendar_sync.services import detect_calendar_conflicts
from neuromancers_network.core.models import CalendarConflict
from neuromancers_network.core.models import CalendarConflictStatus
from neuromancers_network.core.tests.calendar_factories import make_block
from neuromancers_network.core.tests.calendar_factories import make_connection
from neuromancers_network.core.tests.calendar_factories import make_session_for
from neuromancers_network.inbox.models import Notification
from neuromancers_network.inbox.models import NotificationEventLog
from neuromancers_network.inbox.models import NotificationPreference
from neuromancers_network.meetings.models import MeetingRequestStatus
from neuromancers_network.meetings.models import MeetingType
from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

EXPECTED_CONFLICT_COUNT = 2


def _overlap(user, *, start=None, event_id="evt-1", all_day=False):
    connection = make_connection(user)
    start = start or (timezone.now() + timedelta(hours=24))
    block = make_block(
        connection,
        start=start,
        end=start + timedelta(hours=2),
        event_id=event_id,
        is_all_day=all_day,
    )
    session = make_session_for(user, start=start, duration=60)
    return connection, block, session


class TestConflictDetection:
    def test_creates_conflict_and_one_notification(self):
        user = UserFactory()
        connection, block, session = _overlap(user)

        detect_calendar_conflicts(connection)

        conflict = CalendarConflict.objects.get(
            meeting_request=session,
            busy_block=block,
        )
        assert conflict.status == CalendarConflictStatus.OPEN
        assert (
            NotificationEventLog.objects.filter(
                event_type="calendar_conflict",
            ).count()
            == 1
        )
        assert (
            Notification.objects.filter(
                recipient=user,
                event_type="calendar_conflict",
            ).count()
            == 1
        )

    def test_two_blocks_one_notification_with_count(self):
        user = UserFactory()
        connection, block, session = _overlap(user)
        start = block.start
        make_block(
            connection,
            start=start + timedelta(minutes=30),
            end=start + timedelta(minutes=90),
            event_id="evt-2",
        )

        detect_calendar_conflicts(connection)

        assert (
            CalendarConflict.objects.filter(
                meeting_request=session,
            ).count()
            == EXPECTED_CONFLICT_COUNT
        )
        assert (
            NotificationEventLog.objects.filter(
                event_type="calendar_conflict",
            ).count()
            == 1
        )

    def test_resolves_when_overlap_gone(self):
        user = UserFactory()
        connection, block, session = _overlap(user)
        detect_calendar_conflicts(connection)
        block.start = timezone.now() + timedelta(days=4)
        block.end = block.start + timedelta(hours=1)
        block.save(update_fields=["start", "end", "updated_at"])

        detect_calendar_conflicts(connection)

        conflict = CalendarConflict.objects.get(meeting_request=session)
        assert conflict.status == CalendarConflictStatus.RESOLVED

    def test_resolves_when_session_cancelled(self):
        user = UserFactory()
        connection, _block, session = _overlap(user)
        detect_calendar_conflicts(connection)
        session.status = MeetingRequestStatus.CANCELLED
        session.save(validate=False, update_fields=["status", "updated_at"])

        detect_calendar_conflicts(connection)

        assert (
            CalendarConflict.objects.get(
                meeting_request=session,
            ).status
            == CalendarConflictStatus.RESOLVED
        )

    def test_dismissed_does_not_reopen(self):
        user = UserFactory()
        connection, _block, session = _overlap(user)
        detect_calendar_conflicts(connection)
        conflict = CalendarConflict.objects.get(meeting_request=session)
        conflict.status = CalendarConflictStatus.DISMISSED
        conflict.save(update_fields=["status", "updated_at"])

        detect_calendar_conflicts(connection)

        conflict.refresh_from_db()
        assert conflict.status == CalendarConflictStatus.DISMISSED

    def test_cooldown_before_renotify(self):
        user = UserFactory()
        connection, _block, session = _overlap(user)
        detect_calendar_conflicts(connection)
        conflict = CalendarConflict.objects.get(meeting_request=session)
        conflict.status = CalendarConflictStatus.RESOLVED
        conflict.resolved_at = timezone.now()
        conflict.save(update_fields=["status", "resolved_at", "updated_at"])

        detect_calendar_conflicts(connection)
        assert CalendarConflict.objects.get(pk=conflict.pk).status == "resolved"
        first_count = NotificationEventLog.objects.filter(
            event_type="calendar_conflict",
        ).count()

        conflict.refresh_from_db()
        conflict.resolved_at = timezone.now() - timedelta(days=2)
        conflict.save(update_fields=["resolved_at", "updated_at"])
        detect_calendar_conflicts(connection)

        assert CalendarConflict.objects.get(pk=conflict.pk).status == "open"
        assert (
            NotificationEventLog.objects.filter(
                event_type="calendar_conflict",
            ).count()
            == first_count + 1
        )

    def test_respects_opt_out(self):
        user = UserFactory()
        NotificationPreference.objects.create(
            user=user,
            channel_preferences={
                "calendar_conflict": {"website": False, "email": False},
            },
        )
        connection, _block, _session = _overlap(user)

        detect_calendar_conflicts(connection)

        assert NotificationEventLog.objects.filter(
            event_type="calendar_conflict",
        ).exists()
        assert not Notification.objects.filter(
            recipient=user,
            event_type="calendar_conflict",
        ).exists()

    def test_all_day_excluded(self):
        user = UserFactory()
        connection, _block, _session = _overlap(user, all_day=True)

        detect_calendar_conflicts(connection)

        assert not CalendarConflict.objects.filter(connection=connection).exists()

    def test_group_session_window(self):
        user = UserFactory()
        connection = make_connection(user, provider="google")
        start = timezone.now() + timedelta(hours=24)
        make_block(
            connection,
            start=start,
            end=start + timedelta(hours=2),
        )
        session = make_session_for(
            user,
            start=start,
            duration=60,
            meeting_type=MeetingType.GROUP,
        )

        detect_calendar_conflicts(connection)

        assert CalendarConflict.objects.filter(meeting_request=session).exists()
