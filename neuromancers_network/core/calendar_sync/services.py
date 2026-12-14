"""Calendar connection, sync and conflict orchestration."""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import logging
import secrets
from urllib.parse import urlsplit

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from neuromancers_network.core.audit import record_audit
from neuromancers_network.core.calendar_sync.constants import (
    CALENDAR_CONFLICT_COOLDOWN_HOURS,
)
from neuromancers_network.core.calendar_sync.constants import CALENDAR_RETENTION_DAYS
from neuromancers_network.core.calendar_sync.constants import CALENDAR_SYNC_PAST_DAYS
from neuromancers_network.core.calendar_sync.constants import OAUTH_STATE_TTL_SECONDS
from neuromancers_network.core.calendar_sync.constants import (
    OAUTH_TOKEN_REFRESH_LEEWAY_SECONDS,
)
from neuromancers_network.core.calendar_sync.http import normalize_public_url
from neuromancers_network.core.calendar_sync.http import validate_public_host
from neuromancers_network.core.calendar_sync.providers import apple
from neuromancers_network.core.calendar_sync.providers import google
from neuromancers_network.core.calendar_sync.providers import microsoft
from neuromancers_network.core.calendar_sync.providers.base import CalendarLinkError
from neuromancers_network.core.calendar_sync.providers.base import (
    CalendarOAuthStateError,
)
from neuromancers_network.core.calendar_sync.providers.base import ProviderConfigError
from neuromancers_network.core.models import CalendarBusyBlock
from neuromancers_network.core.models import CalendarConflict
from neuromancers_network.core.models import CalendarConflictStatus
from neuromancers_network.core.models import CalendarConnection
from neuromancers_network.core.models import CalendarConnectionStatus
from neuromancers_network.core.models import CalendarProvider
from neuromancers_network.core.models import IntegrationSettings
from neuromancers_network.inbox.events import emit
from neuromancers_network.inbox.models import NotificationEventLog
from neuromancers_network.inbox.payloads import calendar_conflict_payload
from neuromancers_network.meetings.models import MeetingRequest
from neuromancers_network.meetings.models import MeetingRequestStatus
from neuromancers_network.meetings.models import MeetingType

logger = logging.getLogger(__name__)

_PROVIDERS = {
    CalendarProvider.GOOGLE: google,
    CalendarProvider.MICROSOFT: microsoft,
    CalendarProvider.APPLE: apple,
}


def _provider_module(provider: str):
    try:
        key = CalendarProvider(provider)
    except ValueError as exc:
        message = "Unknown calendar provider"
        raise ProviderConfigError(message) from exc
    return _PROVIDERS[key]


def _state_key(state: str) -> str:
    return f"calendar.oauth.state:{state}"


def _new_pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        .rstrip(b"=")
        .decode()
    )
    return verifier, challenge


def _oauth_configured(settings_obj: IntegrationSettings, provider: str) -> bool:
    if provider == CalendarProvider.GOOGLE:
        return settings_obj.google_calendar_configured
    if provider == CalendarProvider.MICROSOFT:
        return settings_obj.microsoft_calendar_configured
    return False


def begin_oauth(provider: str, request) -> str:
    """Store single-use OAuth state and return the provider authorisation URL."""
    settings_obj = IntegrationSettings.load(request)
    if not settings_obj.calendar_sync_enabled:
        message = "Calendar sync is turned off."
        raise ProviderConfigError(message)
    if not _oauth_configured(settings_obj, provider):
        message = "This calendar provider is not configured."
        raise ProviderConfigError(message)
    module = _provider_module(provider)
    state = secrets.token_urlsafe(32)
    verifier, challenge = _new_pkce_pair()
    cache.set(
        _state_key(state),
        {
            "user_id": request.user.pk,
            "provider": provider,
            "code_verifier": verifier,
        },
        OAUTH_STATE_TTL_SECONDS,
    )
    redirect_uri = request.build_absolute_uri(
        reverse(f"calendar_connect_{provider}_callback"),
    )
    return module.authorization_url(
        settings_obj,
        state=state,
        code_challenge=challenge,
        redirect_uri=redirect_uri,
    )


