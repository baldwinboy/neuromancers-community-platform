"""Wipe and reseed all code-owned Wagtail/DaisIE content.

This is destructive. It removes the page tree below the home page, every feed,
menu, theme, help row, allauth page override, error page, cookie registry row and
reusable block, then reseeds in the documented order.

It never touches users, profiles, meetings, bookings, refunds, reviews, payments,
notifications, calendar tokens, settings, media, peer applications or support
tickets.
"""

from __future__ import annotations

from django.core.management.base import BaseCommand
from django.core.management.base import CommandError
from django.db import transaction

from neuromancers_network.core.seeds.content import ContentSeedError
from neuromancers_network.core.seeds.content import finalize_reset
from neuromancers_network.core.seeds.content import plan_wipe
from neuromancers_network.core.seeds.content import seed_app
from neuromancers_network.core.seeds.content import wipe_content


class Command(BaseCommand):
    help = "Wipe and reseed all code-owned Wagtail/DaisIE content (destructive)."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Report the models and counts a reset would remove.",
        )
        parser.add_argument(
            "--yes",
            action="store_true",
            help="Confirm the destructive run.",
        )

    def handle(self, *args, **options) -> None:
        dry_run = options["dry_run"]
        confirmed = options["yes"]

        if dry_run and confirmed:
            message = "Use either --dry-run or --yes, not both."
            raise CommandError(message)

        plan = plan_wipe()

        if dry_run or not confirmed:
            self._report(plan)
        if dry_run:
            return
        if not confirmed:
            message = "Refusing to delete content without --yes."
            raise CommandError(message)

        self.stdout.write("Wiping and reseeding content...")
        try:
            with transaction.atomic():
                wipe_content()
                seed_app()
                finalize_reset()
        except ContentSeedError as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(self.style.SUCCESS("Content reset."))

    def _report(self, plan: dict[str, int]) -> None:
        if not plan:
            self.stdout.write("Nothing to remove; the content tree is already empty.")
            return
        self.stdout.write("reset_content would remove:")
        for label, count in plan.items():
            self.stdout.write(f"  {label}: {count}")
