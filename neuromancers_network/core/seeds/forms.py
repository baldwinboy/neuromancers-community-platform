"""Seeded forms.

Field definitions and form-page bodies move here in SEED-7 and SEED-8. Until
then the contact page fields live with the other page seeding.
"""

from __future__ import annotations


def seed_forms(*, force: bool = False) -> None:
    """Create or update the seeded form pages and their fields."""
    from neuromancers_network.core.seeds.pages import seed_pages  # noqa: PLC0415

    seed_pages(force=force)
