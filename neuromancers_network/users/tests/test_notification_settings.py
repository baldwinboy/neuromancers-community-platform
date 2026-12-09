from http import HTTPStatus

import pytest

from neuromancers_network.inbox.models import NotificationPreference
from neuromancers_network.users.settings import NotificationForm
from neuromancers_network.users.settings import profile_for
from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

SETTINGS_URL = "/dashboard/forms/settings.notifications/"


def _form(user, website=None, email=None):
    return NotificationForm(
        {
            "website_event_types": website or [],
            "email_event_types": email or [],
        },
        profile=profile_for(user),
    )


class TestNotificationForm:
    def test_initialises_both_channel_lists(self):
        user = UserFactory()
        NotificationPreference.objects.create(
            user=user,
            channel_preferences={
                "review_created": {"website": True, "email": False},
            },
        )

        form = NotificationForm(profile=profile_for(user))

        assert "review_created" in form["website_event_types"].value()
        assert "review_created" not in form["email_event_types"].value()

    @pytest.mark.parametrize(
        ("website", "email", "expected"),
        [
            ([], [], {"website": False, "email": False}),
            (["review_created"], [], {"website": True, "email": False}),
            ([], ["review_created"], {"website": False, "email": True}),
            (
                ["review_created"],
                ["review_created"],
                {"website": True, "email": True},
            ),
        ],
    )
    def test_save_writes_each_channel_state(self, website, email, expected):
        user = UserFactory()
        form = _form(user, website, email)
        assert form.is_valid(), form.errors

        form.save()

        pref = NotificationPreference.objects.get(user=user)
        assert pref.channel_preferences["review_created"] == expected

    def test_save_preserves_entries_outside_offered_set(self):
        user = UserFactory()
        NotificationPreference.objects.create(
            user=user,
            channel_preferences={
                "retired_event": {"website": True, "email": False},
            },
        )
        form = _form(user, ["review_created"], [])
        assert form.is_valid(), form.errors

        form.save()

        pref = NotificationPreference.objects.get(user=user)
        assert pref.channel_preferences["retired_event"] == {
            "website": True,
            "email": False,
        }

    def test_unknown_event_is_rejected(self):
        form = _form(UserFactory(), ["not_an_event"], [])

        assert not form.is_valid()
        assert "website_event_types" in form.errors


class TestNotificationSettingsEndpoint:
    def test_authenticated_post_saves_map(self, client):
        user = UserFactory()
        client.force_login(user)

        response = client.post(
            SETTINGS_URL,
            {
                "website_event_types": ["review_created"],
                "email_event_types": [],
            },
        )

        assert response.status_code == HTTPStatus.FOUND
        pref = NotificationPreference.objects.get(user=user)
        assert pref.channel_preferences["review_created"] == {
            "website": True,
            "email": False,
        }

    def test_anonymous_get_is_forbidden(self, client):
        assert client.get(SETTINGS_URL).status_code == HTTPStatus.FORBIDDEN

    def test_anonymous_post_is_forbidden(self, client):
        assert client.post(SETTINGS_URL, {}).status_code == HTTPStatus.FORBIDDEN
