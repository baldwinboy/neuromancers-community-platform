import importlib

import pytest

from neuromancers_network.inbox.forms import NotificationPreferenceAdminForm
from neuromancers_network.inbox.models import NotificationPreference
from neuromancers_network.inbox.wagtail_hooks import NotificationPreferenceViewSet
from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

MIGRATION = importlib.import_module(
    "neuromancers_network.inbox.migrations.0003_notificationpreference_channels",
)


class TestExplicitChannels:
    def test_returns_mapping_for_real_booleans(self):
        pref = NotificationPreference(
            channel_preferences={
                "review_created": {"website": True, "email": False},
            },
        )

        assert pref.explicit_channels("review_created") == {
            "website": True,
            "email": False,
        }

    def test_returns_none_for_unknown_event(self):
        pref = NotificationPreference(
            channel_preferences={
                "not_an_event": {"website": True, "email": True},
            },
        )

        assert pref.explicit_channels("not_an_event") is None

    @pytest.mark.parametrize(
        "entry",
        [
            None,
            "off",
            {"website": True},
            {"website": "yes", "email": True},
            {"website": 1, "email": 0},
        ],
    )
    def test_returns_none_for_malformed_entry(self, entry):
        pref = NotificationPreference(
            channel_preferences={"review_created": entry},
        )

        assert pref.explicit_channels("review_created") is None

    def test_returns_none_for_non_dict_map(self):
        pref = NotificationPreference(channel_preferences=["review_created"])

        assert pref.explicit_channels("review_created") is None


class TestChannelPreferencesDisplay:
    def test_summarises_each_valid_state(self):
        pref = NotificationPreference(
            channel_preferences={
                "review_created": {"website": False, "email": False},
                "review_published": {"website": False, "email": False},
                "review_hidden": {"website": False, "email": False},
                "booking_requested": {"website": True, "email": False},
                "booking_approved": {"website": True, "email": False},
                "booking_rejected": {"website": False, "email": True},
                "booking_completed": {"website": True, "email": True},
                "not_an_event": {"website": True, "email": True},
                "booking_paid": {"website": "no", "email": False},
            },
        )

        assert pref.channel_preferences_display == (
            "3 off, 2 website only, 1 email only, 1 website and email"
        )

    def test_empty_map_uses_dash(self):
        pref = NotificationPreference(channel_preferences={})

        assert pref.channel_preferences_display == "—"


class TestMigrationHelpers:
    def test_merge_disabled_copies_each_event_to_both_off(self):
        merged = MIGRATION.merge_disabled(
            ["review_created", "review_created", "booking_approved"],
            {"review_published": {"website": True, "email": False}},
        )

        assert merged["review_created"] == {"website": False, "email": False}
        assert merged["booking_approved"] == {"website": False, "email": False}
        assert merged["review_published"] == {"website": True, "email": False}

    def test_merge_disabled_tolerates_non_list(self):
        assert MIGRATION.merge_disabled(None, None) == {}

    def test_reverse_keeps_only_both_off_entries(self):
        disabled = MIGRATION.disabled_from_channels(
            {
                "review_created": {"website": False, "email": False},
                "review_published": {"website": True, "email": False},
                "review_hidden": {"website": False, "email": True},
                "booking_paid": "malformed",
            },
        )

        assert disabled == ["review_created"]


class TestNotificationPreferenceAdminForm:
    def test_initialises_both_channel_lists(self):
        pref = NotificationPreference.objects.create(
            user=UserFactory(),
            channel_preferences={
                "review_created": {"website": True, "email": False},
            },
        )

        form = NotificationPreferenceAdminForm(instance=pref)

        assert "review_created" in form["website_event_types"].value()
        assert "review_created" not in form["email_event_types"].value()

    def test_save_round_trips_channel_map(self):
        pref = NotificationPreference.objects.create(user=UserFactory())

        form = NotificationPreferenceAdminForm(
            {
                "user": pref.user_id,
                "website_event_types": ["review_created"],
                "email_event_types": [],
            },
            instance=pref,
        )
        assert form.is_valid(), form.errors
        form.save()

        pref.refresh_from_db()
        assert pref.channel_preferences["review_created"] == {
            "website": True,
            "email": False,
        }

    def test_save_lets_defaulted_events_inherit_policy(self):
        pref = NotificationPreference.objects.create(user=UserFactory())

        form = NotificationPreferenceAdminForm(
            {
                "user": pref.user_id,
                "website_event_types": ["review_created"],
                "email_event_types": ["review_created"],
            },
            instance=pref,
        )
        assert form.is_valid(), form.errors
        form.save()

        pref.refresh_from_db()
        assert "review_created" not in pref.channel_preferences

    def test_unknown_event_type_is_rejected(self):
        pref = NotificationPreference.objects.create(user=UserFactory())

        form = NotificationPreferenceAdminForm(
            {
                "user": pref.user_id,
                "website_event_types": ["not_an_event"],
                "email_event_types": [],
            },
            instance=pref,
        )

        assert not form.is_valid()
        assert "website_event_types" in form.errors

    def test_admin_viewset_form_contains_channel_fields(self):
        viewset = NotificationPreferenceViewSet()
        form_class = viewset.get_form_class()

        assert {"website_event_types", "email_event_types"} <= set(
            form_class.base_fields,
        )
