"""Google and Microsoft OAuth connect/disconnect."""

from __future__ import annotations

from http import HTTPStatus
from unittest.mock import patch
from urllib.parse import parse_qs
from urllib.parse import urlsplit

import pytest
from django.core.cache import cache
from django.test import Client
from django.urls import reverse

from neuromancers_network.core.calendar_sync.providers.base import TokenBundle
from neuromancers_network.core.models import AccountAuditLog
from neuromancers_network.core.models import CalendarConnection
from neuromancers_network.core.models import IntegrationSettings
from neuromancers_network.core.tests.calendar_factories import make_connection
from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

ACCESS_TOKEN = "access-token"  # noqa: S105
REFRESH_TOKEN = "refresh-token"  # noqa: S105
NEW_ACCESS_TOKEN = "new-access"  # noqa: S105
NEW_REFRESH_TOKEN = "new-refresh"  # noqa: S105


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    cache.clear()


def _configure(*, microsoft=False, **kwargs):
    settings_obj = IntegrationSettings.load()
    settings_obj.calendar_sync_enabled = True
    if microsoft:
        settings_obj.microsoft_client_id = "microsoft-client"
        settings_obj.microsoft_client_secret = "microsoft-secret"  # noqa: S105
    else:
        settings_obj.google_client_id = "google-client"
        settings_obj.google_client_secret = "google-secret"  # noqa: S105
    for field, value in kwargs.items():
        setattr(settings_obj, field, value)
    settings_obj.save()
    return settings_obj


def _state_from(response) -> str:
    query = parse_qs(urlsplit(response["Location"]).query)
    return query["state"][0]


class TestOAuthConnect:
    def test_login_required(self, client):
        response = client.get(reverse("calendar_connect_google"))

        assert response.status_code == HTTPStatus.FOUND
        assert "login" in response["Location"]

    def test_sync_disabled_refused(self, client):
        user = UserFactory()
        client.force_login(user)

        response = client.get(reverse("calendar_connect_google"))

        assert response.status_code == HTTPStatus.FOUND
        assert response["Location"] == reverse("calendar_management")

    def test_missing_credentials_refused(self, client):
        user = UserFactory()
        client.force_login(user)
        settings_obj = IntegrationSettings.load()
        settings_obj.calendar_sync_enabled = True
        settings_obj.save()

        response = client.get(reverse("calendar_connect_google"))

        assert response.status_code == HTTPStatus.FOUND
        assert response["Location"] == reverse("calendar_management")

    def test_google_authorization_url_has_state_and_pkce(self, client):
        _configure()
        user = UserFactory()
        client.force_login(user)

        response = client.get(reverse("calendar_connect_google"))

        query = parse_qs(urlsplit(response["Location"]).query)
        assert response.status_code == HTTPStatus.FOUND
        assert query["state"]
        assert query["code_challenge_method"] == ["S256"]
        assert query["code_challenge"]
        assert query["access_type"] == ["offline"]
        assert query["prompt"] == ["consent"]
        assert "calendar.events.readonly" in query["scope"][0]

    def test_microsoft_authorization_url_uses_tenant(self, client):
        _configure(microsoft=True, microsoft_tenant="example-tenant")
        user = UserFactory()
        client.force_login(user)

        response = client.get(reverse("calendar_connect_microsoft"))

        assert "example-tenant" in response["Location"]


