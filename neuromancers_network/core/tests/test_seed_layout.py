"""SEED-10: column layout and default-colour standards."""

from __future__ import annotations

from collections.abc import Sequence

import pytest
from django.core.exceptions import ValidationError
from wagtail_daisIE.feeds.models import Feed

from neuromancers_network.core.models import HomePage
from neuromancers_network.core.models.pages import BookingDetailTemplate
from neuromancers_network.core.models.pages import DashboardPage
from neuromancers_network.core.models.pages import MeetingDetailTemplate
from neuromancers_network.core.seeds.blocks import stream_data
from neuromancers_network.core.seeds.pages import PAGE_SPECS
from neuromancers_network.core.seeds.pages import seed_dashboard
from neuromancers_network.core.seeds.pages import seed_pages
from neuromancers_network.core.seeds.themes import seed_themes

pytestmark = pytest.mark.django_db

#: Shell pages legitimately have no body (SEED-6).
EMPTY_BODY_SLUGS = {
    "cart",
    "privacy-policy",
    "safeguarding",
    "terms",
    "care-provider-agreement",
    # Form pages whose editorial content is the rendered page title + form.
    "contact",
    "create-session",
    "edit-session",
    "request-refund",
    "write-review",
    # Search results are rendered by the page template, not the body.
    "search",
}


def _walk(value):
    if hasattr(value, "block_type"):
        yield value
        yield from _walk(value.value)
        return
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        for item in value:
            yield from _walk(item)
        return
    if isinstance(value, dict):
        for item in value.values():
            yield from _walk(item)


def _dicts(value):
    if hasattr(value, "value"):
        yield from _dicts(value.value)
        return
    if isinstance(value, dict):
        yield value
        for item in value.values():
            yield from _dicts(item)
        return
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        for item in value:
            yield from _dicts(item)


@pytest.fixture
def home() -> HomePage:
    return HomePage.objects.live().first().specific


@pytest.fixture
def seeded(home):
    seed_themes()
    seed_pages(force=True)
    seed_dashboard(force=True)
    return home


def _page(home, slug):
    return home.get_children().get(slug=slug).specific


def test_every_non_shell_page_has_one_column(seeded):
    for spec in PAGE_SPECS:
        if spec.slug in EMPTY_BODY_SLUGS:
            assert not _page(seeded, spec.slug).body, spec.slug
            continue
        body = _page(seeded, spec.slug).body
        assert len(body) == 1, spec.slug
        assert body[0].block_type == "column", spec.slug


def test_home_marquee_then_column(seeded):
    body = seeded.body
    assert len(body) == 2  # noqa: PLR2004
    assert body[0].block_type == "marquee"
    assert body[1].block_type == "column"


def test_home_marquee_text(seeded):
    marquee = seeded.body[0]
    texts = [
        str(node.value["text"])
        for node in _walk(marquee)
        if node.block_type == "text" and "text" in node.value
    ]
    assert texts == ["THIS IS NOT A DIRECTORY"]


def test_home_intro_is_centred(seeded):
    intro = next(
        node
        for node in _walk(seeded.body)
        if node.block_type == "rich_text"
        and "Your all-in-one stop" in str(node.value.get("text", ""))
    )
    assert intro.value["design"]["typography"]["text_align"] == "text-center"


def test_column_design_is_standard(seeded):
    column = seeded.body[1].value
    design = column["design"]
    assert design["size"]["width"]["width"] == "w-full"
    assert design["size"]["width"]["max_width"] == "max-w-7xl"
    assert design["margin"]["left"] == "ml-auto"
    assert design["margin"]["right"] == "mr-auto"
    assert design["padding"]["all_padding"] == "p-4"


def _bodies(home):
    for spec in PAGE_SPECS:
        if spec.slug in EMPTY_BODY_SLUGS:
            continue
        yield spec.slug, _page(home, spec.slug).body
    yield "dashboard", DashboardPage.objects.first().body
    for model in (MeetingDetailTemplate, BookingDetailTemplate):
        template = model.objects.first()
        if template is not None:
            yield model.__name__, template.body


def test_no_unintended_colour_or_background(seeded):
    for slug, body in _bodies(seeded):
        for value in _dicts(body):
            background = value.get("background")
            assert background in (None, "", [], {}), f"{slug}: {background!r}"
            typography = value.get("typography")
            if isinstance(typography, dict):
                assert not typography.get("text_color"), slug


def test_home_page_background_is_empty(seeded):
    assert seeded.page_background == []


def test_nested_form_fields_are_found(seeded):
    from wagtail_daisIE.templatetags.wagtail_daisIE_tags import unplaced_form_fields  # noqa: PLC0415

    page = _page(seeded, "care-provider-application")
    names = [field.clean_name for field in page.form_fields.order_by("sort_order")]
    assert page.get_placed_field_names() == names
    assert unplaced_form_fields(page, page.get_form_class()()) == []


def test_nested_duplicate_is_rejected(seeded):
    from neuromancers_network.core.seeds.compose import form_field_wrapper  # noqa: PLC0415
    from neuromancers_network.core.seeds.compose import stack  # noqa: PLC0415

    page = _page(seeded, "care-provider-application")
    page.body = stream_data(
        [
            {
                "type": "column",
                "value": {
                    "content": [
                        stack([form_field_wrapper("name")]),
                        stack([form_field_wrapper("name")]),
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


def test_care_provider_card_has_an_image(seeded):
    feed = Feed.objects.get(name="care-providers")
    nodes = list(_walk(feed.item))
    images = [node for node in nodes if node.block_type == "image"]
    assert images
    image = images[0].value
    assert image["image_source"] == "dynamic"
    assert "profile_picture_url" in image["image_expression"]

    bio = next(
        node.value
        for node in nodes
        if node.block_type == "text"
        and node.value.get("text") == "{{ peer_profile.bio }}"
    )
    assert bio["design"]["max_lines"] == 3  # noqa: PLR2004
