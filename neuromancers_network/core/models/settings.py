from typing import TYPE_CHECKING

from django import forms
from django.conf import settings
from django.core.validators import MaxValueValidator
from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _
from wagtail import blocks
from wagtail.admin.panels import FieldPanel
from wagtail.admin.panels import MultiFieldPanel
from wagtail.contrib.settings.models import BaseGenericSetting
from wagtail.contrib.settings.models import register_setting
from wagtail.fields import StreamField
from wagtail_daisIE.base_blocks.audience import get_audience_rule_choices

from neuromancers_network.core.blocks.consent import ConsentDesignBlock
from neuromancers_network.core.blocks.consent import ConsentSettingsDesignMixin
from neuromancers_network.core.fields import EncryptedCharField
from neuromancers_network.core.panels import CalendarSyncPanel
from neuromancers_network.core.panels import SendTestEmailPanel
from neuromancers_network.core.panels import StripeOpsPanel

if TYPE_CHECKING:
    from neuromancers_network.taxonomy.models import Language


def language_choices():
    """Code-level supported languages (the superset the admin may offer)."""
    return list(getattr(settings, "LANGUAGES", [("en", "English")]))


@register_setting(icon="cogs")
class StripeSettings(BaseGenericSetting):
    """Runtime Stripe configuration editable by Wagtail admins."""

    class ChargeType(models.TextChoices):
        DIRECT = "direct", _("Direct charges (peer is merchant of record)")
        DESTINATION = "destination", _("Destination charges")

    class TaxMode(models.TextChoices):
        STRIPE_TAX = "stripe_tax", _("Stripe Tax")
        OFF = "off", _("Off")

    publishable_key = models.CharField(
        _("Publishable key"),
        max_length=255,
        blank=True,
    )
    secret_key = EncryptedCharField(
        _("Secret key"),
        max_length=255,
        blank=True,
    )
    webhook_secret = EncryptedCharField(
        _("Webhook secret"),
        max_length=255,
        blank=True,
    )
    client_id = EncryptedCharField(
        _("Client ID"),
        max_length=255,
        blank=True,
        help_text=_("Client ID for Stripe Connect integration."),
    )
    application_fee = models.PositiveSmallIntegerField(
        _("Application fee (%)"),
        validators=[MinValueValidator(1), MaxValueValidator(100)],
        null=True,
        blank=True,
        default=15,
        help_text=_(
            "The percentage of each payment that you'd like to take from users.",
        ),
    )
    onboarding_redirect_url = models.URLField(
        _("Onboarding redirect URL"),
        blank=True,
        help_text=_(
            "The URL to redirect the user to after they leave or complete the"
            " Stripe Connect onboarding flow.",
        ),
    )
    onboarding_refresh_url = models.URLField(
        _("Onboarding refresh URL"),
        blank=True,
        help_text=_(
            "The URL to redirect the user to if the Stripe Connect onboarding"
            " link expired, was previously visited or is otherwise invalid.",
        ),
    )
    charge_type = models.CharField(
        _("Charge type"),
        max_length=20,
        choices=ChargeType.choices,
        default=ChargeType.DIRECT,
        help_text=_(
            "How meeting payments are charged. Direct makes the care provider "
            "the merchant of record; destination routes funds via a transfer.",
        ),
    )
    connect_country = models.CharField(
        _("Connect country"),
        max_length=2,
        default="GB",
        help_text=_("Two-letter country code for new Express connected accounts."),
    )
    tax_mode = models.CharField(
        _("Tax mode"),
        max_length=20,
        choices=TaxMode.choices,
        default=TaxMode.STRIPE_TAX,
        help_text=_("Automatic tax collection on checkout sessions."),
    )
    allow_partial_refunds = models.BooleanField(
        _("Allow partial refunds"),
        default=False,
        help_text=_("Let peers and admins refund part of a payment."),
    )
    subscription_enabled = models.BooleanField(
        _("Subscriptions enabled"),
        default=True,
        help_text=_("Show the peer subscribe button."),
    )

    panels = [
        MultiFieldPanel(
            [
                FieldPanel("publishable_key"),
                FieldPanel("secret_key"),
                FieldPanel("webhook_secret"),
            ],
            heading=_("API Keys"),
        ),
        MultiFieldPanel(
            [
                FieldPanel("charge_type"),
                FieldPanel("connect_country"),
                FieldPanel("client_id"),
                FieldPanel("application_fee"),
                FieldPanel("onboarding_redirect_url"),
                FieldPanel("onboarding_refresh_url"),
            ],
            heading=_("Connect"),
        ),
        MultiFieldPanel(
            [
                FieldPanel("tax_mode"),
                FieldPanel("allow_partial_refunds"),
                FieldPanel("subscription_enabled"),
            ],
            heading=_("Compliance"),
        ),
        StripeOpsPanel(),
    ]

    class Meta:
        verbose_name = _("Stripe Settings")

    @property
    def is_ready(self) -> bool:
        """Whether enough Stripe credentials are configured to operate."""
        return bool(self.publishable_key and self.secret_key)


