"""Replace the notification opt-out list with per-channel preferences.

Forward migration copies every legacy disabled event to both channels off, so
existing opt-outs remain effective. Reverse migration rebuilds the old list
from entries where *both* channels are false. One-channel choices (website-only
or email-only) cannot be represented on rollback and are therefore lost.
"""

from __future__ import annotations

from django.db import migrations
from django.db import models


def merge_disabled(disabled, existing):
    """Return a channel map with every legacy disabled event set to both off."""
    merged = dict(existing) if isinstance(existing, dict) else {}
    if isinstance(disabled, list):
        for event in disabled:
            if isinstance(event, str) and event:
                merged[event] = {"website": False, "email": False}
    return merged


def disabled_from_channels(preferences):
    """Return legacy disabled events from entries where both channels are off."""
    if not isinstance(preferences, dict):
        return []
    return [
        event
        for event, entry in preferences.items()
        if isinstance(entry, dict)
        and entry.get("website") is False
        and entry.get("email") is False
    ]


def forwards(apps, schema_editor):
    Preference = apps.get_model("inbox", "NotificationPreference")
    for preference in Preference.objects.iterator():
        preference.channel_preferences = merge_disabled(
            preference.disabled_event_types,
            preference.channel_preferences,
        )
        preference.save(update_fields=["channel_preferences"])


def reverse(apps, schema_editor):
    Preference = apps.get_model("inbox", "NotificationPreference")
    for preference in Preference.objects.iterator():
        preference.disabled_event_types = disabled_from_channels(
            preference.channel_preferences,
        )
        preference.save(update_fields=["disabled_event_types"])


class Migration(migrations.Migration):
    dependencies = [
        ("inbox", "0002_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="notificationpreference",
            name="channel_preferences",
            field=models.JSONField(
                blank=True,
                default=dict,
                help_text=(
                    "Per-event delivery choices: "
                    '{"event_type": {"website": bool, "email": bool}}.'
                ),
                verbose_name="Channel preferences",
            ),
        ),
        migrations.RunPython(forwards, reverse),
        migrations.RemoveField(
            model_name="notificationpreference",
            name="disabled_event_types",
        ),
    ]
