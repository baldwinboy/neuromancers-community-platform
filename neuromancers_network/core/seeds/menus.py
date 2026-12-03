"""Seeded navigation and footer menus.

``SEED-9`` moves the menu builders out of ``seed_pages`` into this module.
"""

from __future__ import annotations


def seed_menus(*, force: bool = False) -> None:
    """Create or update the Main navigation and Footer menus."""
    from neuromancers_network.core.seeds.pages import seed_pages  # noqa: PLC0415

    seed_pages(force=force)