def _consume_oauth_state(provider: str, request, state: str) -> dict:
    key = _state_key(state or "")
    payload = cache.get(key)
    cache.delete(key)
    if not payload:
        message = "This connection request has expired. Please try again."
        raise CalendarOAuthStateError(message)
    if payload.get("provider") != provider:
        message = "This connection request is not valid for this provider."
        raise CalendarOAuthStateError(message)
    if payload.get("user_id") != request.user.pk:
        message = "This connection request belongs to another member."
        raise CalendarOAuthStateError(message)
    return payload


def cancel_oauth(provider: str, request, *, state: str) -> None:
    """Consume an OAuth state when the member cancels or denies consent."""
    _consume_oauth_state(provider, request, state)


def complete_oauth(provider: str, request, *, code: str, state: str):
    """Exchange an OAuth code, store encrypted tokens and return the connection."""
    settings_obj = IntegrationSettings.load(request)
    if not settings_obj.calendar_sync_enabled:
        message = "Calendar sync is turned off."
        raise ProviderConfigError(message)
    payload = _consume_oauth_state(provider, request, state)
    module = _provider_module(provider)
    redirect_uri = request.build_absolute_uri(
        reverse(f"calendar_connect_{provider}_callback"),
    )
    tokens = module.exchange_code(
        settings_obj,
        code=code,
        code_verifier=payload["code_verifier"],
        redirect_uri=redirect_uri,
    )
    account_email = module.fetch_account_email(tokens)
    with transaction.atomic():
        connection, _created = CalendarConnection.objects.update_or_create(
            user=request.user,
            provider=provider,
            defaults={
                "status": CalendarConnectionStatus.ACTIVE,
                "account_email": account_email,
                "access_token": tokens.access_token,
                "refresh_token": tokens.refresh_token,
                "token_expires_at": tokens.expires_at,
                "public_feed_url": "",
                "last_error": "",
            },
        )
        connection.busy_blocks.all().delete()
        record_audit(
            action="calendar.connection.connect",
            actor=request.user,
            user=request.user,
            request=request,
            event_type="calendar_connection",
            changes={"provider": provider, "account_email": account_email},
        )
    return connection


def _safe_error(exc: Exception) -> str:
    """Return a short, non-secret error for member-facing storage."""
    message = str(exc).strip() or "Calendar sync failed."
    return message[:255]


def mark_needs_reauth(connection_id: int) -> None:
    CalendarConnection.objects.filter(pk=connection_id).update(
        status=CalendarConnectionStatus.NEEDS_REAUTH,
        last_error="Reconnect this calendar to continue syncing.",
        updated_at=timezone.now(),
    )


def mark_error(connection_id: int, message: str) -> None:
    CalendarConnection.objects.filter(pk=connection_id).update(
        status=CalendarConnectionStatus.ERROR,
        last_error=message[:255],
        updated_at=timezone.now(),
    )


def connect_public_calendar(user, raw_url: str) -> CalendarConnection:
    """Validate, fetch and store a public Apple Calendar link."""
    settings_obj = IntegrationSettings.load()
    if not settings_obj.calendar_sync_enabled:
        message = "Calendar sync is turned off."
        raise ProviderConfigError(message)
    existing = CalendarConnection.objects.filter(
        user=user,
        provider=CalendarProvider.APPLE,
    ).first()
    now = timezone.now()
    try:
        normalized = normalize_public_url(raw_url)
        host = urlsplit(normalized).hostname
        if not host:
            message = "That calendar link has no host."
            raise CalendarLinkError(message)  # noqa: TRY301
        validate_public_host(host)
        body = apple.fetch_calendar_bytes(normalized)
        profile = getattr(user, "user_profile", None)
        timezone_name = getattr(profile, "timezone", "") or "UTC"
        window_end = now + dt.timedelta(
            days=settings_obj.calendar_conflict_horizon_days,
        )
        blocks = apple.parse_busy_blocks(
            body,
            user_timezone=timezone_name,
            window_start=now - dt.timedelta(days=CALENDAR_SYNC_PAST_DAYS),
            window_end=window_end,
        )
    except CalendarLinkError as exc:
        if existing is not None and existing.status == CalendarConnectionStatus.ACTIVE:
            raise
        connection, _created = CalendarConnection.objects.update_or_create(
            user=user,
            provider=CalendarProvider.APPLE,
            defaults={
                "status": CalendarConnectionStatus.NEEDS_REAUTH,
                "public_feed_url": raw_url,
                "last_error": _safe_error(exc),
            },
        )
        connection.busy_blocks.all().delete()
        return connection

    with transaction.atomic():
        connection, _created = CalendarConnection.objects.update_or_create(
            user=user,
            provider=CalendarProvider.APPLE,
            defaults={
                "status": CalendarConnectionStatus.ACTIVE,
                "account_email": "",
                "access_token": "",
                "refresh_token": "",
                "token_expires_at": None,
                "public_feed_url": normalized,
                "last_synced_at": now,
                "last_sync_requested_at": None,
                "last_error": "",
            },
        )
        connection.busy_blocks.all().delete()
        _upsert_blocks(connection, blocks, now=now)
        record_audit(
            action="calendar.connection.connect",
            actor=user,
            user=user,
            event_type="calendar_connection",
            changes={"provider": CalendarProvider.APPLE},
        )
    return connection


