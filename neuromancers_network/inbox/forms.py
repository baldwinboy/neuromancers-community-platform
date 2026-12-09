"""Inbox forms: per-event website and email delivery choices."""

from __future__ import annotations

from django import forms
from django.utils.translation import gettext_lazy as _
from wagtail.admin.forms import WagtailAdminModelForm

from neuromancers_network.inbox.models import NotificationEventType
from neuromancers_network.inbox.models import NotificationPreference
from neuromancers_network.inbox.services import NotificationChannel
from neuromancers_network.inbox.services import channels_for
from neuromancers_network.inbox.services import default_channels
from neuromancers_network.inbox.services import member_optout_choices
from neuromancers_network.inbox.services import notification_policy

_CHANNEL_HELP = _(
    "Both unchecked turns the event off. Website only shows it in your feed. "
    "Email only sends it by email. Both checked does both. Account, payment "
    "and security messages are always sent.",
)


class EventTypeMultipleChoiceField(forms.MultipleChoiceField):
    """A flat checkbox list of notification event types.

    Used for opt-out lists, so it is optional and accepts an empty selection.
    """

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("choices", NotificationEventType.choices)
        kwargs.setdefault("widget", forms.CheckboxSelectMultiple)
        kwargs.setdefault("required", False)
        super().__init__(*args, **kwargs)


def channel_lists(user, choices, policy) -> tuple[list[str], list[str]]:
    """Return the (website, email) event values enabled for *user*."""
    website: list[str] = []
    email: list[str] = []
    for value, _label in choices:
        channels = (
            channels_for(user, value, policy=policy)
            if user is not None
            else default_channels(value, policy)
        )
        if NotificationChannel.WEBSITE in channels:
            website.append(value)
        if NotificationChannel.EMAIL in channels:
            email.append(value)
    return website, email


def merge_channel_preferences(existing, offered, website, email) -> dict:
    """Write a complete map for *offered* events, preserving other entries."""
    updated = dict(existing) if isinstance(existing, dict) else {}
    website_set = set(website)
    email_set = set(email)
    for value in offered:
        updated[value] = {
            "website": value in website_set,
            "email": value in email_set,
        }
    return updated


def merge_admin_channel_preferences(
    existing,
    offered,
    website,
    email,
    policy,
) -> dict:
    """Merge admin edits while leaving defaulted events inheriting policy."""
    updated = dict(existing) if isinstance(existing, dict) else {}
    website_set = set(website)
    email_set = set(email)
    for value in offered:
        submitted: set[NotificationChannel] = set()
        if value in website_set:
            submitted.add(NotificationChannel.WEBSITE)
        if value in email_set:
            submitted.add(NotificationChannel.EMAIL)
        if submitted == default_channels(value, policy):
            updated.pop(value, None)
            continue
        updated[value] = {
            "website": value in website_set,
            "email": value in email_set,
        }
    return updated


class NotificationPreferenceAdminForm(WagtailAdminModelForm):
    """Admin form editing both channel lists instead of raw JSON."""

    class Meta:
        model = NotificationPreference
        fields = ["user"]

    website_event_types = EventTypeMultipleChoiceField(
        label=_("Website notifications"),
        help_text=_CHANNEL_HELP,
    )
    email_event_types = EventTypeMultipleChoiceField(
        label=_("Email notifications"),
        help_text=_CHANNEL_HELP,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        policy = notification_policy()
        self.channel_policy = policy
        choices = member_optout_choices(policy=policy)
        website_field = self.fields["website_event_types"]
        email_field = self.fields["email_event_types"]
        website_field.choices = choices
        email_field.choices = choices
        if not self.is_bound:
            user = self.instance.user if self.instance.pk else None
            website, email = channel_lists(user, choices, policy)
            website_field.initial = website
            email_field.initial = email

    def save(self, commit=True):  # noqa: FBT002 - required ModelForm signature
        preference = super().save(commit=False)
        offered = [
            value for value, _label in self.fields["website_event_types"].choices
        ]
        preference.channel_preferences = merge_admin_channel_preferences(
            preference.channel_preferences,
            offered,
            self.cleaned_data.get("website_event_types", []),
            self.cleaned_data.get("email_event_types", []),
            self.channel_policy,
        )
        if commit:
            preference.save()
            self.save_m2m()
        return preference
