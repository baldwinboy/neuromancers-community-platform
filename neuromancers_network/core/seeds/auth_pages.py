"""Seeded allauth page overrides.

``SEED-11`` fills this module from the snapshot-backed seed. It exists now so
``seed_content`` can call every step in the documented order.
"""

from __future__ import annotations


def seed_auth_pages(*, force: bool = False) -> None:
    """Create or update the ``AllauthPageOverride`` rows.

    ``force`` rewrites existing rows; without it the seeder only fills gaps.
    """
    reason = "Allauth page overrides are seeded by SEED-11."
    raise NotImplementedError(reason)