@register_setting(icon="mail")
class EmailSettings(BaseGenericSetting):
    """SMTP configuration editable by Wagtail admins at runtime."""

    host = models.CharField(_("SMTP Host"), max_length=255, blank=True)
    port = models.PositiveIntegerField(_("Port"), default=587)
    username = models.CharField(_("Username"), max_length=255, blank=True)
    password = EncryptedCharField(_("Password"), max_length=255, blank=True)
    use_tls = models.BooleanField(_("Use TLS"), default=True)
    use_ssl = models.BooleanField(_("Use SSL"), default=False)
    default_from_email = models.EmailField(
        _("From Address"),
        blank=True,
        help_text=_(
            """
            Default sender address for outgoing emails.
            Optional, but recommended.
            To include a display name, use the format 'Name <email@example.com>'.""",
        ),
    )

    panels = [
        MultiFieldPanel(
            [
                FieldPanel("host"),
                FieldPanel("port"),
                FieldPanel("username"),
                FieldPanel("password"),
                FieldPanel("use_tls"),
                FieldPanel("use_ssl"),
            ],
            heading=_("SMTP Configuration"),
        ),
        FieldPanel("default_from_email"),
        SendTestEmailPanel(),
    ]

    class Meta:
        verbose_name = _("Email Settings")

    @property
    def is_active(self) -> bool:
        """Only use the stored backend if all required fields are filled."""
        return all([self.host, self.port, self.username, self.password])


@register_setting(icon="cogs")
class IntegrationSettings(BaseGenericSetting):
    """API keys for external integrations, editable by Wagtail admins."""

    class MeetingProvider(models.TextChoices):
        WHEREBY = "whereby", _("Whereby")
        DAILY = "daily", _("Daily.co")

    meeting_provider = models.CharField(
        _("Meeting provider"),
        max_length=20,
        choices=MeetingProvider.choices,
        default=MeetingProvider.WHEREBY,
        help_text=_("Service used to generate meeting links for bookings."),
    )
    meeting_room_prefix = models.CharField(
        _("Meeting room prefix"),
        max_length=50,
        default="neuromancers",
        help_text=_("Prefix for generated meeting room names."),
    )
    joining_lead_minutes = models.PositiveSmallIntegerField(
        _("Join window lead (minutes)"),
        default=10,
        help_text=_("How long before a session starts the join link opens."),
    )
    getpronto_api_key = EncryptedCharField(
        _("GetPronto API Key"),
        max_length=255,
        blank=True,
        help_text=_("API key for GetPronto integration."),
    )
    whereby_api_key = EncryptedCharField(
        _("Whereby API Key"),
        max_length=255,
        blank=True,
        help_text=_("API key for Whereby integration."),
    )
    daily_api_key = EncryptedCharField(
        _("Daily API Key"),
        max_length=255,
        blank=True,
        help_text=_("API key for Daily.co integration."),
    )
    whereby_webhook_secret = EncryptedCharField(
        _("Whereby webhook secret"),
        max_length=255,
        blank=True,
        help_text=_("Signing secret for Whereby meeting webhooks."),
    )
    daily_webhook_secret = EncryptedCharField(
        _("Daily webhook secret"),
        max_length=255,
        blank=True,
        help_text=_("Signing secret for Daily meeting webhooks."),
    )
    calendar_sync_enabled = models.BooleanField(
        _("Calendar sync enabled"),
        default=False,
        help_text=_(
            "Let members connect external calendars for conflict checks. "
            "Off by default.",
        ),
    )
    google_client_id = models.CharField(
        _("Google client ID"),
        max_length=255,
        blank=True,
    )
    google_client_secret = EncryptedCharField(
        _("Google client secret"),
        max_length=255,
        blank=True,
    )
    microsoft_client_id = models.CharField(
        _("Microsoft client ID"),
        max_length=255,
        blank=True,
    )
    microsoft_client_secret = EncryptedCharField(
        _("Microsoft client secret"),
        max_length=255,
        blank=True,
    )
    microsoft_tenant = models.CharField(
        _("Microsoft tenant"),
        max_length=100,
        default="common",
        help_text=_("Microsoft Entra tenant id or common/organizations/consumers."),
    )
    calendar_sync_interval_minutes = models.PositiveIntegerField(
        _("Calendar sync interval (minutes)"),
        default=60,
        validators=[MinValueValidator(5), MaxValueValidator(1440)],
        help_text=_("How often automatic calendar sync runs."),
    )
    calendar_conflict_horizon_days = models.PositiveIntegerField(
        _("Calendar conflict horizon (days)"),
        default=30,
        validators=[MinValueValidator(1), MaxValueValidator(90)],
        help_text=_("How far ahead to fetch external busy windows."),
    )

    panels = [
        MultiFieldPanel(
            [
                FieldPanel("meeting_provider"),
                FieldPanel("meeting_room_prefix"),
                FieldPanel("joining_lead_minutes"),
            ],
            heading=_("Meeting rooms"),
        ),
        MultiFieldPanel(
            [FieldPanel("getpronto_api_key")],
            heading=_("GetPronto"),
        ),
        MultiFieldPanel(
            [
                FieldPanel("whereby_api_key"),
                FieldPanel("whereby_webhook_secret"),
            ],
            heading=_("Whereby"),
        ),
        MultiFieldPanel(
            [
                FieldPanel("daily_api_key"),
                FieldPanel("daily_webhook_secret"),
            ],
            heading=_("Daily.co"),
        ),
        MultiFieldPanel(
            [
                FieldPanel("calendar_sync_enabled"),
                FieldPanel("google_client_id"),
                FieldPanel("google_client_secret"),
                FieldPanel("microsoft_client_id"),
                FieldPanel("microsoft_client_secret"),
                FieldPanel("microsoft_tenant"),
                FieldPanel("calendar_sync_interval_minutes"),
                FieldPanel("calendar_conflict_horizon_days"),
            ],
            heading=_("Calendar sync"),
        ),
        CalendarSyncPanel(),
    ]

    class Meta:
        verbose_name = _("Integration Settings")

    @property
    def google_calendar_configured(self) -> bool:
        """Whether Google OAuth credentials are present."""
        return bool(self.google_client_id and self.google_client_secret)

    @property
    def microsoft_calendar_configured(self) -> bool:
        """Whether Microsoft OAuth credentials are present."""
        return bool(self.microsoft_client_id and self.microsoft_client_secret)