def disconnect_connection(
    connection: CalendarConnection,
    *,
    request=None,
    actor=None,
) -> None:
    """Best-effort remote revocation, then always delete the local connection."""
    user = actor or connection.user
    if connection.provider == CalendarProvider.GOOGLE:
        try:
            google.revoke(connection)
        except Exception:  # noqa: BLE001 - revoke is best effort
            logger.warning(
                "Remote Google Calendar revoke failed for connection %s",
                connection.pk,
            )
    elif connection.provider == CalendarProvider.MICROSOFT:
        try:
            microsoft.revoke(connection)
        except Exception:  # noqa: BLE001 - revoke is best effort
            logger.warning(
                "Remote Microsoft Calendar revoke failed for connection %s",
                connection.pk,
            )
    with transaction.atomic():
        record_audit(
            action="calendar.connection.disconnect",
            actor=user,
            user=connection.user,
            request=request,
            event_type="calendar_connection",
            changes={"provider": connection.provider},
        )
        connection.delete()


def _needs_refresh(connection: CalendarConnection, now: dt.datetime) -> bool:
    if not connection.refresh_token:
        return False
    if connection.token_expires_at is None:
        return True
    return connection.token_expires_at <= now + dt.timedelta(
        seconds=OAUTH_TOKEN_REFRESH_LEEWAY_SECONDS,
    )


def _refresh_connection(connection_id: int, *, now: dt.datetime) -> CalendarConnection:
    with transaction.atomic():
        connection = CalendarConnection.objects.select_for_update().get(
            pk=connection_id,
        )
        if _needs_refresh(connection, now):
            module = _provider_module(connection.provider)
            settings_obj = IntegrationSettings.load()
            tokens = module.refresh(
                settings_obj,
                refresh_token=connection.refresh_token,
            )
            connection.access_token = tokens.access_token
            connection.refresh_token = tokens.refresh_token or connection.refresh_token
            connection.token_expires_at = tokens.expires_at
            connection.save(
                update_fields=[
                    "access_token",
                    "refresh_token",
                    "token_expires_at",
                    "updated_at",
                ],
            )
        return connection


def _upsert_blocks(
    connection: CalendarConnection,
    windows,
    *,
    now: dt.datetime,
) -> None:
    windows_by_key = {
        (window.provider_event_id, window.start, window.end): window
        for window in windows
    }
    existing = list(
        CalendarBusyBlock.objects.filter(
            connection=connection,
            start__lt=now
            + dt.timedelta(
                days=IntegrationSettings.load().calendar_conflict_horizon_days,
            ),
            end__gt=now - dt.timedelta(days=CALENDAR_SYNC_PAST_DAYS),
        ),
    )
    CalendarBusyBlock.objects.bulk_create(
        [
            CalendarBusyBlock(
                connection=connection,
                provider_event_id=window.provider_event_id,
                start=window.start,
                end=window.end,
                is_all_day=window.is_all_day,
                availability=window.availability,
                updated_at=now,
            )
            for window in windows_by_key.values()
        ],
        update_conflicts=True,
        unique_fields=["connection", "provider_event_id", "start", "end"],
        update_fields=["is_all_day", "availability", "updated_at"],
        batch_size=500,
    )
    stale_ids = [
        block.pk
        for block in existing
        if (block.provider_event_id, block.start, block.end) not in windows_by_key
    ]
    CalendarBusyBlock.objects.filter(pk__in=stale_ids).delete()


