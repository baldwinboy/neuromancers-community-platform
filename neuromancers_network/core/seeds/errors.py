"""Seeded DaisIE error pages.

``SEED-11`` replaces the placeholder with the snapshot-backed seed. The status
codes are fixed by the DaisIE error handler middleware.
"""

from __future__ import annotations

#: Status code to the page title seeded for it.
ERROR_PAGES: dict[int, str] = {
    400: "Bad request",
    401: "Not authorised",
    403: "Forbidden",
    404: "Page not found",
    429: "Too many requests",
    500: "Something went wrong",
}


def seed_error_pages(*, force: bool = False) -> None:
    """Create or update one ``ErrorPage`` per :data:`ERROR_PAGES` entry.

    ``force`` rewrites existing rows; without it the seeder only fills gaps.
    """
    reason = "Error-page seeding is extracted from 0003_seed_chrome by SEED-11."
    raise NotImplementedError(reason)
