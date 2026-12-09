from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from neuromancers_network.core.models.base import Timestamped

from .event_type import NotificationEventType


class NotificationPreference(Timestamped):
    """Per-user website and email delivery choices for notification events."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notification_preference",
    )
    channel_preferences = models.JSONField(
        _("Channel preferences"),
        default=dict,
        blank=True,
        help_text=_(
            "Per-event delivery choices: "
            '{"event_type": {"website": bool, "email": bool}}.',
        ),
    )

    class Meta:
        verbose_name = _("Notification preference")
        verbose_name_plural = _("Notification preferences")

    def __str__(self):
        return f"Notification preferences for {self.user}"

    def explicit_channels(self, event_type: str) -> dict[str, bool] | None:
        """Return an explicit channel map, or ``None`` for default policy.

        A mapping is returned only when the event is known and both stored
        channel values are real booleans. Unknown keys and malformed entries
        deliberately fall back to the admin default policy.
        """
        if event_type not in NotificationEventType.values:
            return None
        preferences = self.channel_preferences
        if not isinstance(preferences, dict):
            return None
        entry = preferences.get(event_type)
        if not isinstance(entry, dict):
            return None
        website = entry.get("website")
        email = entry.get("email")
        if isinstance(website, bool) and isinstance(email, bool):
            return {"website": website, "email": email}
        return None

    @property
    def channel_preferences_display(self) -> str:  # noqa: C901, PLR0912
        """Short admin-list summary of the member's explicit choices."""
        counts = {"off": 0, "website": 0, "email": 0, "both": 0}
        preferences = self.channel_preferences
        if isinstance(preferences, dict):
            for event_type, entry in preferences.items():
                if event_type not in NotificationEventType.values:
                    continue
                if not isinstance(entry, dict):
                    continue
                website = entry.get("website")
                email = entry.get("email")
                if not isinstance(website, bool) or not isinstance(email, bool):
                    continue
                if not website and not email:
                    counts["off"] += 1
                elif website and not email:
                    counts["website"] += 1
                elif email and not website:
                    counts["email"] += 1
                else:
                    counts["both"] += 1

        parts = []
        if counts["off"]:
            parts.append(f"{counts['off']} off")
        if counts["website"]:
            parts.append(f"{counts['website']} website only")
        if counts["email"]:
            parts.append(f"{counts['email']} email only")
        if counts["both"]:
            parts.append(f"{counts['both']} website and email")
        return ", ".join(parts) if parts else "—"
