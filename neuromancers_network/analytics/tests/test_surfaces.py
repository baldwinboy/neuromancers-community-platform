from __future__ import annotations

from http import HTTPStatus

import pytest
from django.urls import reverse

from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

PLATFORM_URL = "/api/analytics/platform"
ME_URL = "/api/analytics/me"


class TestDashboard:
    def test_staff_can_open(self, client):
        client.force_login(UserFactory(is_superuser=True))

        response = client.get(reverse("analytics_dashboard"))

        assert response.status_code == HTTPStatus.OK
        assert "Analytics" in response.content.decode()

    def test_member_cannot_open(self, client):
        client.force_login(UserFactory())

        response = client.get(reverse("analytics_dashboard"))

        assert response.status_code in (HTTPStatus.FOUND, HTTPStatus.FORBIDDEN)


class TestAnalyticsAPI:
    def test_platform_requires_staff(self, client):
        client.force_login(UserFactory())

        assert client.get(PLATFORM_URL).status_code == HTTPStatus.FORBIDDEN

    def test_anonymous_is_unauthorized(self, client):
        assert client.get(PLATFORM_URL).status_code == HTTPStatus.UNAUTHORIZED

    def test_staff_reads_platform_metrics(self, client):
        client.force_login(UserFactory(is_staff=True))

        response = client.get(f"{PLATFORM_URL}?period=this_month")

        assert response.status_code == HTTPStatus.OK
        body = response.json()
        assert "gbv" in body
        assert "subscription_revenue" in body

    def test_member_reads_self_scope(self, client):
        client.force_login(UserFactory())

        response = client.get(ME_URL)

        assert response.status_code == HTTPStatus.OK
        assert "spend" in response.json()

    def test_invalid_period_is_400(self, client):
        client.force_login(UserFactory(is_staff=True))

        response = client.get(f"{PLATFORM_URL}?period=fortnight")

        assert response.status_code == HTTPStatus.BAD_REQUEST
