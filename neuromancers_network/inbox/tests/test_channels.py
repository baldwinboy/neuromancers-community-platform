import pytest

from neuromancers_network.core.models import NotificationSettings
from neuromancers_network.inbox.bridges import recipients_from_payload
from neuromancers_network.inbox.events import emit
from neuromancers_network.inbox.models import Notification
from neuromancers_network.inbox.models import NotificationPreference
from neuromancers_network.inbox.services import NotificationChannel
from neuromancers_network.inbox.services import channels_for
from neuromancers_network.inbox.services import should_notify
from neuromancers_network.users import settings as settings_module
from neuromancers_network.users.settings import NotificationForm
from neuromancers_network.users.settings import profile_for
from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def _clear_notifications():
    Notification.objects.all().delete()


def _source(user, event_type="review_created"):
    return {
        "payload": {"recipient_user_ids": [user.pk]},
        "event_type": event_type,
    }


def _assert_feed_row(user, event_type="review_created"):
    assert Notification.objects.filter(
        recipient=user,
        event_type=event_type,
    ).exists()


def _assert_no_feed_row(user, event_type="review_created"):
    assert not Notification.objects.filter(
        recipient=user,
        event_type=event_type,
    ).exists()


def _assert_email(user, source):
    assert user in recipients_from_payload(source)


def _assert_no_email(user, source):
    assert user not in recipients_from_payload(source)


class TestChannelPolicy:
    def test_website_only(self):
        user = UserFactory()
        NotificationPreference.objects.create(
            user=user,
            channel_preferences={
                "review_created": {"website": True, "email": False},
            },
        )

        assert channels_for(user, "review_created") == {
            NotificationChannel.WEBSITE,
        }
        assert should_notify(user, "review_created")
        assert not should_notify(
            user,
            "review_created",
            NotificationChannel.EMAIL,
        )

    def test_email_only(self):
        user = UserFactory()
        NotificationPreference.objects.create(
            user=user,
            channel_preferences={
                "review_created": {"website": False, "email": True},
            },
        )

        assert channels_for(user, "review_created") == {NotificationChannel.EMAIL}
        assert not should_notify(user, "review_created")
        assert should_notify(
            user,
            "review_created",
            NotificationChannel.EMAIL,
        )

    def test_both_off(self):
        user = UserFactory()
        NotificationPreference.objects.create(
            user=user,
            channel_preferences={
                "review_created": {"website": False, "email": False},
            },
        )

        assert channels_for(user, "review_created") == set()

    def test_transactional_override(self):
        user = UserFactory()
        NotificationPreference.objects.create(
            user=user,
            channel_preferences={
                "account_created": {"website": False, "email": False},
            },
        )

        assert channels_for(user, "account_created") == {
            NotificationChannel.WEBSITE,
            NotificationChannel.EMAIL,
        }

    def test_explicit_entry_overrides_default_disabled(self):
        settings_obj = NotificationSettings.load()
        settings_obj.default_disabled_event_types = ["review_created"]
        settings_obj.save()
        user = UserFactory()
        NotificationPreference.objects.create(
            user=user,
            channel_preferences={
                "review_created": {"website": True, "email": False},
            },
        )

        assert channels_for(user, "review_created") == {
            NotificationChannel.WEBSITE,
        }

    def test_default_disabled_applies_without_explicit_entry(self):
        settings_obj = NotificationSettings.load()
        settings_obj.default_disabled_event_types = ["review_created"]
        settings_obj.save()
        user = UserFactory()

        assert channels_for(user, "review_created") == set()

    def test_malformed_entry_falls_back_to_defaults(self):
        user = UserFactory()
        NotificationPreference.objects.create(
            user=user,
            channel_preferences={
                "review_created": {"website": "yes", "email": False},
            },
        )

        assert channels_for(user, "review_created") == {
            NotificationChannel.WEBSITE,
            NotificationChannel.EMAIL,
        }


class TestDeliveryGating:
    def test_website_only_creates_row_but_no_email(self):
        user = UserFactory()
        NotificationPreference.objects.create(
            user=user,
            channel_preferences={
                "review_created": {"website": True, "email": False},
            },
        )
        _clear_notifications()

        emit("review_created", payload={"recipient_user_ids": [user.pk]})

        _assert_feed_row(user)
        _assert_no_email(user, _source(user))

    def test_email_only_sends_email_but_no_row(self):
        user = UserFactory()
        NotificationPreference.objects.create(
            user=user,
            channel_preferences={
                "review_created": {"website": False, "email": True},
            },
        )
        _clear_notifications()

        emit("review_created", payload={"recipient_user_ids": [user.pk]})

        _assert_no_feed_row(user)
        _assert_email(user, _source(user))

    def test_both_off_sends_neither(self):
        user = UserFactory()
        NotificationPreference.objects.create(
            user=user,
            channel_preferences={
                "review_created": {"website": False, "email": False},
            },
        )
        _clear_notifications()

        emit("review_created", payload={"recipient_user_ids": [user.pk]})

        _assert_no_feed_row(user)
        _assert_no_email(user, _source(user))

    def test_transactional_ignores_both_off(self):
        user = UserFactory()
        NotificationPreference.objects.create(
            user=user,
            channel_preferences={
                "account_created": {"website": False, "email": False},
            },
        )
        _clear_notifications()

        emit("account_created", payload={"recipient_user_ids": [user.pk]})

        _assert_feed_row(user, "account_created")
        _assert_email(user, _source(user, "account_created"))


class TestFormPolicySnapshot:
    def test_form_loads_policy_once(self, monkeypatch):
        user = UserFactory()
        calls = []

        original = settings_module.notification_policy

        def counting_policy():
            calls.append(True)
            return original()

        monkeypatch.setattr(settings_module, "notification_policy", counting_policy)

        form = NotificationForm(profile=profile_for(user))

        assert list(form.fields) == ["website_event_types", "email_event_types"]
        assert len(calls) == 1
