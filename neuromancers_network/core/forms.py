from __future__ import annotations

from typing import Any
from typing import cast

from django import forms
from django.utils.translation import gettext_lazy as _
from wagtail.admin.forms import WagtailAdminModelForm

from neuromancers_network.core.demo_data import DEMO_COUNT_MAX
from neuromancers_network.core.demo_data import DEMO_COUNT_MIN
from neuromancers_network.core.models import EmailSettings
from neuromancers_network.core.models import IntegrationSettings
from neuromancers_network.core.models import LocalizationSettings
from neuromancers_network.core.models import NotificationSettings
from neuromancers_network.core.models import StripeSettings
from neuromancers_network.core.widgets import KeyValueWidget
from neuromancers_network.core.widgets import ScrollableCheckboxSelectMultiple
from neuromancers_network.payments.services import DEFAULT_WEBHOOK_EVENTS


class StripeWebhookForm(forms.Form):
    """Form for creating the platform Stripe webhook endpoint."""

    webhook_uuid = forms.UUIDField(widget=forms.HiddenInput)
    url = forms.URLField(label=_("Endpoint URL"))
    enabled_events = forms.MultipleChoiceField(
        label=_("Events"),
        widget=forms.CheckboxSelectMultiple,
        choices=[],
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        field = cast("forms.MultipleChoiceField", self.fields["enabled_events"])
        field.choices = [(event, event) for event in DEFAULT_WEBHOOK_EVENTS]


class SendTestEmailForm(forms.Form):
    """Form for sending a test email through the configured backend."""

    email = forms.EmailField(label=_("Recipient"))


class NotificationSettingsForm(WagtailAdminModelForm):
    """Admin form editing the notification defaults as checkbox lists."""

    class Meta:
        model = NotificationSettings
        fields = [
            "default_disabled_event_types",
            "transactional_events",
        ]

    def __init__(self, *args, **kwargs):
        # Imported lazily: the field lives with the inbox app to avoid a
        # core.models <-> inbox.models import cycle.
        from neuromancers_network.inbox.forms import EventTypeMultipleChoiceField  # noqa: PLC0415

        super().__init__(*args, **kwargs)
        self.fields["default_disabled_event_types"] = EventTypeMultipleChoiceField(
            label=_("Default disabled event types"),
            help_text=_("Event types disabled for members unless they opt back in."),
        )
        self.fields["transactional_events"] = EventTypeMultipleChoiceField(
            label=_("Transactional event types"),
            help_text=_(
                "Event types that can never be opted out of, in addition to the "
                "platform's fixed transactional events.",
            ),
        )


class SecretFieldsFormMixin:
    """Keep the stored value when a secret input is submitted blank."""

    secret_fields: tuple[str, ...] = ()
    instance: Any
    fields: dict[str, forms.Field]

    def clean(self) -> dict[str, Any]:
        cleaned: dict[str, Any] = super().clean()  # type: ignore[misc]
        if self.instance is None or self.instance.pk is None:
            return cleaned
        for name in self.secret_fields:
            if name in self.fields and not cleaned.get(name):
                cleaned[name] = getattr(self.instance, name)
        return cleaned


class StripeSettingsForm(SecretFieldsFormMixin, WagtailAdminModelForm):
    secret_fields = ("secret_key", "webhook_secret", "client_id")

    class Meta:
        model = StripeSettings
        fields = "__all__"


class EmailSettingsForm(SecretFieldsFormMixin, WagtailAdminModelForm):
    secret_fields = ("password",)

    class Meta:
        model = EmailSettings
        fields = "__all__"


class IntegrationSettingsForm(SecretFieldsFormMixin, WagtailAdminModelForm):
    secret_fields = (
        "getpronto_api_key",
        "whereby_api_key",
        "daily_api_key",
        "whereby_webhook_secret",
        "daily_webhook_secret",
        "google_client_secret",
        "microsoft_client_secret",
    )

    class Meta:
        model = IntegrationSettings
        fields = "__all__"


class LocalizationSettingsForm(WagtailAdminModelForm):
    manual_exchange_rates = forms.JSONField(
        widget=KeyValueWidget(),
        required=False,
        help_text=_('Map "SOURCE:TARGET" to the exchange rate.'),
    )

    class Meta:
        model = LocalizationSettings
        fields = "__all__"
        widgets = {
            "languages": ScrollableCheckboxSelectMultiple(),
        }


class DemoSeedForm(forms.Form):
    """Create demo/test users and related records."""

    email_base = forms.EmailField(
        label=_("Demo email base"),
        help_text=_(
            "Example: example@mail.com. Each account becomes "
            "example+demo-peer-01@mail.com.",
        ),
    )
    password = forms.CharField(
        label=_("Demo account password"),
        widget=forms.PasswordInput,
        required=True,
        min_length=8,
        help_text=_("Used for every seeded demo account."),
    )
    peer_count = forms.IntegerField(
        label=_("Peers"),
        min_value=DEMO_COUNT_MIN,
        max_value=DEMO_COUNT_MAX,
        initial=2,
        help_text=_("How many demo peer accounts to create."),
    )
    seeker_count = forms.IntegerField(
        label=_("Support seekers"),
        min_value=DEMO_COUNT_MIN,
        max_value=DEMO_COUNT_MAX,
        initial=2,
        help_text=_("How many demo support-seeker accounts to create."),
    )
    meetings_per_peer = forms.IntegerField(
        label=_("Meetings per peer"),
        min_value=DEMO_COUNT_MIN,
        max_value=DEMO_COUNT_MAX,
        initial=3,
        help_text=_(
            "Total meetings per peer, split across 1:1, Group and "
            "Approval-required meetings. Values above three add extra 1:1 meetings.",
        ),
    )
    include_paused_peer = forms.BooleanField(
        required=False,
        initial=True,
        label=_("Include a paused peer"),
    )
    confirm = forms.BooleanField(
        required=True,
        label=_("I understand these are test accounts."),
    )

    def clean(self):
        cleaned = super().clean()
        if not cleaned:
            return cleaned
        if (
            cleaned.get("include_paused_peer")
            and cleaned.get("peer_count") == DEMO_COUNT_MIN
        ):
            self.add_error(
                "include_paused_peer",
                _("A paused peer requires at least one peer."),
            )
        return cleaned


class DemoCleanupForm(forms.Form):
    """Remove demo/test records for one email base."""

    email_base = forms.EmailField(
        label=_("Demo email base"),
        help_text=_("Use the same base email that was used for seeding."),
    )
    dry_run = forms.BooleanField(
        required=False,
        initial=True,
        label=_("Only show what would be deleted"),
    )
    confirmation = forms.CharField(
        label=_("Type DELETE DEMO DATA to confirm"),
        required=False,
        help_text=_("Required for a real cleanup."),
    )
