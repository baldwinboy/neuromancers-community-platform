import uuid
from urllib.parse import urlsplit

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from neuromancers_network.core.fields import EncryptedTextField
from neuromancers_network.core.models.base import Timestamped


class CalendarFeedToken(Timestamped):
    """A per-user secret token for the read-only ICS calendar feed."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="calendar_feed_token",
    )
    token = models.UUIDField(
        _("Token"),
        default=uuid.uuid4,
        unique=True,
        editable=False,
        db_index=True,
    )
    is_active = models.BooleanField(_("Active"), default=True)

    class Meta:
        verbose_name = _("Calendar feed token")
        verbose_name_plural = _("Calendar feed tokens")

    def __str__(self):
        return f"Calendar feed for {self.user}"


class CalendarProvider(models.TextChoices):
    GOOGLE = "google", _("Google Calendar")
    MICROSOFT = "microsoft", _("Microsoft 365 / Outlook")
    APPLE = "apple", _("Apple / public calendar")


class CalendarConnectionStatus(models.TextChoices):
    ACTIVE = "active", _("Active")
    NEEDS_REAUTH = "needs_reauth", _("Needs reconnecting")
    ERROR = "error", _("Error")


class CalendarBusyAvailability(models.TextChoices):
    BUSY = "busy", _("Busy")
    TENTATIVE = "tentative", _("Tentative")


class CalendarConflictStatus(models.TextChoices):
    OPEN = "open", _("Open")
    DISMISSED = "dismissed", _("Dismissed")
    RESOLVED = "resolved", _("Resolved")


class CalendarConnection(Timestamped):
    """One external calendar connection for a member and provider."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="calendar_connections",
    )
    provider = models.CharField(
        _("Provider"),
        max_length=20,
        choices=CalendarProvider,
    )
    status = models.CharField(
        _("Status"),
        max_length=20,
        choices=CalendarConnectionStatus,
        default=CalendarConnectionStatus.ACTIVE,
    )
    account_email = models.CharField(_("Account email"), max_length=254, blank=True)
    access_token = EncryptedTextField(_("Access token"), blank=True)
    refresh_token = EncryptedTextField(_("Refresh token"), blank=True)
    token_expires_at = models.DateTimeField(
        _("Token expires at"),
        null=True,
        blank=True,
    )
    public_feed_url = EncryptedTextField(_("Public calendar link"), blank=True)
    last_synced_at = models.DateTimeField(_("Last synced at"), null=True, blank=True)
    last_sync_requested_at = models.DateTimeField(
        _("Last sync requested at"),
        null=True,
        blank=True,
    )
    last_error = models.CharField(_("Last error"), max_length=255, blank=True)
    sync_cursor = models.CharField(_("Sync cursor"), max_length=1024, blank=True)

    class Meta:
        verbose_name = _("Calendar connection")
        verbose_name_plural = _("Calendar connections")
        constraints = [
            models.UniqueConstraint(
                fields=["user", "provider"],
                name="calconn_user_provider_uniq",
            ),
        ]
        indexes = [
            models.Index(
                fields=["provider", "status"],
                name="calconn_provider_status_idx",
            ),
            models.Index(
                fields=["status", "last_synced_at"],
                name="calconn_status_sync_idx",
            ),
        ]

    def __str__(self) -> str:
        identity = self.account_email or self.get_provider_display()
        return f"{identity} ({self.get_status_display()})"

    @property
    def is_oauth(self) -> bool:
        return self.provider in {
            CalendarProvider.GOOGLE,
            CalendarProvider.MICROSOFT,
        }

    @property
    def masked_public_url(self) -> str:
        if not self.public_feed_url:
            return ""
        parts = urlsplit(self.public_feed_url)
        if not parts.netloc:
            return ""
        return f"{parts.scheme}://{parts.netloc}/…"


class CalendarBusyBlock(Timestamped):
    """One busy or tentative window from an external calendar."""

    connection = models.ForeignKey(
        CalendarConnection,
        on_delete=models.CASCADE,
        related_name="busy_blocks",
    )
    provider_event_id = models.CharField(_("Provider event id"), max_length=255)
    start = models.DateTimeField(_("Start"))
    end = models.DateTimeField(_("End"))
    is_all_day = models.BooleanField(_("All day"), default=False)
    availability = models.CharField(
        _("Availability"),
        max_length=20,
        choices=CalendarBusyAvailability,
        default=CalendarBusyAvailability.BUSY,
    )

    class Meta:
        verbose_name = _("Calendar busy block")
        verbose_name_plural = _("Calendar busy blocks")
        constraints = [
            models.UniqueConstraint(
                fields=["connection", "provider_event_id", "start", "end"],
                name="calbusy_event_start_end_uniq",
            ),
        ]
        indexes = [
            models.Index(
                fields=["connection", "start"],
                name="calbusy_conn_start_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.start}-{self.end} ({self.get_availability_display()})"


class CalendarConflict(Timestamped):
    """An overlap between a booked session and an external busy block."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="calendar_conflicts",
    )
    meeting_request = models.ForeignKey(
        "meetings.MeetingRequest",
        on_delete=models.CASCADE,
        related_name="calendar_conflicts",
    )
    connection = models.ForeignKey(
        CalendarConnection,
        on_delete=models.CASCADE,
        related_name="conflicts",
    )
    busy_block = models.ForeignKey(
        CalendarBusyBlock,
        on_delete=models.CASCADE,
        related_name="conflicts",
    )
    status = models.CharField(
        _("Status"),
        max_length=20,
        choices=CalendarConflictStatus,
        default=CalendarConflictStatus.OPEN,
    )
    overlap_start = models.DateTimeField(_("Overlap start"))
    overlap_end = models.DateTimeField(_("Overlap end"))
    notified_at = models.DateTimeField(_("Notified at"), null=True, blank=True)
    resolved_at = models.DateTimeField(_("Resolved at"), null=True, blank=True)
    event_ref = models.CharField(
        _("Event reference"),
        max_length=255,
        blank=True,
        db_index=True,
    )

    class Meta:
        verbose_name = _("Calendar conflict")
        verbose_name_plural = _("Calendar conflicts")
        constraints = [
            models.UniqueConstraint(
                fields=["meeting_request", "busy_block"],
                name="calconflict_req_block_uniq",
            ),
        ]
        indexes = [
            models.Index(
                fields=["user", "status"],
                name="calconflict_user_status_idx",
            ),
            models.Index(
                fields=["meeting_request", "status"],
                name="calconflict_req_status_idx",
            ),
            models.Index(
                fields=["status", "notified_at"],
                name="calconflict_status_notify_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"Conflict for request {self.meeting_request_id}"
