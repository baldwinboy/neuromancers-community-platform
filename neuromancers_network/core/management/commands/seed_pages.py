"""Seed the page tree, feeds, menus and detail templates.

The implementation lives in :mod:`neuromancers_network.core.seeds.pages`; this
command only exposes it. Idempotent: existing content is left untouched unless
``--force`` is passed.
"""

from __future__ import annotations

from django.core.management.base import BaseCommand

from neuromancers_network.core.seeds.pages import seed_pages


class Command(BaseCommand):
    help = "Seed pages, navigation, feeds and detail templates (idempotent)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--force",
            action="store_true",
            help="Overwrite existing content with the seed values.",
        )

    def handle(self, *args, **options):
        seed_pages(force=options["force"])
        self.stdout.write(
            self.style.SUCCESS("Pages, navigation, feeds and templates seeded."),
        )
