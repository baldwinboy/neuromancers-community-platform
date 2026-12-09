"""SEED-10: column layout and default-colour standards."""

from __future__ import annotations

import pytest
from django.core.exceptions import ValidationError

from neuromancers_network.core.models import HomePage
from neuromancers_network.core.seeds.blocks import stream_data
from neuromancers_network.core.seeds.pages import PAGE_SPECS
from neuromancers_network.core.seeds.pages import seed_dashboard
from neuromancers_network.core.seeds.pages import seed_pages
from neuromancers_network.core.seeds.themes import seed_themes

pytestmark = pytest.mark.django_db

#: Shell pages legitimately have no body (SEED-6).
EMPTY_BODY_SLUGS = {
    "care-provider-agreement",
    # Form pages whose editorial content is the rendered page title + form.
    "create-session",
    "edit-session",
    "request-refund",
    "write-review",
    # Search results are rendered by the page template, not the body.
    "search",
}


@pytest.fixture
def home() -> HomePage:
    return HomePage.objects.live().first().specific


@pytest.fixture
def seeded(home):
    seed_themes()
    seed_pages(force=True)
    seed_dashboard(force=True)
    home.refresh_from_db()
    return home


def _page(home, slug):
    return home.get_children().get(slug=slug).specific


def test_every_non_shell_page_has_one_column(seeded):
    for spec in PAGE_SPECS:
        if spec.slug in EMPTY_BODY_SLUGS:
            assert not _page(seeded, spec.slug).body, spec.slug
            continue
        body = _page(seeded, spec.slug).body
        if spec.slug == "dashboard":
            assert body[0].block_type == "column"
            assert body[1].block_type == "tabs"
            continue
        assert len(body) == 1, spec.slug
        assert body[0].block_type == "column", spec.slug


def test_home_marquee_then_column(seeded):
    body = seeded.body
    assert len(body) == 2  # noqa: PLR2004
    assert body[0].block_type == "marquee"
    assert body[1].block_type == "column"


def test_nested_duplicate_is_rejected(seeded):
    from neuromancers_network.core.seeds.compose import form_field_wrapper  # noqa: PLC0415

    page = _page(seeded, "care-provider-application")
    page.body = stream_data(
        [
            {
                "type": "column",
                "value": {
                    "content": [
                        form_field_wrapper("name"),
                        form_field_wrapper("name"),
                    ],
                    "design": {},
                    "alignment": {},
                    "audience": {},
                },
            },
        ],
    )
    with pytest.raises(ValidationError, match="name"):
        page.clean()
