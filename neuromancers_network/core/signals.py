"""Signal handlers keeping dj-stripe API keys in sync with the Wagtail settings."""

import logging

from django.conf import settings
from django.db import transaction
from djstripe.exceptions import InvalidStripeAPIKey
from djstripe.models.api import APIKey

from neuromancers_network.core.i18n import bust_localization_cache as bust

logger = logging.getLogger(__name__)


def _get_or_create_api_key(key: str) -> None:
    """Register *key* with dj-stripe, ignoring malformed placeholder values."""
    try:
        APIKey.objects.get_or_create_by_api_key(key)
    except InvalidStripeAPIKey:
        logger.warning("Ignoring invalid Stripe API key configured in settings")


def update_dj_stripe_keys(sender, instance, **kwargs):
    """Sync dj-stripe API keys whenever the Stripe settings are saved."""
    publishable_key = instance.publishable_key
    secret_key = instance.secret_key

    if publishable_key:
        _get_or_create_api_key(publishable_key)
    if secret_key:
        _get_or_create_api_key(secret_key)

    APIKey.objects.exclude(secret__in=[publishable_key, secret_key]).delete()


def delete_dj_stripe_keys(sender, instance, **kwargs):
    """Delete the dj-stripe keys belonging to deleted Stripe settings."""
    publishable_key = instance.publishable_key
    secret_key = instance.secret_key

    APIKey.objects.filter(secret__in=[publishable_key, secret_key]).delete()


def bust_localization_cache(sender, instance, **kwargs):
    """Drop the cached localization configuration when settings change."""
    bust()


def schedule_service_status_freeze(sender, instance, revision, **kwargs):
    """Queue a snapshot freeze after the publish transaction commits."""
    if not getattr(settings, "BOOTSTRAP_FREEZE_ENABLED", True):
        return

    from neuromancers_network.core.tasks import freeze_service_status_snapshot  # noqa: PLC0415

    page_id = instance.pk
    revision_id = revision.pk if revision is not None else None

    def enqueue() -> None:
        try:
            freeze_service_status_snapshot.delay(page_id, revision_id)
        except Exception:  # broker boundary: publishing must not fail
            logger.exception("Could not enqueue bootstrap snapshot freeze")

    transaction.on_commit(enqueue)
