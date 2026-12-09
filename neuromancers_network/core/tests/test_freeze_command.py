from __future__ import annotations

from io import StringIO
from unittest.mock import patch

import pytest
from django.core.management import CommandError
from django.core.management import call_command
from django.test import override_settings
from wagtail.models import Page

from neuromancers_network.core.models import HomePage
from neuromancers_network.core.models import ServiceStatusPage

pytestmark = pytest.mark.django_db


def _storage_config(tmp_path):
    return {
        "bootstrap": {
            "BACKEND": "django.core.files.storage.FileSystemStorage",
            "OPTIONS": {"location": str(tmp_path)},
        },
    }


@pytest.fixture
def home() -> HomePage:
    page = HomePage.objects.first()
    if page is None:
        root = Page.get_first_root_node()
        page = HomePage(title="Home", slug="home")
        root.add_child(instance=page)
    return page


def _page(home: HomePage) -> ServiceStatusPage:
    page = ServiceStatusPage(title="Service status", slug="status")
    page.body = [("text", {"text": "Status"})]
    home.add_child(instance=page)
    page.save_revision().publish()
    return page


def test_status_reports_missing_snapshot(home, tmp_path) -> None:
    page = _page(home)
    output = StringIO()

    with override_settings(STORAGES=_storage_config(tmp_path)):
        call_command("freeze_bootstrap_page", "--status", stdout=output)

    text = output.getvalue()
    assert f"page_id: {page.pk}" in text
    assert "snapshot_modified: missing" in text
    assert "snapshot_bytes: 0" in text


def test_page_id_must_exist() -> None:
    with pytest.raises(CommandError):
        call_command("freeze_bootstrap_page", "--page-id", "999999", "--status")


def test_freeze_command_calls_freeze(home, tmp_path) -> None:
    page = _page(home)
    output = StringIO()

    with (
        patch(
            "neuromancers_network.core.management.commands.freeze_bootstrap_page."
            "freeze_service_status_page",
        ) as freeze,
        override_settings(STORAGES=_storage_config(tmp_path)),
    ):
        call_command(
            "freeze_bootstrap_page",
            "--page-id",
            str(page.pk),
            stdout=output,
        )

    freeze.assert_called_once()