class LanguageSwitcherStyle(models.TextChoices):
    DROPDOWN = "dropdown", _("Dropdown")
    INLINE = "inline", _("Inline")
    SIDEBAR = "sidebar", _("Sidebar")


class ExchangeRateSource(models.TextChoices):
    STRIPE = "stripe", _("Stripe adaptive pricing")
    MANUAL = "manual", _("Manual rates")
    FIXED = "fixed", _("Fixed rate")


@register_setting(icon="globe")
class LocalizationSettings(BaseGenericSetting):
    """Admin-controlled languages, switcher and display currency."""

    enabled = models.BooleanField(
        _("Enable localization"),
        default=True,
        help_text=_("Offer translations and a language switcher on the site."),
    )
    default_language = models.CharField(
        _("Default language"),
        max_length=10,
        choices=language_choices,
        default="en",
    )
    languages: "models.ManyToManyField[Language, Language]" = (  # noqa: UP037
        models.ManyToManyField(
            "taxonomy.Language",
            blank=True,
            related_name="+",
            verbose_name=_("Offered languages"),
            help_text=_("The admin-curated subset of languages offered to visitors."),
        )
    )
    show_language_switcher = models.BooleanField(
        _("Show language switcher"),
        default=True,
    )
    language_switcher_style = models.CharField(
        _("Switcher style"),
        max_length=10,
        choices=LanguageSwitcherStyle,
        default=LanguageSwitcherStyle.DROPDOWN,
    )
    detect_browser_language = models.BooleanField(
        _("Detect browser language"),
        default=True,
        help_text=_("Honour the visitor's Accept-Language header when possible."),
    )
    force_default_language = models.BooleanField(
        _("Force default language"),
        default=False,
        help_text=_("Ignore browser detection and always use the default language."),
    )
    display_currency = models.CharField(
        _("Display currency"),
        max_length=3,
        default="GBP",
        help_text=_("ISO 4217 currency code used when displaying prices."),
    )
    currency_exchange_enabled = models.BooleanField(
        _("Enable currency exchange"),
        default=True,
    )
    exchange_rate_source = models.CharField(
        _("Exchange rate source"),
        max_length=10,
        choices=ExchangeRateSource,
        default=ExchangeRateSource.STRIPE,
    )
    manual_exchange_rates = models.JSONField(
        _("Manual exchange rates"),
        default=dict,
        blank=True,
        help_text=_('Mapping of "SOURCE:TARGET" to exchange rate.'),
    )

    panels = [
        MultiFieldPanel(
            [
                FieldPanel("enabled"),
                FieldPanel("default_language"),
                FieldPanel("languages"),
            ],
            heading=_("Languages"),
        ),
        MultiFieldPanel(
            [
                FieldPanel("show_language_switcher"),
                FieldPanel("language_switcher_style"),
                FieldPanel("detect_browser_language"),
                FieldPanel("force_default_language"),
            ],
            heading=_("Switcher"),
        ),
        MultiFieldPanel(
            [
                FieldPanel("display_currency"),
                FieldPanel("currency_exchange_enabled"),
                FieldPanel("exchange_rate_source"),
                FieldPanel("manual_exchange_rates"),
            ],
            heading=_("Currency"),
        ),
    ]

    class Meta:
        verbose_name = _("Localization Settings")


