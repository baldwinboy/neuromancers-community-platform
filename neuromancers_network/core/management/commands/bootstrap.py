"""Run production bootstrap work outside the web container."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING

from django.conf import settings
from django.core.management import BaseCommand
from django.core.management import call_command

from neuromancers_network.core.bootstrap_state import BootstrapPhase
from neuromancers_network.core.bootstrap_state import write_status

if TYPE_CHECKING:
    from collections.abc import Callable

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Apply migrations, ensure the superuser, and seed code-owned content."

    state_dir: Path
    revision: str

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--phase-only",
            choices=("migrate", "seed"),
            help=(
                "Run a single bootstrap phase, then exit. Used by the init "
                "script to bound per-process memory: migrate and seed run in "
                "separate processes so their peak RSS never overlaps."
            ),
        )

    def handle(self, *args, **options) -> None:
        self.state_dir = Path(settings.BOOTSTRAP_STATE_DIR)
        self.revision = settings.GIT_COMMIT_SHA

        phase_only = options.get("phase_only")
        if phase_only is None:
            self._run_phase(
                BootstrapPhase.MIGRATING,
                BootstrapPhase.FAILED_MIGRATE,
                lambda: call_command("migrate", interactive=False),
            )
            self._run_phase(
                BootstrapPhase.SEEDING,
                BootstrapPhase.FAILED_BOOTSTRAP,
                self._seed,
            )
        elif phase_only == "migrate":
            self._run_phase(
                BootstrapPhase.MIGRATING,
                BootstrapPhase.FAILED_MIGRATE,
                lambda: call_command("migrate", interactive=False),
            )
        elif phase_only == "seed":
            self._run_phase(
                BootstrapPhase.SEEDING,
                BootstrapPhase.FAILED_BOOTSTRAP,
                self._seed,
            )
        else:  # pragma: no cover - argparse restricts the choice
            self.stderr.write(f"Unknown phase: {phase_only!r}")
            raise SystemExit(2)

        # ``COMPLETE`` marks the full pipeline finished. The flagless run and a
        # ``--phase-only seed`` run both finish the bootstrap; a
        # ``--phase-only migrate`` run is only the first phase and must not
        # mark it complete.
        if phase_only != "migrate":
            write_status(self.state_dir, self.revision, BootstrapPhase.COMPLETE)
            self.stdout.write(self.style.SUCCESS("Bootstrap complete."))

    def _seed(self) -> None:
        # One code-owned pipeline for local startup, bootstrap and reset. Detail
        # pages and menus exist before the administrator account is created.
        call_command("seed_app")
        call_command("ensure_superuser", require=True)

    def _run_phase(
        self,
        phase: BootstrapPhase,
        failure_phase: BootstrapPhase,
        action: Callable[[], object],
    ) -> None:
        write_status(self.state_dir, self.revision, phase)
        self.stdout.write(f"Bootstrap phase: {phase.value}")
        try:
            action()
        except Exception:
            logger.exception("Bootstrap failed during %s", phase.value)
            try:
                write_status(self.state_dir, self.revision, failure_phase)
            except OSError:
                logger.exception("Could not persist bootstrap failure state")
            raise
