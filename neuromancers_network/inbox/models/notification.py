from django.conf import settings
from django.db import models
from django.dispatch import Signal
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from neuromancers_network.core.models.base import Timestamped
from neuromancers_network.inbox.links import NOTIFICATIONS_PAGE_PATH

from .event_type import notification_event_choices

#: Sent after a notification is marked read, so domain apps can react without
#: the inbox depending on them. Receivers get ``recipient_id`` and
#: ``event_ref``; failures must never break the read path.
notification_read = Signal()


def emit_notification_read(notification) -> None:
    """Send :data:`notification_read` for a notification that was just read."""
    notification_read.send(
        sender=type(notification),
        recipient_id=notification.recipient_id,
        event_ref=notification.event_ref,
    )


class Notification(Timestamped):
    """A per-recipient in-app notification materialised from the event bus."""

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    event_type = models.CharField(
        _("Event type"),
        max_length=50,
        choices=notification_event_choices,
        db_index=True,
    )
    title = models.CharField(_("Title"), max_length=255, blank=True)
    body = models.TextField(_("Body"), blank=True)
    link_url = models.CharField(_("Link"), max_length=500, blank=True)
    event_ref = models.CharField(
        _("Event reference"),
        max_length=255,
        blank=True,
        db_index=True,
    )
    read_at = models.DateTimeField(_("Read at"), null=True, blank=True)
    deleted_at = models.DateTimeField(_("Deleted at"), null=True, blank=True)

    class Meta:
        verbose_name = _("Notification")
        verbose_name_plural = _("Notifications")
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["recipient", "read_at"],
                name="inbox_notif_recipient_read",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["recipient", "event_ref"],
                condition=~models.Q(event_ref=""),
                name="inbox_notif_recipient_event_ref_uniq",
            ),
        ]

    def __str__(self):
        return f"{self.title or self.event_type} → {self.recipient}"

    @property
    def is_read(self) -> bool:
        return self.read_at is not None

    @property
    def url(self) -> str:
        """Return the stored link, or the notifications page fallback."""
        return self.link_url or NOTIFICATIONS_PAGE_PATH

    def mark_read(self) -> None:
        if self.read_at is None:
            self.read_at = timezone.now()
            self.save(update_fields=["read_at", "updated_at"])
            emit_notification_read(self)

    def soft_delete(self) -> None:
        self.deleted_at = timezone.now()
        self.save(update_fields=["deleted_at", "updated_at"])
