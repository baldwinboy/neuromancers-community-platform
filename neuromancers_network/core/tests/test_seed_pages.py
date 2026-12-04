"""Tests for the code-owned page tree (SEED-6)."""

from __future__ import annotations

from collections.abc import Sequence
from http import HTTPStatus

import pytest
from wagtail_daisIE.detail_pages.validation import validate_detail_pages
from wagtail_daisIE.feeds.models import Feed
from wagtail_daisIE.models import DaisyUITheme

from neuromancers_network.core.detail_page_structure import ensure_detail_page_structure
from neuromancers_network.core.forms_pages import ConfigurableFormPage
from neuromancers_network.core.models import HomePage
from neuromancers_network.core.models import StandardPage
from neuromancers_network.core.models.pages import BookingGeneratedPagesIndexPage
from neuromancers_network.core.models.pages import DashboardPage
from neuromancers_network.core.models.pages import MeetingGeneratedPagesIndexPage
from neuromancers_network.core.models.pages import MeetingIndexPage
from neuromancers_network.core.models.pages import PeerGeneratedPagesIndexPage
from neuromancers_network.core.models.pages import PeerIndexPage
from neuromancers_network.core.models.pages import ProfileGeneratedPagesIndexPage
from neuromancers_network.core.models.pages import ProfileIndexPage
from neuromancers_network.core.models.pages import RefundRequestGeneratedPagesIndexPage
from neuromancers_network.core.models.pages import ReviewGeneratedPagesIndexPage
from neuromancers_network.core.models.pages import ReviewIndexPage
from neuromancers_network.core.models.pages import SearchPage
from neuromancers_network.core.models.pages import SettingsPage
from neuromancers_network.core.models.pages import TagGeneratedPagesIndexPage
from neuromancers_network.core.models.pages import TagIndexPage
from neuromancers_network.core.seeds.pages import PAGE_SPECS
from neuromancers_network.core.seeds.pages import RETIRED_SLUGS
from neuromancers_network.core.seeds.pages import SHELL_SLUGS
from neuromancers_network.core.seeds.pages import SeedPageError
from neuromancers_network.core.seeds.pages import seed_pages
from neuromancers_network.core.seeds.themes import seed_themes
from neuromancers_network.meetings.forms_pages import BookingFormPage
from neuromancers_network.meetings.forms_pages import MeetingEditFormPage
from neuromancers_network.meetings.forms_pages import MeetingFormPage
from neuromancers_network.meetings.forms_pages import RefundRequestFormPage
from neuromancers_network.meetings.forms_pages import ReviewFormPage
from neuromancers_network.moderation.models import SupportFormPage

pytestmark = pytest.mark.django_db

#: Every slug SEED-6 requires; ``home`` is the site root, not a child.
REQUIRED_SLUGS = frozenset(
    {
        "search",
        "u",
        "dashboard",
        "sessions",
        "care-providers",
        "reviews",
        "tags",
        "join-the-network",
        "care-provider-application",
        "care-provider-application-received",
        "cart",
        "privacy-policy",
        "safeguarding",
        "terms",
        "care-provider-agreement",
        "create-session",
        "edit-session",
        "booking",
        "request-refund",
        "write-review",
        "contact",
    },
)

#: Account pages the roadmap keeps beyond the SEED-6 list.
RETAINED_SLUGS = frozenset(
    {
        "my-bookings",
        "my-reviews",
        "my-bookmarks",
        "provider-bookings",
        "manage-sessions",
        "provider-reviews",
    },
)

EXPECTED_SLUGS = REQUIRED_SLUGS | RETAINED_SLUGS


@pytest.fixture
def home() -> HomePage:
    page = HomePage.objects.live().first()
    if page is None:
        pytest.fail("The home page migration did not run.")
    return page.specific


@pytest.fixture
def seeded(home):
    seed_themes()
    seed_pages()
    return home


def child_slugs(home: HomePage) -> set[str]:
    return set(home.get_children().values_list("slug", flat=True))


def by_slug(home: HomePage, slug: str):
    return home.get_children().get(slug=slug).specific


def test_page_specs_cover_every_required_slug():
    assert {spec.slug for spec in PAGE_SPECS} >= REQUIRED_SLUGS


def test_seed_pages_creates_every_expected_slug(seeded):
    slugs = child_slugs(seeded)
    # Detail templates and generated indexes are also home children, so this
    # asserts the expected set is present rather than an exact match.
    assert slugs >= EXPECTED_SLUGS


def test_every_seeded_page_is_live_and_pinned_to_the_default_theme(seeded):
    theme = DaisyUITheme.objects.get(name="neuromancers")
    # Generated detail-page indexes are plain Page subclasses without a theme,
    # so only the specs owned by this seeder are checked.
    for spec in PAGE_SPECS:
        page = by_slug(seeded, spec.slug)
        assert page.live, spec.slug
        assert page.page_theme_id == theme.pk, spec.slug


def test_seed_pages_is_idempotent(home):
    seed_themes()
    seed_pages()
    before = child_slugs(home)
    seed_pages()
    assert child_slugs(home) == before


