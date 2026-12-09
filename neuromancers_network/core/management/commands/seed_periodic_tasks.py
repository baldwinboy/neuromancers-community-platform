"""Seed the code-owned Celery Beat schedule."""

from __future__ import annotations

from django.core.management.base import BaseCommand

from neuromancers_network.core.seeds.periodic_tasks import seed_periodic_tasks


class Command(BaseCommand):
    help = "Seed the code-owned Celery Beat schedule (idempotent)."

    def handle(self, *args, **options) -> None:
        seed_periodic_tasks()
        self.stdout.write(self.style.SUCCESS("Periodic tasks seeded."))
