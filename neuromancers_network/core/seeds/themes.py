"""Seeded themes.

``SEED-4`` replaces the placeholder with a loader for the committed theme
fixture. Until then this module states the contract so ``seed_content`` can run
the themes-first step without hard-coding an import path.
"""

from __future__ import annotations


def seed_themes(*, force: bool = False) -> None:
    """Create or update the seeded DaisyUI themes.

    ``force`` rewrites existing rows; without it the seeder only fills gaps.
    """
    reason = "Theme seeding lands in SEED-4 once the theme fixture is extracted."
    raise NotImplementedError(reason)
