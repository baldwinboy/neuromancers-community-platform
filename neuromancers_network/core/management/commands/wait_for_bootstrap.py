"""Block Celery startup until the production bootstrap completes."""

from __future__ import annotations

import time

from django.conf import settings
from django.core.management import BaseCommand
from django.core.management.base import CommandError

from neuromancers_network.core.bootstrap_state import BootstrapPhase
from neuromancers_network.core.bootstrap_state import current_status

POLL_INTERVAL_SECONDS = 2.0
LOG_INTERVAL_SECONDS = 30.0
FAILED_PHASES = frozenset(
    {BootstrapPhase.FAILED_MIGRATE, BootstrapPhase.FAILED_BOOTSTRAP},
)


class Command(BaseCommand):
    help = "Block Celery startup until the production bootstrap completes."

    def handle(self, *args, **options) -> None:
        if not settings.BOOTSTRAP_GATE_ENABLED:
            return

        timeout = float(settings.BOOTSTRAP_WAIT_TIMEOUT_SECONDS)
        deadline = time.monotonic() + timeout
        last_phase: BootstrapPhase | None = None
        last_log = 0.0
        while True:
            status = current_status()
            if status.phase is BootstrapPhase.COMPLETE:
                self.stdout.write(
                    self.style.SUCCESS("Bootstrap complete; starting Celery."),
                )
                return
            if status.phase in FAILED_PHASES:
                message = (
                    "Bootstrap failed "
                    f"(phase={status.phase.value}, revision={status.revision})."
                )
                raise CommandError(message)

            now = time.monotonic()
            if now >= deadline:
                message = (
                    "Bootstrap did not complete within "
                    f"{timeout:.0f} seconds "
                    f"(phase={status.phase.value}, revision={status.revision})."
                )
                raise CommandError(message)

            if status.phase is not last_phase or now - last_log >= LOG_INTERVAL_SECONDS:
                self.stderr.write(
                    "Waiting for bootstrap "
                    f"(phase={status.phase.value}, revision={status.revision}).",
                )
                last_phase = status.phase
                last_log = now

            time.sleep(POLL_INTERVAL_SECONDS)
