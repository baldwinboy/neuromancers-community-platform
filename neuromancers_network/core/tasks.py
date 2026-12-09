from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from botocore.exceptions import BotoCoreError
from botocore.exceptions import ClientError
from celery import shared_task
from django.core.files.base import ContentFile
from django.core.files.storage import storages
from django.core.management import call_command
from django.utils import timezone
from wagtail.models import Revision
from wagtail_daisIE.tailwindcss.compiler import TailwindCompilationError

from neuromancers_network.core.bootstrap_page import SNAPSHOT_NAME
from neuromancers_network.core.bootstrap_page import SnapshotValidationError
from neuromancers_network.core.bootstrap_page import render_service_status_snapshot

if TYPE_CHECKING:
    from neuromancers_network.core.models import ServiceStatusPage

logger = logging.getLogger(__name__)


class FreezeError(RuntimeError):
    """Raised when the snapshot could not be stored as expected."""


@shared_task
def update_search_index():
    """Rebuild the Wagtail search index."""
    call_command("update_index")


def freeze_service_status_page(
    page: ServiceStatusPage,
    revision: Revision | None = None,
) -> str:
    """Render, validate and store the snapshot, then record the freeze time."""
    from neuromancers_network.core.models import ServiceStatusPage  # noqa: PLC0415

    html = render_service_status_snapshot(page, revision=revision)
    payload = html.encode("utf-8")

    storage = storages["bootstrap"]
    saved_name = storage.save(SNAPSHOT_NAME, ContentFile(payload))
    if saved_name != SNAPSHOT_NAME:
        message = f"unexpected snapshot name: {saved_name!r}"
        raise FreezeError(message)

    ServiceStatusPage.objects.filter(pk=page.pk).update(
        last_frozen_at=timezone.now(),
    )
    return saved_name


@shared_task(bind=True, max_retries=3)
def freeze_service_status_snapshot(
    self,
    page_id: int,
    revision_id: int | None = None,
) -> None:
    """Freeze the published page revision; retry only transient failures."""
    from neuromancers_network.core.models import ServiceStatusPage  # noqa: PLC0415

    try:
        page = ServiceStatusPage.objects.get(pk=page_id)
        revision = Revision.objects.get(pk=revision_id) if revision_id else None
    except ServiceStatusPage.DoesNotExist, Revision.DoesNotExist:
        logger.exception("Bootstrap freeze target no longer exists")
        return

    content_object = revision.content_object if revision is not None else None
    if revision is not None and (
        content_object is None or content_object.pk != page.pk
    ):
        logger.error("Bootstrap freeze revision does not belong to page %s", page_id)
        return

    try:
        freeze_service_status_page(page, revision=revision)
    except SnapshotValidationError:
        logger.exception(
            "Bootstrap snapshot validation failed; previous snapshot retained",
        )
        return
    except FreezeError:
        logger.exception("Bootstrap snapshot storage returned an unexpected name")
        return
    except (TailwindCompilationError, BotoCoreError, ClientError, OSError) as exc:
        countdown = min(10 * (2**self.request.retries), 60)
        raise self.retry(exc=exc, countdown=countdown) from exc


@shared_task
def sync_calendar_connections() -> int:
    """Queue a sync for every due calendar connection."""
    from neuromancers_network.core.calendar_sync.services import sync_due_connections  # noqa: PLC0415

    return sync_due_connections()


@shared_task(bind=True, max_retries=3)
def sync_calendar_connection(self, connection_id: int) -> None:
    """Sync one calendar connection, retrying only transient failures."""
    from neuromancers_network.core.calendar_sync.providers.base import CalendarLinkError  # noqa: PLC0415
    from neuromancers_network.core.calendar_sync.providers.base import ProviderAuthError  # noqa: PLC0415
    from neuromancers_network.core.calendar_sync.providers.base import (  # noqa: PLC0415
        ProviderConfigError,
    )
    from neuromancers_network.core.calendar_sync.providers.base import (  # noqa: PLC0415
        ProviderRateLimitError,
    )
    from neuromancers_network.core.calendar_sync.providers.base import (  # noqa: PLC0415
        ProviderTransientError,
    )
    from neuromancers_network.core.calendar_sync.services import mark_error  # noqa: PLC0415
    from neuromancers_network.core.calendar_sync.services import mark_needs_reauth  # noqa: PLC0415
    from neuromancers_network.core.calendar_sync.services import sync_connection  # noqa: PLC0415

    try:
        sync_connection(connection_id)
    except (ProviderRateLimitError, ProviderTransientError) as exc:
        if self.request.retries >= self.max_retries:
            mark_error(connection_id, "Calendar sync failed after several attempts.")
            return
        raise self.retry(
            exc=exc,
            countdown=min(300, 30 * 2**self.request.retries),
        ) from exc
    except ProviderAuthError:
        mark_needs_reauth(connection_id)
    except CalendarLinkError:
        mark_needs_reauth(connection_id)
    except ProviderConfigError:
        mark_error(connection_id, "Calendar sync is not configured correctly.")
    except Exception:
        logger.exception("Calendar sync failed for connection %s", connection_id)
        mark_error(connection_id, "Calendar sync failed.")


@shared_task
def prune_calendar_data() -> tuple[int, int]:
    """Remove old busy blocks and resolved conflicts outside retention."""
    from neuromancers_network.core.calendar_sync.services import (  # noqa: PLC0415
        prune_calendar_data as prune,
    )

    return prune()
