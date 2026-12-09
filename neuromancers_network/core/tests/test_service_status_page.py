from __future__ import annotations

from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.test import Client
from django.utils import timezone
from wagtail.admin.panels import FieldPanel
from wagtail.models import Page

from neuromancers_network.core.models import HomePage
from neuromancers_network.core.models import ServiceStatusPage

pytestmark = pytest.mark.django_db
OK = 200


@pytest.fixture
def home() -> HomePage:
    page = HomePage.objects.first()
    if page is None:
        root = Page.get_first_root_node()
        page = HomePage(title="Home", slug="home")
        root.add_child(instance=page)
    return page


def _page(home: HomePage, *, slug: str = "status") -> ServiceStatusPage:
    page = ServiceStatusPage(title="Service status", slug=slug)
    page.body = [("text", {"text": "The service is being updated."})]
    home.add_child(instance=page)
    page.save_revision().publish()
    return page


def test_slug_must_be_status(home: HomePage) -> None:
    page = ServiceStatusPage(title="Service status", slug="service-status")

    with pytest.raises(ValidationError, match="slug"):
        page.clean()


def test_body_is_unrestricted() -> None:
    child_blocks = ServiceStatusPage._meta.get_field("body").stream_block.child_blocks  # noqa: SLF001

    assert {"feed", "image", "action"}.issubset(child_blocks)


def test_page_renders_at_status(home: HomePage) -> None:
    _page(home)

    response = Client().get("/status/")

    assert response.status_code == OK


def test_max_count(home: HomePage) -> None:
    _page(home)

    assert ServiceStatusPage.can_create_at(home) is False


def test_last_frozen_panel_is_read_only() -> None:
    panels = [
        panel
        for panel in ServiceStatusPage.content_panels
        if isinstance(panel, FieldPanel)
    ]
    panel = next(panel for panel in panels if panel.field_name == "last_frozen_at")

    assert panel.read_only is True


def test_status_is_not_reserved(settings) -> None:
    assert "status" not in settings.WAGTAIL_RESERVED_ROUTES


def test_timestamp_survives_revision_publish(home: HomePage) -> None:
    page = _page(home)
    frozen_at = timezone.now() - timedelta(minutes=5)
    ServiceStatusPage.objects.filter(pk=page.pk).update(last_frozen_at=frozen_at)

    page.refresh_from_db()
    revision = page.revisions.order_by("-created_at", "-id").first()
    revision.publish()
    page.refresh_from_db()

    assert page.last_frozen_at == frozen_at
