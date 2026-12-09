"""Seed the cookie registry."""

from __future__ import annotations

from django.core.management.base import BaseCommand

from neuromancers_network.core.seeds.cookies import seed_cookies


class Command(BaseCommand):
    help = "Seed the cookie registry (idempotent)."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--force",
            action="store_true",
            help="Overwrite existing cookie rows with the seed values.",
        )

    def handle(self, *args, **options) -> None:
        seed_cookies(force=options["force"])
        self.stdout.write(self.style.SUCCESS("Cookies seeded."))