def sync_due_connections(*, now: dt.datetime | None = None) -> int:
    now = now or timezone.now()
    settings_obj = IntegrationSettings.load()
    if not settings_obj.calendar_sync_enabled:
        return 0
    cutoff = now - dt.timedelta(minutes=settings_obj.calendar_sync_interval_minutes)
    connections = CalendarConnection.objects.filter(
        status__in=[
            CalendarConnectionStatus.ACTIVE,
            CalendarConnectionStatus.ERROR,
        ],
        user__is_active=True,
        user__deactivated_at__isnull=True,
    ).filter(Q(last_synced_at__isnull=True) | Q(last_synced_at__lt=cutoff))
    count = 0
    for pk in connections.values_list("pk", flat=True):
        try:
            from neuromancers_network.core.tasks import sync_calendar_connection  # noqa: PLC0415

            sync_calendar_connection.delay(pk)
        except Exception:
            logger.exception("Could not queue calendar sync for connection %s", pk)
        count += 1
    return count


def sync_connection(connection_id: int, *, now: dt.datetime | None = None) -> None:
    now = now or timezone.now()
    settings_obj = IntegrationSettings.load()
    if not settings_obj.calendar_sync_enabled:
        return
    connection = (
        CalendarConnection.objects.select_related("user")
        .filter(
            pk=connection_id,
            user__is_active=True,
            user__deactivated_at__isnull=True,
        )
        .first()
    )
    if connection is None:
        return
    if connection.is_oauth:
        connection = _refresh_connection(connection_id, now=now)
    if connection.provider == CalendarProvider.APPLE and not connection.public_feed_url:
        message = "This public calendar has no saved link."
        raise ProviderConfigError(message)
    module = _provider_module(connection.provider)
    window_start = now - dt.timedelta(days=CALENDAR_SYNC_PAST_DAYS)
    window_end = now + dt.timedelta(days=settings_obj.calendar_conflict_horizon_days)
    windows = module.fetch_busy_blocks(
        connection,
        window_start=window_start,
        window_end=window_end,
    )
    with transaction.atomic():
        _upsert_blocks(connection, windows, now=now)
        connection.last_synced_at = now
        connection.last_error = ""
        connection.status = CalendarConnectionStatus.ACTIVE
        connection.save(
            update_fields=[
                "last_synced_at",
                "last_error",
                "status",
                "updated_at",
            ],
        )
    detect_calendar_conflicts(connection, now=now)


def prune_calendar_data(*, now: dt.datetime | None = None) -> tuple[int, int]:
    now = now or timezone.now()
    cutoff = now - dt.timedelta(days=CALENDAR_RETENTION_DAYS)
    blocks, _block_rows = CalendarBusyBlock.objects.filter(end__lt=cutoff).delete()
    conflicts, _conflict_rows = CalendarConflict.objects.filter(
        status=CalendarConflictStatus.RESOLVED,
        resolved_at__lt=cutoff,
    ).delete()
    return blocks, conflicts


def _absolute_url(path: str) -> str:
    from wagtail.models import Site  # noqa: PLC0415

    site = Site.objects.filter(is_default_site=True).first() or Site.objects.first()
    root = getattr(site, "root_url", "") if site is not None else ""
    if not root:
        root = getattr(settings, "WAGTAILADMIN_BASE_URL", "") or ""
    return f"{root.rstrip('/')}{path}" if root else path


def session_window(session: MeetingRequest) -> tuple[dt.datetime, dt.datetime] | None:
    meeting = session.meeting
    if meeting.meeting_type == MeetingType.GROUP:
        start = meeting.scheduled_at
        duration = meeting.duration_minutes
    else:
        start = session.requested_start_time or meeting.scheduled_at
        duration = session.requested_duration_minutes or meeting.duration_minutes
    if start is None or not duration or duration <= 0:
        return None
    end = start + dt.timedelta(minutes=duration)
    return (start, end) if end > start else None