def test_retired_slugs_are_never_seeded(seeded):
    slugs = child_slugs(seeded)
    assert not (RETIRED_SLUGS & slugs)
    assert "support" not in slugs


def test_structural_pages_have_the_expected_types(seeded):
    assert isinstance(by_slug(seeded, "search"), SearchPage)
    assert isinstance(by_slug(seeded, "u"), ProfileIndexPage)
    assert isinstance(by_slug(seeded, "dashboard"), DashboardPage)
    assert isinstance(by_slug(seeded, "sessions"), MeetingIndexPage)
    assert isinstance(by_slug(seeded, "care-providers"), PeerIndexPage)
    assert isinstance(by_slug(seeded, "reviews"), ReviewIndexPage)
    assert isinstance(by_slug(seeded, "tags"), TagIndexPage)
    assert not SettingsPage.objects.exists()


def test_form_pages_have_the_expected_types(seeded):
    assert isinstance(by_slug(seeded, "create-session"), MeetingFormPage)
    assert isinstance(by_slug(seeded, "edit-session"), MeetingEditFormPage)
    assert isinstance(by_slug(seeded, "booking"), BookingFormPage)
    assert isinstance(by_slug(seeded, "request-refund"), RefundRequestFormPage)
    assert isinstance(by_slug(seeded, "write-review"), ReviewFormPage)
    assert isinstance(by_slug(seeded, "contact"), SupportFormPage)


def test_contact_account_type_field_is_a_populated_dropdown(seeded):
    contact = by_slug(seeded, "contact")
    field = contact.form_fields.get(clean_name="account_type")
    assert field.field_type == "dropdown"
    assert field.choices == "Care Provider\nCare Seeker"
    # The rendered form must offer both account types, not an empty dropdown.
    form_field = contact.get_form_class()().fields["account_type"]
    assert [value for value, _label in form_field.choices] == [
        "Care Provider",
        "Care Seeker",
    ]


def test_cart_is_an_authenticated_empty_shell(seeded, client):
    cart = by_slug(seeded, "cart")
    assert isinstance(cart, StandardPage)
    assert not cart.body
    assert cart.get_audience_keys() == ["authenticated"]

    response = client.get("/cart/")
    assert response.status_code == HTTPStatus.FOUND
    location = response["Location"]
    assert "/login" in location or "/accounts/login" in location


def test_legal_shells_are_empty_standard_pages(seeded):
    for slug in ("privacy-policy", "safeguarding", "terms", "care-provider-agreement"):
        page = by_slug(seeded, slug)
        assert isinstance(page, StandardPage), slug
        assert not page.body, slug


def test_application_page_is_seeded(seeded):
    application = by_slug(seeded, "care-provider-application")
    assert isinstance(application, ConfigurableFormPage)
    assert application.submission_handler == "peer_application"
    assert application.live
    assert application.body
    assert application.form_fields.exists()

    received = by_slug(seeded, "care-provider-application-received")
    assert isinstance(received, StandardPage)
    assert received.body
    assert application.success_redirect_page_id == received.pk


def test_join_the_network_links_to_the_application_page(seeded):
    join = by_slug(seeded, "join-the-network")
    assert isinstance(join, StandardPage)
    assert len(join.body) == 1
    assert join.body[0].block_type == "column"

    application = by_slug(seeded, "care-provider-application")
    destinations = [
        destination
        for inner in join.body[0].value["content"]
        if inner.block_type == "button"
        for destination in inner.value["destination"]
    ]

    assert destinations, "join-the-network has no CTA button"
    assert any(
        destination.block_type == "link_page" and destination.value.pk == application.pk
        for destination in destinations
    )


def _walk(value):
    if hasattr(value, "block_type"):
        yield value
        yield from _walk(value.value)
        return
    # StreamValue is a MutableSequence, so nested tabs need a Sequence check.
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        for item in value:
            yield from _walk(item)
        return
    if isinstance(value, dict):
        for item in value.values():
            yield from _walk(item)


def test_sessions_body_references_the_feed_object(seeded):
    sessions = by_slug(seeded, "sessions")
    feed_blocks = [node for node in _walk(sessions.body) if node.block_type == "feed"]
    assert feed_blocks
    for node in feed_blocks:
        assert isinstance(node.value["feed"], Feed)


def test_detail_pages_and_generated_indexes_are_reconciled(seeded):
    validate_detail_pages(records=True)
    for model in (
        MeetingGeneratedPagesIndexPage,
        PeerGeneratedPagesIndexPage,
        ReviewGeneratedPagesIndexPage,
        ProfileGeneratedPagesIndexPage,
        TagGeneratedPagesIndexPage,
        BookingGeneratedPagesIndexPage,
        RefundRequestGeneratedPagesIndexPage,
    ):
        assert model.objects.count() == 1, model.__name__


def test_seed_pages_fails_without_the_default_theme(home):
    DaisyUITheme.objects.filter(name="neuromancers").delete()
    ensure_detail_page_structure(home)
    with pytest.raises(SeedPageError, match="neuromancers"):
        seed_pages()


def test_shell_slugs_are_not_written(home):
    seed_themes()
    seed_pages()
    for slug in SHELL_SLUGS:
        page = by_slug(home, slug)
        assert not page.body, slug
