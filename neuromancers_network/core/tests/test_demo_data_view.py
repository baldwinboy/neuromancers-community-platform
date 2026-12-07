from __future__ import annotations

from http import HTTPStatus

import pytest
from django.urls import reverse

from neuromancers_network.core.demo_data import demo_data_status
from neuromancers_network.core.forms import DemoSeedForm
from neuromancers_network.core.models import StripeSettings
from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db
DEMO_PASSWORD = "demo-pass-123"  # noqa: S105


def _configure_test_stripe():
    config = StripeSettings.load()
    config.publishable_key = "pk_test_demo"
    config.secret_key = "sk_test_demo"  # noqa: S105
    config.save()


def _valid_form_data(**overrides):
    data = {
        "email_base": "example@mail.com",
        "password": DEMO_PASSWORD,
        "peer_count": "2",
        "seeker_count": "2",
        "meetings_per_peer": "3",
        "confirm": "on",
    }
    data.update(overrides)
    return data


def _login_superuser(client):
    client.force_login(UserFactory(is_superuser=True))


def test_view_renders_count_fields(client):
    _login_superuser(client)

    response = client.get(reverse("demo_data"))

    assert response.status_code == HTTPStatus.OK
    form = response.context["seed_form"]
    expected_initials = {"peer_count": 2, "seeker_count": 2, "meetings_per_peer": 3}
    initials = {name: form.fields[name].initial for name in expected_initials}
    assert initials == expected_initials
    content = response.content.decode()
    for name in expected_initials:
        assert f'name="{name}"' in content


def test_seed_posts_custom_counts(client):
    expected_users = 3
    expected_peers = 2
    expected_seekers = 1
    expected_meetings = 6
    expected_bookings = 6

    _configure_test_stripe()
    _login_superuser(client)
    data = _valid_form_data(seeker_count="1")
    data["action"] = "seed"

    response = client.post(reverse("demo_data"), data)

    assert response.status_code == HTTPStatus.OK
    assert "Demo data seeded" in response.content.decode()
    status = demo_data_status()
    assert status["users"] == expected_users
    assert status["peers"] == expected_peers
    assert status["seekers"] == expected_seekers
    assert status["meetings"] == expected_meetings
    assert status["bookings"] == expected_bookings


def test_invalid_peer_count_rerenders_with_error(client):
    _login_superuser(client)
    data = _valid_form_data(peer_count="1000")
    data["action"] = "seed"

    response = client.post(reverse("demo_data"), data)

    assert response.status_code == HTTPStatus.OK
    form = response.context["seed_form"]
    assert form.errors["peer_count"]
    assert form["peer_count"].value() == "1000"
    assert demo_data_status()["users"] == 0


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("peer_count", "-1"),
        ("peer_count", "1000"),
        ("seeker_count", "-1"),
        ("seeker_count", "1000"),
        ("meetings_per_peer", "-1"),
        ("meetings_per_peer", "1000"),
    ],
)
def test_form_rejects_out_of_range_counts(field, value):
    form = DemoSeedForm(_valid_form_data(**{field: value}))

    assert not form.is_valid()
    assert field in form.errors


def test_form_rejects_paused_peer_with_zero_peers():
    form = DemoSeedForm(_valid_form_data(peer_count="0", include_paused_peer="on"))

    assert not form.is_valid()
    assert "include_paused_peer" in form.errors
