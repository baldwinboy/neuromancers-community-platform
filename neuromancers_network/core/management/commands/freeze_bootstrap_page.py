"""Rebuild or inspect the private bootstrap snapshot."""

from __future__ import annotations

import logging

from botocore.exceptions import BotoCoreError
from botocore.exceptions import ClientError
from django.core.files.storage import storages
from django.core.management import BaseCommand
from django.core.management import CommandError
from django.utils import timezone

from neuromancers_network.core.bootstrap_page import SNAPSHOT_NAME
from neuromancers_network.core.models import ServiceStatusPage
from neuromancers_network.core.tasks import freeze_service_status_page

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Rebuild the /status/ bootstrap snapshot or print its status."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--page-id",
            type=int,
            default=None,
            help="ServiceStatusPage id. Defaults to the first live page.",
        )
        parser.add_argument(
            "--status",
            action="store_true",
            help="Print the current page and snapshot metadata without rebuilding.",
        )

    def handle(self, *args, **options) -> None:
        page = self._get_page(options["page_id"])
        if options["status"]:
            self._print_status(page)
            return

        try:
            freeze_service_status_page(page)
        except Exception as exc:  # command boundary: report the failure
            raise CommandError(str(exc)) from exc

        self.stdout.write(
            self.style.SUCCESS(f"Snapshot rebuilt from page {page.pk}."),
        )

    def _get_page(self, page_id: int | None) -> ServiceStatusPage:
        if page_id is not None:
            try:
                return ServiceStatusPage.objects.get(pk=page_id)
            except ServiceStatusPage.DoesNotExist as exc:
                message = f"No ServiceStatusPage with id {page_id}."
                raise CommandError(message) from exc

        page = ServiceStatusPage.objects.live().first()
        if page is None:
            message = "No live ServiceStatusPage found."
            raise CommandError(message)
        return page

    def _print_status(self, page: ServiceStatusPage) -> None:
        self.stdout.write(f"page_id: {page.pk}")
        self.stdout.write(f"title: {page.title}")
        self.stdout.write(f"last_frozen_at: {self._format(page.last_frozen_at)}")

        storage = storages["bootstrap"]
        try:
            exists = storage.exists(SNAPSHOT_NAME)
        except BotoCoreError, ClientError, OSError:
            logger.warning("Could not check bootstrap snapshot", exc_info=True)
            self.stdout.write("snapshot_modified: unavailable")
            self.stdout.write("snapshot_bytes: unavailable")
            return

        if not exists:
            self.stdout.write("snapshot_modified: missing")
            self.stdout.write("snapshot_bytes: 0")
            return

        modified = storage.get_modified_time(SNAPSHOT_NAME)
        size = storage.size(SNAPSHOT_NAME)
        self.stdout.write(f"snapshot_modified: {self._format(modified)}")
        self.stdout.write(f"snapshot_bytes: {size}")

    @staticmethod
    def _format(value) -> str:
        if value is None:
            return "never"
        if timezone.is_naive(value):
            value = timezone.make_aware(value)
        return timezone.localtime(value).isoformat()