@register_setting(icon="warning")
class ModerationSettings(BaseGenericSetting):
    """Admin-managed username blocklist and moderation rules."""

    username_blocklist = models.TextField(
        _("Username blocklist"),
        blank=True,
        help_text=_("One username per line. Applied at sign up."),
    )
    username_blocklist_use_regex = models.BooleanField(
        _("Treat entries as regular expressions"),
        default=False,
    )
    username_case_sensitive = models.BooleanField(
        _("Case sensitive matching"),
        default=False,
    )

    panels = [
        MultiFieldPanel(
            [
                FieldPanel("username_blocklist"),
                FieldPanel("username_blocklist_use_regex"),
                FieldPanel("username_case_sensitive"),
            ],
            heading=_("Username moderation"),
        ),
    ]

    class Meta:
        verbose_name = _("Moderation Settings")

    def clean(self):
        import re  # noqa: PLC0415

        from django.core.exceptions import ValidationError  # noqa: PLC0415

        super().clean()
        if not self.username_blocklist_use_regex:
            return
        for line_number, entry in enumerate(
            (self.username_blocklist or "").splitlines(),
            start=1,
        ):
            if not entry.strip():
                continue
            try:
                re.compile(entry.strip())
            except re.error as exc:
                raise ValidationError(
                    {
                        "username_blocklist": _(
                            "Invalid regular expression on line %(line)s: %(error)s",
                        )
                        % {"line": line_number, "error": exc},
                    },
                ) from exc


@register_setting(icon="mail")
class NotificationSettings(BaseGenericSetting):
    """Admin-level notification defaults for the inbox event bus."""

    default_disabled_event_types = models.JSONField(
        _("Default disabled event types"),
        default=list,
        blank=True,
        help_text=_("Event types disabled for members unless they opt back in."),
    )
    transactional_events = models.JSONField(
        _("Transactional event types"),
        default=list,
        blank=True,
        help_text=_("Event types that can never be opted out of."),
    )

    panels = [
        MultiFieldPanel(
            [
                FieldPanel("default_disabled_event_types"),
                FieldPanel("transactional_events"),
            ],
            heading=_("Notification defaults"),
        ),
    ]

    class Meta:
        verbose_name = _("Notification Settings")


@register_setting(icon="user")
class AccountSettings(BaseGenericSetting):
    """Admin-controlled cooldowns for member identity changes."""

    username_change_cooldown_days = models.PositiveIntegerField(
        _("Username change cooldown (days)"),
        default=30,
        help_text=_(
            "Days a member must wait between username changes. Zero disables it.",
        ),
    )
    email_change_cooldown_days = models.PositiveIntegerField(
        _("Email change cooldown (days)"),
        default=30,
        help_text=_(
            "Days a member must wait between email changes. Zero disables it.",
        ),
    )
    account_deletion_grace_days = models.PositiveIntegerField(
        _("Account deletion grace period (days)"),
        default=14,
        help_text=_(
            "Days a member has to cancel a deletion request before it is purged.",
        ),
    )
    reregistration_cooldown_days = models.PositiveIntegerField(
        _("Re-registration cooldown (days)"),
        default=180,
        help_text=_(
            "Days a deleted member's email/username stay blocked from re-use.",
        ),
    )

    panels = [
        MultiFieldPanel(
            [
                FieldPanel("username_change_cooldown_days"),
                FieldPanel("email_change_cooldown_days"),
            ],
            heading=_("Identity change cooldowns"),
        ),
        MultiFieldPanel(
            [
                FieldPanel("account_deletion_grace_days"),
                FieldPanel("reregistration_cooldown_days"),
            ],
            heading=_("Account deletion"),
        ),
    ]

    class Meta:
        verbose_name = _("Account Settings")


