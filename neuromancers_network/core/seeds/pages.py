"""Seeded pages, forms and menus.

``seed_pages`` and ``seed_dashboard`` hold the working implementations until the
rewrite in SEED-6, SEED-7, SEED-8 and SEED-9 moves them here. The lazy imports
below avoid a cycle: the commands already depend on this package.
"""

from __future__ import annotations


def seed_pages(*, force: bool = False) -> None:
    """Create or update the page tree, forms, menus and feeds."""
    from neuromancers_network.core.management.commands.seed_pages import (  # noqa: PLC0415
        seed_pages as _seed_pages,
    )

    _seed_pages(force=force)


def seed_dashboard(*, force: bool = False) -> None:
    """Create or update the Dashboard body and account feeds."""
    from neuromancers_network.core.management.commands.seed_dashboard import (  # noqa: PLC0415
        seed_dashboard as _seed_dashboard,
    )

    _seed_dashboard(force=force)


def seed_forms(*, force: bool = False) -> None:
    """Create or update the seeded form pages and their fields.

    Form seeding is part of :func:`seed_pages` until SEED-7 and SEED-8 split it.
    """
    seed_pages(force=force)
