from celery import shared_task

from neuromancers_network.moderation.export import build_export_file
from neuromancers_network.moderation.export import sweep_data_exports as sweep_exports
from neuromancers_network.moderation.identity import sweep_deleted_identities
from neuromancers_network.moderation.models import DataExportRequest
from neuromancers_network.moderation.services import purge_due_accounts


@shared_task
def purge_due_account_deletions() -> int:
    """Anonymise accounts whose deletion grace period has elapsed."""
    return purge_due_accounts()


@shared_task
def sweep_expired_deleted_identities() -> int:
    """Delete re-registration cooldown records once they have expired."""
    return sweep_deleted_identities()


@shared_task
def build_data_export(export_id: int) -> None:
    """Render a queued data export to a file."""
    export_request = DataExportRequest.objects.filter(pk=export_id).first()
    if export_request is None:
        return
    build_export_file(export_request)


@shared_task
def sweep_data_exports() -> int:
    """Retry stale data exports and purge expired ones."""
    return sweep_exports()


@shared_task
def purge_expired_moderation_records() -> int:
    """Apply the admin-configured IP-ban and audit retention windows."""
    from datetime import timedelta  # noqa: PLC0415

    from django.utils import timezone  # noqa: PLC0415

    from neuromancers_network.core.models import AccountAuditLog  # noqa: PLC0415

    from .models import BanSettings  # noqa: PLC0415
    from .models import IPBan  # noqa: PLC0415

    now = timezone.now()
    settings_obj = BanSettings.load()
    ip_cutoff = now - timedelta(days=settings_obj.ip_ban_retention_days)
    audit_cutoff = now - timedelta(days=settings_obj.audit_retention_days)
    bans_deleted, _ = IPBan.objects.filter(
        expires_at__isnull=False,
        expires_at__lt=ip_cutoff,
    ).delete()
    audits_deleted, _ = AccountAuditLog.objects.filter(
        created_at__lt=audit_cutoff,
    ).delete()
    return bans_deleted + audits_deleted
