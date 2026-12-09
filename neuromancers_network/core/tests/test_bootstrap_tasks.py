from __future__ import annotations

from unittest.mock import Mock
from unittest.mock import patch

import pytest
from django.core.files.storage import FileSystemStorage
from django.test import override_settings
from wagtail.models import Page

from neuromancers_network.core import tasks
from neuromancers_network.core.bootstrap_page import SnapshotValidationError
from neuromancers_network.core.models import HomePage
from neuromancers_network.core.models import ServiceStatusPage
from neuromancers_network.core.tasks import freeze_service_status_page
from neuromancers_network.core.tasks import freeze_service_status_snapshot

pytestmark = pytest.mark.django_db
RETRIES = 3


@pytest.fixture
def home() -> HomePage:
    page = HomePage.objects.first()
    if page is None:
        root = Page.get_first_root_node()
        page = HomePage(title="Home", slug="home")
        root.add_child(instance=page)
    return page


def _page(home: HomePage, text: str = "Status") -> ServiceStatusPage:
    page = ServiceStatusPage(title="Service status", slug="status")
    page.body = [("text", {"text": text})]
    home.add_child(instance=page)
    page.save_revision().publish()
    return page


def test_freeze_writes_snapshot_and_updates_timestamp(
    home,
    tmp_path,
    monkeypatch,
) -> None:
    page = _page(home)
    storage = FileSystemStorage(location=str(tmp_path))
    monkeypatch.setattr(tasks, "storages", {"bootstrap": storage})
    monkeypatch.setattr(
        tasks,
        "render_service_status_snapshot",
        lambda *_args, **_kwargs: "<!DOCTYPE html><html></html>",
    )

    assert freeze_service_status_page(page) == "service-status.html"

    page.refresh_from_db()
    assert page.last_frozen_at is not None
    assert (tmp_path / "service-status.html").is_file()


def test_publish_schedules_freeze_on_commit(
    home,
    django_capture_on_commit_callbacks,
) -> None:
    page = _page(home)
    page.body = [("text", {"text": "Updated status"})]

    with (
        override_settings(BOOTSTRAP_FREEZE_ENABLED=True),
        patch(
            "neuromancers_network.core.tasks.freeze_service_status_snapshot.delay",
        ) as delay,
        django_capture_on_commit_callbacks(execute=True),
    ):
        page.save_revision().publish()

    delay.assert_called_once()
    args = delay.call_args.args
    assert args[0] == page.pk


def test_broker_failure_does_not_fail_publish(
    home,
    django_capture_on_commit_callbacks,
) -> None:
    page = _page(home)
    page.body = [("text", {"text": "Updated status"})]

    with (
        override_settings(BOOTSTRAP_FREEZE_ENABLED=True),
        patch(
            "neuromancers_network.core.tasks.freeze_service_status_snapshot.delay",
            side_effect=RuntimeError("broker down"),
        ),
        django_capture_on_commit_callbacks(execute=True),
    ):
        page.save_revision().publish()


def test_task_passes_published_revision(home, monkeypatch) -> None:
    page = _page(home, "Published")
    published_revision = page.revisions.order_by("-created_at", "-id").first()
    page.body = [("text", {"text": "Draft"})]
    page.save_revision()
    freeze = Mock(return_value="service-status.html")
    monkeypatch.setattr(tasks, "freeze_service_status_page", freeze)

    result = freeze_service_status_snapshot.apply(
        args=[page.pk, published_revision.pk],
    )

    assert result.successful()
    freeze.assert_called_once()
    assert freeze.call_args.kwargs["revision"].pk == published_revision.pk


def test_validation_failure_is_not_retried(home, monkeypatch) -> None:
    page = _page(home)
    monkeypatch.setattr(
        tasks,
        "freeze_service_status_page",
        Mock(side_effect=SnapshotValidationError("unsafe")),
    )

    result = freeze_service_status_snapshot.apply(args=[page.pk])

    assert result.successful()


def test_task_retry_limit() -> None:
    assert freeze_service_status_snapshot.max_retries == RETRIES
