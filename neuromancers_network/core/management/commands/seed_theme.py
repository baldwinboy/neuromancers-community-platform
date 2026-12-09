"""Seed the DaisyUI themes from the committed fixture."""

from __future__ import annotations

from django.core.management.base import BaseCommand

from neuromancers_network.core.seeds.themes import seed_themes


class Command(BaseCommand):
    help = "Seed the DaisyUI themes from the committed fixture (idempotent)."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--force",
            action="store_true",
            help="Overwrite existing theme rows with the fixture values.",
        )

    def handle(self, *args, **options) -> None:
        seed_themes(force=options["force"])
        self.stdout.write(self.style.SUCCESS("Themes seeded."))
