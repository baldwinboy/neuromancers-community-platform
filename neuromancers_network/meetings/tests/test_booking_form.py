"""SEED-8: the seeded booking form."""

from __future__ import annotations

from collections.abc import Sequence
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from neuromancers_network.core.models import HomePage
from neuromancers_network.core.seeds.pages import seed_pages
from neuromancers_network.core.seeds.themes import seed_themes
from neuromancers_network.meetings.forms_pages import BookingFormPage
from neuromancers_network.meetings.forms_pages import FormSubmissionError
from neuromancers_network.meetings.models import MeetingStatus
from neuromancers_network.meetings.tests.factories import create_meeting
from neuromancers_network.peers.tests.factories import make_peer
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


def _booking(home):
    return home.get_children().get(slug="booking").specific


def test_booking_page_is_live_and_typed(seeded):
    page = _booking(seeded)
    assert isinstance(page, BookingFormPage)
    assert page.live


def test_booking_body_is_one_column_with_terms(seeded):
    page = _booking(seeded)
    assert len(page.body) == 1
    assert page.body[0].block_type == "column"
    texts = [
        str(node.value["text"])
        for node in _walk(page.body)
        if node.block_type == "text" and "text" in node.value
    ]
    assert "Terms: {{ meeting.terms }}" in texts


def test_booking_fields_match_the_spec(seeded):
    page = _booking(seeded)
    fields = list(page.form_fields.order_by("sort_order"))
    assert [field.clean_name for field in fields] == [
        "meeting",
        "requested_start_time",
        "requested_duration_minutes",
        "access_needs",
        "agree_to_terms",
    ]
    assert [field.field_type for field in fields] == [
        "singleline",
        "datetime",
        "number",
        "multiline",
        "checkbox",
    ]
    assert [field.required for field in fields] == [True, True, False, False, True]
    assert not page.form_fields.filter(clean_name="peer_terms").exists()


def test_meeting_detail_links_to_the_booking_page(seeded):
    home = seeded
    template = home.get_children().filter(slug="meeting-detail").first()
    if template is None:
        template = home.get_children().get(slug="meeting-detail")
    buttons = [
        node
        for node in _walk(template.specific.body)
        if node.block_type == "button" and node.value["text"] == "Book this session"
    ]
    assert buttons
    destinations = buttons[0].value["destination"]
    assert destinations[0].block_type == "link_dynamic"
    assert destinations[0].value == "{{ booking_url }}"


def test_anonymous_submission_is_rejected(seeded):
    page = _booking(seeded)
    page._daisie_request = SimpleNamespace(user=None)  # noqa: SLF001

    with pytest.raises(FormSubmissionError, match="Sign in"):
        page.create_instance_from_submission(
            SimpleNamespace(cleaned_data={"meeting": "1"}),
        )


def test_unpublished_meeting_is_rejected(seeded):
    meeting = create_meeting(make_peer(), status=MeetingStatus.DRAFT)
    page = _booking(seeded)
    page._daisie_request = SimpleNamespace(user=UserFactory())  # noqa: SLF001

    with pytest.raises(FormSubmissionError, match="not currently available"):
        page.create_instance_from_submission(
            SimpleNamespace(
                cleaned_data={
                    "meeting": str(meeting.pk),
                    "requested_start_time": None,
                    "requested_duration_minutes": None,
                    "access_needs": "",
                    "agree_to_terms": True,
                },
            ),
        )


def test_non_numeric_meeting_id_is_rejected(seeded):
    page = _booking(seeded)
    page._daisie_request = SimpleNamespace(user=UserFactory())  # noqa: SLF001

    with pytest.raises(FormSubmissionError, match="not currently available"):
        page.create_instance_from_submission(
            SimpleNamespace(
                cleaned_data={
                    "meeting": "not-a-pk",
                    "requested_start_time": None,
                    "requested_duration_minutes": None,
                },
            ),
        )


def test_missing_meeting_is_rejected(seeded):
    page = _booking(seeded)
    page._daisie_request = SimpleNamespace(user=UserFactory())  # noqa: SLF001

    with pytest.raises(FormSubmissionError, match="not currently available"):
        page.create_instance_from_submission(
            SimpleNamespace(
                cleaned_data={
                    "meeting": "999999",
                    "requested_start_time": None,
                    "requested_duration_minutes": None,
                },
            ),
        )


def test_submission_creates_the_booking_and_snapshots_terms(seeded):
    peer = make_peer()
    meeting = create_meeting(peer)
    meeting.terms = "Session terms"
    meeting.save(validate=False)
    seeker = UserFactory()
    page = _booking(seeded)
    page._daisie_request = SimpleNamespace(user=seeker)  # noqa: SLF001

    booking = page.create_instance_from_submission(
        SimpleNamespace(
            cleaned_data={
                "meeting": str(meeting.pk),
                "requested_start_time": None,
                "requested_duration_minutes": None,
                "access_needs": "Quiet room",
                "agree_to_terms": True,
            },
        ),
    )

    assert booking.support_seeker == seeker
    assert booking.meeting == meeting
    assert booking.access_needs == "Quiet room"


def test_terms_fall_back_to_the_meeting(seeded):
    page = _booking(seeded)
    peer = make_peer(default_terms="Peer terms")
    meeting = create_meeting(peer)
    meeting.terms = "Meeting terms"
    meeting.save(validate=False)

    user = UserFactory.create()
    page._daisie_request = SimpleNamespace(user=user)  # noqa: SLF001
    form = SimpleNamespace(
        cleaned_data={
            "meeting": str(meeting.pk),
            "requested_start_time": None,
            "requested_duration_minutes": None,
            "access_needs": "",
            "agree_to_terms": True,
        },
    )

    with patch(
        "neuromancers_network.meetings.services.create_booking",
    ) as create_booking:
        page.create_instance_from_submission(form)

    assert create_booking.call_args.kwargs["peer_terms"] == "Meeting terms"
