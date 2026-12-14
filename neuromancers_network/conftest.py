from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from neuromancers_network.users.tests.factories import UserFactory

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractBaseUser


def pytest_collection_modifyitems(config, items) -> None:
    """Reject external/E2E tests and transactional DB tests."""
    forbidden = [
        item
        for item in items
        if item.get_closest_marker("external") or item.get_closest_marker("e2e")
    ]
    if forbidden:
        node_ids = ", ".join(item.nodeid for item in forbidden)
        message = f"External/E2E tests must not run under pytest: {node_ids}"
        raise pytest.UsageError(message)

    # The session baseline is committed outside per-test transactions. pytest-
    # django flushes transactional/live-server tests between cases, which would
    # erase it. Refuse those tests until the baseline is repopulated for them.
    transactional = []
    for item in items:
        marker = item.get_closest_marker("django_db")
        fixture_names = set(getattr(item, "fixturenames", ()))
        if (
            (marker is not None and marker.kwargs.get("transaction"))
            or "transactional_db" in fixture_names
            or "live_server" in fixture_names
        ):
            transactional.append(item.nodeid)
    if transactional:
        node_ids = ", ".join(transactional)
        message = (
            "Transactional/live-server tests flush the session DB baseline; "
            f"add baseline repopulation before using them: {node_ids}"
        )
        raise pytest.UsageError(message)


@pytest.fixture(scope="session")
def django_db_setup(django_db_setup, django_db_blocker):
    """Create the shared detail-page baseline once after test DB migrations."""
    with django_db_blocker.unblock():
        from neuromancers_network.core.detail_page_structure import (  # noqa: PLC0415
            ensure_detail_page_structure,
        )
        from neuromancers_network.core.seeds.branding import seed_brand_identity  # noqa: PLC0415
        from neuromancers_network.core.seeds.pages import ensure_home_page  # noqa: PLC0415

        home = ensure_home_page()
        seed_brand_identity(home)
        ensure_detail_page_structure(home)


@pytest.fixture(autouse=True)
def _media_storage(settings, tmpdir) -> None:
    settings.MEDIA_ROOT = tmpdir.strpath


@pytest.fixture
def user(db) -> AbstractBaseUser:
    return UserFactory.create()
