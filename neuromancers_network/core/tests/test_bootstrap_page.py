from __future__ import annotations

from types import SimpleNamespace

import pytest
from wagtail.models import Page

from neuromancers_network.core import bootstrap_page
from neuromancers_network.core.bootstrap_page import CSS_MARKER
from neuromancers_network.core.bootstrap_page import SnapshotValidationError
from neuromancers_network.core.bootstrap_page import render_service_status_snapshot
from neuromancers_network.core.bootstrap_page import snapshot_blocks
from neuromancers_network.core.bootstrap_page import validate_snapshot
from neuromancers_network.core.models import HomePage
from neuromancers_network.core.models import ServiceStatusPage

pytestmark = pytest.mark.django_db


@pytest.fixture
def home() -> HomePage:
    page = HomePage.objects.first()
    if page is None:
        root = Page.get_first_root_node()
        page = HomePage(title="Home", slug="home")
        root.add_child(instance=page)
    return page


def _page(home: HomePage, body) -> ServiceStatusPage:
    page = ServiceStatusPage(title="Service status", slug="status")
    page.body = body
    home.add_child(instance=page)
    page.save_revision().publish()
    return page


def test_snapshot_blocks_drops_live_and_non_text_blocks() -> None:
    page = SimpleNamespace(
        body=[
            SimpleNamespace(block_type="text"),
            SimpleNamespace(block_type="feed"),
            SimpleNamespace(block_type="action"),
            SimpleNamespace(block_type="image"),
            SimpleNamespace(block_type="header"),
        ],
    )

    assert [block.block_type for block in snapshot_blocks(page)] == ["text", "header"]


def test_render_inlines_css_once(home, monkeypatch) -> None:
    page = _page(home, [("text", {"text": "The service is being updated."})])
    monkeypatch.setattr(
        "neuromancers_network.core.css_jit.compile_css_for_html",
        lambda *_args, **_kwargs: ":root{--color-primary:#000}",
    )

    html = render_service_status_snapshot(page)

    assert "The service is being updated." in html
    assert html.count("<style") == 1
    assert html.count("</style>") == 1
    assert html.startswith("<!DOCTYPE html")


def test_render_does_not_use_a_request(home, monkeypatch) -> None:
    page = _page(home, [("text", {"text": "Hello"})])
    captured = {}

    def fake_render(template, context, request=None):
        captured["request"] = request
        return f"<!DOCTYPE html><html><head>{CSS_MARKER}</head><body></body></html>"

    monkeypatch.setattr(bootstrap_page, "render_to_string", fake_render)
    monkeypatch.setattr(
        "neuromancers_network.core.css_jit.compile_css_for_html",
        lambda *_args, **_kwargs: "body{}",
    )

    render_service_status_snapshot(page)

    assert captured["request"] is None


def test_revision_is_rendered(home, monkeypatch) -> None:
    page = _page(home, [("text", {"text": "Published text"})])
    published_revision = page.revisions.order_by("-created_at", "-id").first()
    page.body = [("text", {"text": "Draft text"})]
    page.save_revision()
    monkeypatch.setattr(
        "neuromancers_network.core.css_jit.compile_css_for_html",
        lambda *_args, **_kwargs: "body{}",
    )

    html = render_service_status_snapshot(page, revision=published_revision)

    assert "Published text" in html
    assert "Draft text" not in html


def test_images_fail_validation() -> None:
    html = (
        "<!DOCTYPE html><html><head><style>body{}</style></head>"
        '<body><img src="/media/x.png"></body></html>'
    )

    with pytest.raises(SnapshotValidationError):
        validate_snapshot(html)


def test_external_urls_fail_validation() -> None:
    html = (
        "<!DOCTYPE html><html><head><style>body{}</style></head>"
        '<body><a href="https://example.com">x</a></body></html>'
    )

    with pytest.raises(SnapshotValidationError):
        validate_snapshot(html)
