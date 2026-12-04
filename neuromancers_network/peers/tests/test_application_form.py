"""SEED-7: the seeded care provider application."""

from __future__ import annotations

from collections.abc import Sequence
from http import HTTPStatus

import pytest
from django.test import RequestFactory

from neuromancers_network.core.models import HomePage
from neuromancers_network.core.seeds.forms import YAML_TO_WAGTAIL_FIELD_TYPE
from neuromancers_network.core.seeds.pages import seed_pages
from neuromancers_network.core.seeds.peer_application.loader import (
    CARE_PROVIDER_TERMS_URL,
)
from neuromancers_network.core.seeds.peer_application.loader import (
    PEER_APPLICATION_SUPPORT_EMAIL,
)
from neuromancers_network.core.seeds.peer_application.loader import (
    load_peer_application_seed,
)
from neuromancers_network.core.seeds.themes import seed_themes
from neuromancers_network.peers.models import PeerApplication
from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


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


@pytest.fixture
def home() -> HomePage:
    return HomePage.objects.live().first().specific


@pytest.fixture
def seeded(home):
    seed_themes()
    seed_pages()
    return home


def _page(home, slug):
    return home.get_children().get(slug=slug).specific


def _application(home):
    return _page(home, "care-provider-application")


def test_application_page_is_a_dynamic_form(seeded):
    page = _application(seeded)
    assert page.live
    assert page.submission_handler == "peer_application"
    assert page.success_redirect_page.slug == "care-provider-application-received"
    assert not seeded.get_children().filter(slug="edit-application").exists()


def test_application_body_is_one_column_with_intro_and_sections(seeded):
    page = _application(seeded)
    assert len(page.body) == 1
    column = page.body[0]
    assert column.block_type == "column"

    texts = " ".join(
        str(node.value["text"])
        for node in _walk(column)
        if node.block_type in {"header", "text"} and "text" in node.value
    )
    assert "Your Details" in texts
    assert "Your Application" in texts
    assert PEER_APPLICATION_SUPPORT_EMAIL in texts


def test_application_sections_carry_the_yaml_audiences(seeded):
    spec = load_peer_application_seed()["application"]
    expected = [[section["audience"]] for section in spec["sections"]]

    actual: list[list[str]] = []
    for node in _walk(_application(seeded).body):
        value = node.value
        if not hasattr(value, "get"):
            continue
        keys = list((value.get("audience") or {}).get("audience") or [])
        if keys and keys not in actual:
            actual.append(keys)

    assert actual == expected


def test_application_fields_match_the_seed(seeded):
    spec = load_peer_application_seed()["application"]
    page = _application(seeded)
    fields = list(page.form_fields.order_by("sort_order"))

    assert [field.clean_name for field in fields] == [
        item["name"] for item in spec["fields"]
    ]
    for field, item in zip(fields, spec["fields"], strict=True):
        assert field.label == item["label"]
        assert field.required is item["required"]
        assert field.field_type == YAML_TO_WAGTAIL_FIELD_TYPE.get(
            item["type"],
            item["type"],
        )
        assert field.choices == "\n".join(item["choices"])
        assert field.help_text == item["help_text"]


def test_terms_notice_uses_the_configured_url(seeded):
    page = _application(seeded)
    field = page.form_fields.get(clean_name="terms_agreement")
    assert CARE_PROVIDER_TERMS_URL in field.help_text


def test_experience_files_is_an_optional_upload(seeded):
    page = _application(seeded)
    field = page.form_fields.get(clean_name="experience_files")
    assert field.field_type == "attachments"
    assert field.required is False
    assert page.get_upload_handler(field) is not None


def test_application_fields_are_placed_once(seeded):
    page = _application(seeded)
    names = [field.clean_name for field in page.form_fields.order_by("sort_order")]
    placed = page.get_placed_field_names()
    assert placed == names
    assert len(placed) == len(set(placed))

    from wagtail_daisIE.templatetags.wagtail_daisIE_tags import unplaced_form_fields  # noqa: PLC0415

    form = page.get_form_class()()
    assert unplaced_form_fields(page, form) == []


def test_neu_values_is_not_mapped_to_reason(seeded):
    page = _application(seeded)
    field = page.form_fields.get(clean_name="neu_values")
    assert field.field_type == "multiline"
    assert field.model_field == ""
    assert not page.form_fields.filter(clean_name="reason").exists()


def test_success_page_copy(seeded):
    spec = load_peer_application_seed()["success_page"]
    received = _page(seeded, spec["slug"])
    texts = " ".join(
        str(node.value["text"])
        for node in _walk(received.body)
        if node.block_type in {"header", "text"} and "text" in node.value
    )
    for block in spec["blocks"]:
        assert block["text"] in texts


def test_pending_applicant_sees_status_without_the_form(seeded):
    page = _application(seeded)
    user = UserFactory.create()
    PeerApplication.objects.create(user=user)

    request = RequestFactory().get("/care-provider-application/")
    request.user = user
    request.daisie_path_params = {}

    assert page.get_context(request)["show_form"] is False


def test_application_submission_redirects_and_stores_answers(seeded, client):
    user = UserFactory.create()
    client.force_login(user)

    response = client.post(
        "/care-provider-application/",
        {
            "name": "Test Applicant",
            "location": "Testville",
            "date_of_birth": "1990-01-01",
            "account_email": "applicant@example.com",
            "account_username": user.username,
            "heard_about": "Internet Search",
            "terms_agreement": "on",
            "care_work_options": ["Peer Supporter or Mentor"],
            "lived_experience": "Lived experience",
            "approach": "Approach",
            "training": "Training",
            "experience": "Experience",
            "neu_values": "Values",
        },
    )

    assert response.status_code == HTTPStatus.FOUND
    assert (
        response["Location"]
        == _page(
            seeded,
            "care-provider-application-received",
        ).get_url()
    )

    application = PeerApplication.objects.get(user=user)
    answers = application.submissions.first().answers
    assert answers["name"] == "Test Applicant"
    assert answers["care_work_options"] == ["Peer Supporter or Mentor"]