class TestOAuthCallback:
    def test_callback_success_stores_tokens_and_queues_sync(
        self,
        client,
        django_capture_on_commit_callbacks,
    ):
        _configure()
        user = UserFactory()
        client.force_login(user)
        start = client.get(reverse("calendar_connect_google"))
        state = _state_from(start)
        tokens = TokenBundle(
            access_token=ACCESS_TOKEN,
            refresh_token=REFRESH_TOKEN,
            expires_at=None,
        )

        with (
            patch(
                "neuromancers_network.core.calendar_sync.providers.google.exchange_code",
                return_value=tokens,
            ),
            patch(
                "neuromancers_network.core.calendar_sync.providers.google.fetch_account_email",
                return_value="member@example.test",
            ),
            patch(
                "neuromancers_network.core.tasks.sync_calendar_connection.delay",
            ) as delay,
            django_capture_on_commit_callbacks(execute=True),
        ):
            response = client.get(
                reverse("calendar_connect_google_callback"),
                {"code": "code", "state": state},
            )

        assert response.status_code == HTTPStatus.FOUND
        connection = CalendarConnection.objects.get(user=user, provider="google")
        assert connection.account_email == "member@example.test"
        assert connection.access_token == ACCESS_TOKEN
        assert connection.refresh_token == REFRESH_TOKEN
        assert AccountAuditLog.objects.filter(
            action="calendar.connection.connect",
        ).exists()
        delay.assert_called_once_with(connection.pk)

    def test_reused_state_rejected(self, client):
        _configure()
        user = UserFactory()
        client.force_login(user)
        start = client.get(reverse("calendar_connect_google"))
        state = _state_from(start)
        tokens = TokenBundle(ACCESS_TOKEN, REFRESH_TOKEN, None)

        with (
            patch(
                "neuromancers_network.core.calendar_sync.providers.google.exchange_code",
                return_value=tokens,
            ),
            patch(
                "neuromancers_network.core.calendar_sync.providers.google.fetch_account_email",
                return_value="member@example.test",
            ),
            patch(
                "neuromancers_network.core.tasks.sync_calendar_connection.delay",
            ),
        ):
            client.get(
                reverse("calendar_connect_google_callback"),
                {"code": "code", "state": state},
            )
            response = client.get(
                reverse("calendar_connect_google_callback"),
                {"code": "code", "state": state},
            )

        assert response.status_code == HTTPStatus.BAD_REQUEST

    def test_expired_state_rejected(self, client):
        _configure()
        user = UserFactory()
        client.force_login(user)

        response = client.get(
            reverse("calendar_connect_google_callback"),
            {"code": "code", "state": "unknown"},
        )

        assert response.status_code == HTTPStatus.BAD_REQUEST

    def test_denied_consent_redirects_without_connection(self, client):
        _configure()
        user = UserFactory()
        client.force_login(user)
        start = client.get(reverse("calendar_connect_google"))
        state = _state_from(start)

        response = client.get(
            reverse("calendar_connect_google_callback"),
            {"error": "access_denied", "state": state},
        )

        assert response.status_code == HTTPStatus.FOUND
        assert not CalendarConnection.objects.filter(user=user).exists()

    def test_reconnect_replaces_connection(self, client):
        _configure()
        user = UserFactory()
        make_connection(user, provider="google")
        client.force_login(user)
        start = client.get(reverse("calendar_connect_google"))
        state = _state_from(start)
        tokens = TokenBundle(NEW_ACCESS_TOKEN, NEW_REFRESH_TOKEN, None)

        with (
            patch(
                "neuromancers_network.core.calendar_sync.providers.google.exchange_code",
                return_value=tokens,
            ),
            patch(
                "neuromancers_network.core.calendar_sync.providers.google.fetch_account_email",
                return_value="member@example.test",
            ),
            patch(
                "neuromancers_network.core.tasks.sync_calendar_connection.delay",
            ),
        ):
            client.get(
                reverse("calendar_connect_google_callback"),
                {"code": "code", "state": state},
            )

        assert (
            CalendarConnection.objects.filter(
                user=user,
                provider="google",
            ).count()
            == 1
        )
        connection = CalendarConnection.objects.get(user=user, provider="google")
        assert connection.access_token == NEW_ACCESS_TOKEN


class TestDisconnect:
    def test_owner_only(self, client):
        owner = UserFactory()
        other = UserFactory()
        connection = make_connection(owner, provider="google")
        client.force_login(other)

        response = client.post(
            reverse("calendar_disconnect", args=["google"]),
        )

        assert response.status_code == HTTPStatus.FOUND
        assert CalendarConnection.objects.filter(pk=connection.pk).exists()

    def test_csrf_enforced(self):
        user = UserFactory()
        make_connection(user, provider="google")
        client = Client(enforce_csrf_checks=True)
        client.force_login(user)

        response = client.post(reverse("calendar_disconnect", args=["google"]))

        assert response.status_code == HTTPStatus.FORBIDDEN

    def test_remote_revoke_failure_still_deletes(self, client):
        user = UserFactory()
        connection = make_connection(user, provider="google")
        client.force_login(user)

        with patch(
            "neuromancers_network.core.calendar_sync.providers.google.revoke",
            side_effect=RuntimeError("provider down"),
        ):
            response = client.post(reverse("calendar_disconnect", args=["google"]))

        assert response.status_code == HTTPStatus.FOUND
        assert not CalendarConnection.objects.filter(pk=connection.pk).exists()