class ScriptCategory(models.TextChoices):
    NECESSARY = "necessary", _("Necessary")
    ANALYTICS = "analytics", _("Analytics")
    MARKETING = "marketing", _("Marketing")


class ScriptPlacement(models.TextChoices):
    HEAD = "head", _("Head")
    BODY = "body", _("Body")


class ScriptBlock(blocks.StructBlock):
    name = blocks.CharBlock(help_text=_("Internal label for this script."))
    category = blocks.ChoiceBlock(choices=ScriptCategory.choices)
    placement = blocks.ChoiceBlock(choices=ScriptPlacement.choices)
    audience = blocks.MultipleChoiceBlock(
        choices=get_audience_rule_choices,
        required=False,
        help_text=_("Who may receive this script (empty = everyone)."),
        widget=forms.CheckboxSelectMultiple,
    )
    code = blocks.TextBlock(help_text=_("Paste the full script markup."))

    class Meta:
        icon = "code"
        label = _("Script")


@register_setting(icon="code")
class ScriptsSetting(BaseGenericSetting):
    """Admin-authored head/body scripts, gated by audience and consent."""

    scripts = StreamField(
        [("script", ScriptBlock())],
        blank=True,
        use_json_field=True,
        verbose_name=_("Scripts"),
        help_text=_(
            "Scripts render only when their audience matches and the relevant "
            "cookie category has been consented to.",
        ),
    )

    panels = [FieldPanel("scripts")]

    class Meta:
        verbose_name = _("Script Settings")


@register_setting(icon="cog")
class ConsentSettings(BaseGenericSetting, ConsentSettingsDesignMixin):
    """Admin-authored cookie-consent banner copy and policy version."""

    policy_version = models.CharField(
        _("Policy version"),
        max_length=50,
        default="1",
        help_text=_("Bump this when the cookie policy changes; visitors re-consent."),
    )
    banner_title = models.CharField(
        _("Banner title"),
        max_length=200,
        default="Cookies",
    )
    banner_text = models.TextField(_("Banner text"), blank=True)
    accept_label = models.CharField(
        _("Accept label"),
        max_length=100,
        default="Accept selected",
    )
    decline_label = models.CharField(
        _("Necessary-only label"),
        max_length=100,
        default="Necessary only",
    )

    show_cookie_settings_button = models.BooleanField(
        _("Show Cookie settings button after consent"),
        default=False,
        help_text=_(
            "Show a persistent 'Cookie settings' control after a visitor has "
            "chosen their cookie preferences.",
        ),
    )

    reopen_label = models.CharField(
        _("Cookie settings button label"),
        max_length=100,
        default="Cookie settings",
        help_text=_("Label for the control that reopens the consent banner."),
    )

    optional_label = models.CharField(
        _("Optional cookies label"),
        max_length=100,
        default="Optional cookies",
    )
    necessary_label = models.CharField(
        _("Necessary cookies label"),
        max_length=100,
        default="Necessary",
    )
    necessary_description = models.CharField(
        _("Necessary cookies description"),
        max_length=255,
        blank=True,
        help_text=_(
            "Optional helper text shown beneath the disabled necessary option.",
        ),
    )

    design = StreamField(
        [("design", ConsentDesignBlock())],
        blank=True,
        max_num=1,
        use_json_field=True,
        verbose_name=_("Design"),
        help_text=_(
            "Style the banner and the Cookie settings control with the daisIE "
            "design system. Leave empty to inherit the site theme.",
        ),
    )

    panels = [
        MultiFieldPanel(
            [FieldPanel("policy_version")],
            heading=_("Policy"),
        ),
        MultiFieldPanel(
            [
                FieldPanel("banner_title"),
                FieldPanel("banner_text"),
                FieldPanel("accept_label"),
                FieldPanel("decline_label"),
            ],
            heading=_("Banner copy"),
        ),
        MultiFieldPanel(
            [FieldPanel("design")],
            heading=_("Design"),
            classname="collapsed",
        ),
        MultiFieldPanel(
            [
                FieldPanel("show_cookie_settings_button"),
                FieldPanel("reopen_label"),
            ],
            heading=_("Cookie settings button"),
            classname="collapsed",
        ),
    ]

    class Meta:
        verbose_name = _("Consent Settings")
