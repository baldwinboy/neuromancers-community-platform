from __future__ import annotations

import logging

from celery import shared_task
from django.core.management import call_command

logger = logging.getLogger(__name__)


@shared_task
def update_search_index():
    """Rebuild the Wagtail search index."""
    call_command("update_index")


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
