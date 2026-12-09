"""Calendar model constraints and encrypted storage."""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.db import IntegrityError
from django.db import connection as db_connection
from django.db import transaction
from django.utils import timezone

from neuromancers_network.core.models import CalendarConflict
from neuromancers_network.core.models import IntegrationSettings
from neuromancers_network.core.tests.calendar_factories import make_block
from neuromancers_network.core.tests.calendar_factories import make_connection
from neuromancers_network.core.tests.calendar_factories import make_session_for
from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

SECRET = "calendar-secret-value"  # noqa: S105
DEFAULT_SYNC_INTERVAL_MINUTES = 60
DEFAULT_HORIZON_DAYS = 30


class TestEncryptedCalendarFields:
    def test_tokens_and_public_url_are_ciphertext_at_rest(self):
        user = UserFactory()
        connection = make_connection(
            user,
            provider="apple",
            access_token=SECRET,
            refresh_token=SECRET,
            public_feed_url="https://calendar.example.test/private.ics",
        )

        with db_connection.cursor() as cursor:
            cursor.execute(
                "SELECT access_token, refresh_token, public_feed_url "
                "FROM core_calendarconnection WHERE id = %s",
                [connection.pk],
            )
            raw = cursor.fetchone()

        assert all(value.startswith("enc:v1:") for value in raw)
        assert SECRET not in " ".join(raw)
        connection.refresh_from_db()
        assert connection.access_token == SECRET
        assert connection.masked_public_url == "https://calendar.example.test/…"


class TestCalendarConstraints:
    def test_one_connection_per_user_provider(self):
        user = UserFactory()
        make_connection(user, provider="google")

        with pytest.raises(IntegrityError), transaction.atomic():
            make_connection(user, provider="google")

    def test_busy_block_unique_key(self):
        user = UserFactory()
        connection = make_connection(user)
        start = timezone.now()
        end = start + timedelta(hours=1)
        make_block(connection, start=start, end=end)

        with pytest.raises(IntegrityError), transaction.atomic():
            make_block(connection, start=start, end=end)

    def test_conflict_unique_key(self):
        user = UserFactory()
        connection = make_connection(user)
        session = make_session_for(user)
        block = make_block(
            connection,
            start=timezone.now() + timedelta(hours=1),
            end=timezone.now() + timedelta(hours=2),
        )
        CalendarConflict.objects.create(
            user=user,
            meeting_request=session,
            connection=connection,
            busy_block=block,
            overlap_start=block.start,
            overlap_end=block.end,
        )

        with pytest.raises(IntegrityError), transaction.atomic():
            CalendarConflict.objects.create(
                user=user,
                meeting_request=session,
                connection=connection,
                busy_block=block,
                overlap_start=block.start,
                overlap_end=block.end,
            )


class TestIntegrationSettings:
    def test_defaults_are_bounded_and_sync_is_off(self):
        settings_obj = IntegrationSettings.load()

        assert settings_obj.calendar_sync_enabled is False
        assert (
            settings_obj.calendar_sync_interval_minutes == DEFAULT_SYNC_INTERVAL_MINUTES
        )
        assert settings_obj.calendar_conflict_horizon_days == DEFAULT_HORIZON_DAYS
        assert settings_obj.microsoft_tenant == "common"
