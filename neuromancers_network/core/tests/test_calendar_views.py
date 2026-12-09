"""Calendar management page, feed downloads and connection controls."""

from __future__ import annotations

from datetime import timedelta
from http import HTTPStatus
from unittest.mock import patch

import pytest
from django.core.cache import cache
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from neuromancers_network.core.models import CalendarConflict
from neuromancers_network.core.models import CalendarFeedToken
from neuromancers_network.core.models import CalendarProvider
from neuromancers_network.core.models import IntegrationSettings
from neuromancers_network.core.seeds.pages import seed_pages
from neuromancers_network.core.seeds.themes import seed_themes
from neuromancers_network.core.tests.calendar_factories import make_block
from neuromancers_network.core.tests.calendar_factories import make_connection
from neuromancers_network.core.tests.calendar_factories import make_session_for
from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def seeded(db):
    seed_themes()
    seed_pages()


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    cache.clear()


def _enable_sync():
    settings_obj = IntegrationSettings.load()
    settings_obj.calendar_sync_enabled = True
    settings_obj.save()
    return settings_obj


class TestManagementPage:
    def test_login_required(self, client):
        response = client.get(reverse("calendar_management"))

        assert response.status_code == HTTPStatus.FOUND
        assert "login" in response["Location"]

    def test_active_feed_url_and_download_link(self, client, seeded):
        user = UserFactory()
        token = CalendarFeedToken.objects.create(user=user)
        client.force_login(user)

        response = client.get(reverse("calendar_management"))

        content = response.content.decode()
        assert response.status_code == HTTPStatus.OK
        assert f"/calendar/{token.token}.ics" in content
        assert "?download=1" in content
        assert "webcal://" in content

    def test_inactive_state(self, client, seeded):
        user = UserFactory()
        client.force_login(user)

        response = client.get(reverse("calendar_management"))

        assert "Your feed is off" in response.content.decode()

    def test_unconfigured_oauth_disabled(self, client, seeded):
        user = UserFactory()
        client.force_login(user)

        response = client.get(reverse("calendar_management"))

        assert "Not configured by an administrator" in response.content.decode()


class TestTokenConfirmation:
    def test_rotate_requires_confirmation(self, client, seeded):
        user = UserFactory()
        token = CalendarFeedToken.objects.create(user=user)
        previous = token.token
        client.force_login(user)

        response = client.post(reverse("calendar_token_rotate"))

        token.refresh_from_db()
        assert response.status_code == HTTPStatus.OK
        assert token.token == previous

    def test_rotate_confirm_executes(self, client, seeded):
        user = UserFactory()
        token = CalendarFeedToken.objects.create(user=user)
        previous = token.token
        client.force_login(user)

        response = client.post(reverse("calendar_token_rotate"), {"confirm": "1"})

        token.refresh_from_db()
        assert response.status_code == HTTPStatus.FOUND
        assert token.token != previous

    def test_revoke_confirm_executes(self, client, seeded):
        user = UserFactory()
        token = CalendarFeedToken.objects.create(user=user)
        client.force_login(user)

        client.post(reverse("calendar_token_revoke"), {"confirm": "1"})

        token.refresh_from_db()
        assert token.is_active is False

    def test_csrf_enforced(self, seeded):
        user = UserFactory()
        CalendarFeedToken.objects.create(user=user)
        client = Client(enforce_csrf_checks=True)
        client.force_login(user)

        response = client.post(reverse("calendar_token_rotate"), {"confirm": "1"})

        assert response.status_code == HTTPStatus.FORBIDDEN


class TestSyncNow:
    def test_owner_only(self, client, seeded):
        owner = UserFactory()
        other = UserFactory()
        connection = make_connection(
            owner,
            provider=CalendarProvider.GOOGLE,
        )
        client.force_login(other)

        response = client.post(
            reverse("calendar_connection_sync", args=[connection.pk]),
        )

        assert response.status_code == HTTPStatus.NOT_FOUND

    def test_enqueues_task(self, client, seeded):
        _enable_sync()
        user = UserFactory()
        connection = make_connection(user, provider=CalendarProvider.GOOGLE)
        client.force_login(user)

        with patch(
            "neuromancers_network.core.tasks.sync_calendar_connection.delay",
        ) as delay:
            response = client.post(
                reverse("calendar_connection_sync", args=[connection.pk]),
            )

        assert response.status_code == HTTPStatus.FOUND
        delay.assert_called_once_with(connection.pk)

    def test_rate_limited(self, client, seeded):
        _enable_sync()
        user = UserFactory()
        connection = make_connection(user, provider=CalendarProvider.GOOGLE)
        client.force_login(user)

        with patch(
            "neuromancers_network.core.tasks.sync_calendar_connection.delay",
        ) as delay:
            client.post(reverse("calendar_connection_sync", args=[connection.pk]))
            client.post(reverse("calendar_connection_sync", args=[connection.pk]))

        delay.assert_called_once()


class TestConflictDismiss:
    def test_owner_can_dismiss(self, client, seeded):
        user = UserFactory()
        connection = make_connection(user)
        session = make_session_for(user)
        block = make_block(
            connection,
            start=timezone.now() + timedelta(hours=23),
            end=timezone.now() + timedelta(hours=25),
        )
        conflict = CalendarConflict.objects.create(
            user=user,
            meeting_request=session,
            connection=connection,
            busy_block=block,
            overlap_start=block.start,
            overlap_end=block.end,
        )
        client.force_login(user)

        response = client.post(
            reverse("calendar_conflict_dismiss", args=[conflict.pk]),
        )

        conflict.refresh_from_db()
        assert response.status_code == HTTPStatus.FOUND
        assert conflict.status == "dismissed"

    def test_other_user_cannot_dismiss(self, client, seeded):
        owner = UserFactory()
        other = UserFactory()
        connection = make_connection(owner)
        session = make_session_for(owner)
        block = make_block(
            connection,
            start=timezone.now() + timedelta(hours=23),
            end=timezone.now() + timedelta(hours=25),
        )
        conflict = CalendarConflict.objects.create(
            user=owner,
            meeting_request=session,
            connection=connection,
            busy_block=block,
            overlap_start=block.start,
            overlap_end=block.end,
        )
        client.force_login(other)

        response = client.post(
            reverse("calendar_conflict_dismiss", args=[conflict.pk]),
        )

        assert response.status_code == HTTPStatus.NOT_FOUND
        assert CalendarConflict.objects.filter(pk=conflict.pk).exists()