def detect_calendar_conflicts(  # noqa: C901, PLR0912, PLR0915
    connection: CalendarConnection,
    *,
    now: dt.datetime | None = None,
) -> int:
    """Create, resolve and notify conflicts for one connection."""
    now = now or timezone.now()
    settings_obj = IntegrationSettings.load()
    window_start = now - dt.timedelta(days=CALENDAR_SYNC_PAST_DAYS)
    window_end = now + dt.timedelta(days=settings_obj.calendar_conflict_horizon_days)
    blocks = list(
        connection.busy_blocks.filter(
            start__lt=window_end,
            end__gt=window_start,
        ).exclude(is_all_day=True),
    )
    sessions = list(
        MeetingRequest.objects.filter(
            Q(support_seeker=connection.user) | Q(meeting__peer=connection.user),
            status__in=[
                MeetingRequestStatus.APPROVED,
                MeetingRequestStatus.PAID,
            ],
        ).select_related("meeting"),
    )
    existing = list(
        CalendarConflict.objects.filter(connection=connection).select_related(
            "meeting_request",
        ),
    )
    by_pair = {
        (conflict.meeting_request_id, conflict.busy_block_id): conflict
        for conflict in existing
    }
    active_pairs: set[tuple[int, int]] = set()
    to_create: list[CalendarConflict] = []
    to_update: list[CalendarConflict] = []
    cooldown = dt.timedelta(hours=CALENDAR_CONFLICT_COOLDOWN_HOURS)

    for session in sessions:
        window = session_window(session)
        if window is None:
            continue
        start, end = window
        for block in blocks:
            if not (start < block.end and block.start < end):
                continue
            active_pairs.add((session.pk, block.pk))
            overlap_start = max(start, block.start)
            overlap_end = min(end, block.end)
            base_ref = f"calendar.conflict.{session.pk}.{connection.pk}"
            conflict = by_pair.get((session.pk, block.pk))
            if conflict is None:
                to_create.append(
                    CalendarConflict(
                        user=connection.user,
                        meeting_request=session,
                        connection=connection,
                        busy_block=block,
                        status=CalendarConflictStatus.OPEN,
                        overlap_start=overlap_start,
                        overlap_end=overlap_end,
                        event_ref=base_ref,
                    ),
                )
                continue
            if conflict.status == CalendarConflictStatus.DISMISSED:
                continue
            if conflict.status == CalendarConflictStatus.RESOLVED:
                if conflict.resolved_at is not None and (
                    now - conflict.resolved_at < cooldown
                ):
                    continue
                resolved_at = conflict.resolved_at
                conflict.status = CalendarConflictStatus.OPEN
                conflict.resolved_at = None
                conflict.notified_at = None
                if resolved_at is not None:
                    conflict.event_ref = f"{base_ref}.{int(resolved_at.timestamp())}"
            conflict.overlap_start = overlap_start
            conflict.overlap_end = overlap_end
            conflict.updated_at = now
            to_update.append(conflict)

    for conflict in existing:
        if conflict.status == CalendarConflictStatus.DISMISSED:
            continue
        if (conflict.meeting_request_id, conflict.busy_block_id) in active_pairs:
            continue
        if conflict.status == CalendarConflictStatus.RESOLVED:
            continue
        conflict.status = CalendarConflictStatus.RESOLVED
        conflict.resolved_at = now
        conflict.updated_at = now
        to_update.append(conflict)

    if to_create:
        CalendarConflict.objects.bulk_create(to_create, ignore_conflicts=True)
    if to_update:
        CalendarConflict.objects.bulk_update(
            to_update,
            [
                "status",
                "overlap_start",
                "overlap_end",
                "notified_at",
                "resolved_at",
                "event_ref",
                "updated_at",
            ],
        )

    open_conflicts = list(
        CalendarConflict.objects.filter(
            connection=connection,
            status=CalendarConflictStatus.OPEN,
            notified_at__isnull=True,
        ).select_related("meeting_request", "meeting_request__meeting"),
    )
    by_session: dict[int, list[CalendarConflict]] = {}
    for conflict in open_conflicts:
        by_session.setdefault(conflict.meeting_request_id, []).append(conflict)
    for conflicts in by_session.values():
        ref = conflicts[0].event_ref
        if not ref:
            continue
        if NotificationEventLog.objects.filter(
            event_type="calendar_conflict",
            event_ref=ref,
        ).exists():
            continue
        session = conflicts[0].meeting_request
        payload = calendar_conflict_payload(
            user=connection.user,
            session=session,
            connection=connection,
            conflicts=conflicts,
            dashboard_url=_absolute_url(reverse("calendar_management")),
        )
        emit("calendar_conflict", payload=payload, event_ref=ref)
        CalendarConflict.objects.filter(
            pk__in=[conflict.pk for conflict in conflicts],
        ).update(notified_at=now, updated_at=now)

    return len(to_create) + len(to_update)
