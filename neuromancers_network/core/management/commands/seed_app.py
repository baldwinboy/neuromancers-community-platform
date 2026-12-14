"""Seed every piece of code-owned application content."""

from __future__ import annotations

from django.core.management.base import BaseCommand
from django.core.management.base import CommandError

from neuromancers_network.core.seeds.content import ContentSeedError
from neuromancers_network.core.seeds.content import seed_app


class Command(BaseCommand):
    help = (
        "Converge code-owned pages, forms, themes, feeds, menus, errors, "
        "cookies, auth pages, help, dashboard and email templates."
    )

    def handle(self, *args, **options) -> None:
        try:
            seed_app()
        except ContentSeedError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(self.style.SUCCESS("Application content seeded."))
