"""Scheduled and on-demand calendar sync."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

import pytest
from django.utils import timezone

from neuromancers_network.core.calendar_sync.providers.base import BusyWindow
from neuromancers_network.core.calendar_sync.providers.base import ProviderAuthError
from neuromancers_network.core.calendar_sync.providers.base import ProviderError
from neuromancers_network.core.calendar_sync.providers.base import (
    ProviderTransientError,
)
from neuromancers_network.core.calendar_sync.services import prune_calendar_data
from neuromancers_network.core.calendar_sync.services import sync_connection
from neuromancers_network.core.calendar_sync.services import sync_due_connections
from neuromancers_network.core.models import CalendarBusyBlock
from neuromancers_network.core.models import CalendarConflict
from neuromancers_network.core.models import CalendarConflictStatus
from neuromancers_network.core.models import IntegrationSettings
from neuromancers_network.core.tasks import sync_calendar_connection
from neuromancers_network.core.tests.calendar_factories import make_block
from neuromancers_network.core.tests.calendar_factories import make_connection
from neuromancers_network.core.tests.calendar_factories import make_session_for
from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

OLD_REFRESH_TOKEN = "old-refresh"  # noqa: S105
NEW_ACCESS_TOKEN = "new-access"  # noqa: S105
NEW_REFRESH_TOKEN = "new-refresh"  # noqa: S105
MAX_ERROR_LENGTH = 255


@pytest.fixture
def enabled():
    settings_obj = IntegrationSettings.load()
    settings_obj.calendar_sync_enabled = True
    settings_obj.save()
    return settings_obj


def _window(*, hours=1, event_id="evt-1", all_day=False):
    start = timezone.now() + timedelta(hours=24)
    return BusyWindow(
        provider_event_id=event_id,
        start=start,
        end=start + timedelta(hours=hours),
        is_all_day=all_day,
        availability="busy",
    )


class TestSyncConnection:
    def test_replaces_window_blocks(self, enabled):
        user = UserFactory()
        connection = make_connection(user)
        old = make_block(
            connection,
            start=timezone.now() + timedelta(hours=1),
            end=timezone.now() + timedelta(hours=2),
            event_id="old",
        )
        window = _window(event_id="new")

        with patch(
            "neuromancers_network.core.calendar_sync.providers.google.fetch_busy_blocks",
            return_value=[window],
        ):
            sync_connection(connection.pk)

        assert not CalendarBusyBlock.objects.filter(pk=old.pk).exists()
        assert CalendarBusyBlock.objects.filter(provider_event_id="new").exists()

    def test_idempotent(self, enabled):
        user = UserFactory()
        connection = make_connection(user)
        window = _window()

        with patch(
            "neuromancers_network.core.calendar_sync.providers.google.fetch_busy_blocks",
            return_value=[window],
        ):
            sync_connection(connection.pk)
            sync_connection(connection.pk)

        assert CalendarBusyBlock.objects.filter(connection=connection).count() == 1

    def test_refreshes_token_when_expiring(self, enabled):
        user = UserFactory()
        connection = make_connection(
            user,
            refresh_token=OLD_REFRESH_TOKEN,
            token_expires_at=timezone.now() + timedelta(minutes=1),
        )

        with (
            patch(
                "neuromancers_network.core.calendar_sync.providers.google.refresh",
                return_value=type(
                    "Tokens",
                    (),
                    {
                        "access_token": NEW_ACCESS_TOKEN,
                        "refresh_token": NEW_REFRESH_TOKEN,
                        "expires_at": timezone.now() + timedelta(hours=1),
                    },
                )(),
            ),
            patch(
                "neuromancers_network.core.calendar_sync.providers.google.fetch_busy_blocks",
                return_value=[],
            ),
        ):
            sync_connection(connection.pk)

        connection.refresh_from_db()
        assert connection.access_token == NEW_ACCESS_TOKEN
        assert connection.refresh_token == NEW_REFRESH_TOKEN

    def test_auth_error_sets_needs_reauth(self, enabled):
        user = UserFactory()
        connection = make_connection(user)

        with patch(
            "neuromancers_network.core.calendar_sync.providers.google.fetch_busy_blocks",
            side_effect=ProviderAuthError("reconnect"),
        ):
            sync_calendar_connection.run(connection.pk)

        connection.refresh_from_db()
        assert connection.status == "needs_reauth"

    def test_transient_error_retries(self, enabled):
        user = UserFactory()
        connection = make_connection(user)

        with (
            patch(
                "neuromancers_network.core.calendar_sync.services.sync_connection",
                side_effect=ProviderTransientError("slow down"),
            ),
            pytest.raises(ProviderTransientError),
        ):
            sync_calendar_connection.run(connection.pk)

    def test_other_error_is_truncated(self, enabled):
        user = UserFactory()
        connection = make_connection(user)

        with patch(
            "neuromancers_network.core.calendar_sync.providers.google.fetch_busy_blocks",
            side_effect=ProviderError("bad response"),
        ):
            sync_calendar_connection.run(connection.pk)

        connection.refresh_from_db()
        assert connection.status == "error"
        assert len(connection.last_error) <= MAX_ERROR_LENGTH


class TestDueConnections:
    def test_dispatches_due_connections(self, enabled):
        user = UserFactory()
        connection = make_connection(user)
        with patch(
            "neuromancers_network.core.tasks.sync_calendar_connection.delay",
        ) as delay:
            count = sync_due_connections()

        assert count == 1
        delay.assert_called_once_with(connection.pk)

    def test_disabled_sync_queues_nothing(self):
        user = UserFactory()
        make_connection(user)
        with patch(
            "neuromancers_network.core.tasks.sync_calendar_connection.delay",
        ) as delay:
            count = sync_due_connections()

        assert count == 0
        delay.assert_not_called()


class TestPrune:
    def test_prunes_old_blocks_and_resolved_conflicts(self, enabled):
        user = UserFactory()
        connection = make_connection(user)
        old_block = make_block(
            connection,
            start=timezone.now() - timedelta(days=40),
            end=timezone.now() - timedelta(days=40) + timedelta(hours=1),
        )
        session = make_session_for(user)
        old_conflict = CalendarConflict.objects.create(
            user=user,
            meeting_request=session,
            connection=connection,
            busy_block=old_block,
            overlap_start=old_block.start,
            overlap_end=old_block.end,
            status=CalendarConflictStatus.RESOLVED,
            resolved_at=timezone.now() - timedelta(days=40),
        )

        prune_calendar_data()

        assert not CalendarBusyBlock.objects.filter(pk=old_block.pk).exists()
        assert not CalendarConflict.objects.filter(pk=old_conflict.pk).exists()
