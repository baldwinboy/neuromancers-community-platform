"""Tests for the code-owned page tree (SEED-6)."""

from __future__ import annotations

from collections.abc import Sequence
from http import HTTPStatus

import pytest
from django.urls import reverse
from django.utils import timezone
from wagtail.models import Revision
from wagtail.models import get_page_models
from wagtail_daisIE.detail_pages.validation import validate_detail_pages
from wagtail_daisIE.feeds.models import Feed
from wagtail_daisIE.models import DaisyUITheme

from neuromancers_network.core.detail_page_structure import ensure_detail_page_structure
from neuromancers_network.core.management.commands.seed_dashboard import (
    dashboard_page_body,
)
from neuromancers_network.core.management.commands.seed_dashboard import seed_dashboard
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
from neuromancers_network.core.models.pages import TagGeneratedPagesIndexPage
from neuromancers_network.core.models.pages import TagIndexPage
from neuromancers_network.core.seeds.pages import PAGE_SPECS
from neuromancers_network.core.seeds.pages import RETIRED_SLUGS
from neuromancers_network.core.seeds.pages import SeedPageError
from neuromancers_network.core.seeds.pages import seed_pages
from neuromancers_network.core.seeds.peer_application.loader import (
    load_peer_application_seed,
)
from neuromancers_network.core.seeds.themes import seed_themes
from neuromancers_network.inbox.models import Notification
from neuromancers_network.users.profile_sections import PROFILE_GROUPS
from neuromancers_network.users.profile_sections import PROFILE_SECTIONS
from neuromancers_network.users.tests.factories import PeerProfileFactory
from neuromancers_network.users.tests.factories import UserFactory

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
        "notifications",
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
PROVIDER_STACK_COUNT = 3


@pytest.fixture
def home() -> HomePage:
    from neuromancers_network.core.seeds.pages import ensure_home_page  # noqa: PLC0415

    page = HomePage.objects.live().first()
    if page is None:
        page = ensure_home_page()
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


def test_seed_pages_unchanged_run_adds_no_revisions(home):
    seed_themes()
    seed_pages()
    before = Revision.objects.count()

    seed_pages()

    assert Revision.objects.count() == before


def test_non_force_seed_pages_preserves_edits_and_force_restores(home):
    seed_themes()
    seed_pages()
    page = by_slug(home, "search")
    page.title = "Admin edit"
    page.save(update_fields=["title"])
    contact = by_slug(home, "contact")
    field = contact.form_fields.order_by("sort_order").first()
    field_name = field.clean_name
    field.label = "Admin edit"
    field.save(update_fields=["label"])

    seed_pages()

    page.refresh_from_db()
    field.refresh_from_db()
    assert page.title == "Admin edit"
    assert field.label == "Admin edit"

    seed_pages(force=True)

    page.refresh_from_db()
    field = contact.form_fields.get(clean_name=field_name)
    assert page.title == "Search"
    assert field.label != "Admin edit"


def test_ensure_home_page_is_idempotent(home):
    from neuromancers_network.core.seeds.pages import ensure_home_page  # noqa: PLC0415

    assert ensure_home_page().pk == home.pk


def test_ensure_home_page_replaces_the_default_wagtail_home():
    from wagtail.models import Page  # noqa: PLC0415

    from neuromancers_network.core.seeds.pages import ensure_home_page  # noqa: PLC0415

    root = Page.get_first_root_node()
    Page.objects.filter(depth=2, slug__in=["home", "welcome-page"]).delete()
    default = Page(title="Home", slug="home")
    root.add_child(instance=default)

    home = ensure_home_page()

    default.refresh_from_db()
    assert isinstance(home, HomePage)
    assert home.slug == "home"
    assert default.slug == "welcome-page"
    assert default.live is False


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


def test_cart_is_an_authenticated_page(seeded, client):
    cart = by_slug(seeded, "cart")
    assert isinstance(cart, StandardPage)
    assert cart.body
    assert cart.get_audience_keys() == ["authenticated"]

    response = client.get("/cart/")
    assert response.status_code == HTTPStatus.FOUND
    location = response["Location"]
    assert "/login" in location or "/accounts/login" in location


def test_application_page_audience_matches_the_seed(seeded):
    page = by_slug(seeded, "care-provider-application")
    spec = load_peer_application_seed()["application"]

    assert page.get_audience_keys() == spec["audience"]
    assert page.audience_denied == "redirect"


def test_manage_sessions_is_provider_only_and_redirects(seeded):
    page = by_slug(seeded, "manage-sessions")

    assert page.get_audience_keys() == ["has_peer_profile"]
    assert page.audience_denied == "redirect"


def test_manage_sessions_redirects_anonymous_to_login(seeded, client):
    response = client.get("/manage-sessions/")

    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"].startswith(reverse("account_login"))


def test_manage_sessions_redirects_non_peers_to_dashboard(seeded, client):
    client.force_login(UserFactory())

    response = client.get("/manage-sessions/")

    assert response.status_code == HTTPStatus.FOUND
    assert response["Location"] == "/dashboard/"


def test_manage_sessions_allows_peers(seeded, client):
    client.force_login(PeerProfileFactory(is_approved=True).user)

    response = client.get("/manage-sessions/")

    assert response.status_code == HTTPStatus.OK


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


def test_care_provider_agreement_is_content_backed(home):
    seed_themes()
    seed_pages()
    page = by_slug(home, "care-provider-agreement")
    assert page.body
    assert page.body[0].block_type == "column"


def test_meeting_and_refund_form_pages_are_seeded(seeded):
    from neuromancers_network.meetings.forms_pages import MeetingEditFormPage  # noqa: PLC0415
    from neuromancers_network.meetings.forms_pages import MeetingFormPage  # noqa: PLC0415
    from neuromancers_network.meetings.forms_pages import RefundRequestFormPage  # noqa: PLC0415
    from neuromancers_network.meetings.forms_pages import ReviewFormPage  # noqa: PLC0415

    create = by_slug(seeded, "create-session")
    edit = by_slug(seeded, "edit-session")
    refund = by_slug(seeded, "request-refund")
    review = by_slug(seeded, "write-review")
    assert isinstance(create, MeetingFormPage)
    assert isinstance(edit, MeetingEditFormPage)
    assert isinstance(refund, RefundRequestFormPage)
    assert isinstance(review, ReviewFormPage)
    for page in (create, edit, refund, review):
        assert page.body, page.slug
        assert page.body[0].block_type == "column", page.slug

    create_fields = list(
        create.form_fields.order_by("sort_order").values_list(
            "clean_name",
            "field_type",
        ),
    )
    assert create_fields[0] == ("title", "singleline")
    assert ("max_participants", "number") in create_fields
    assert ("duration_tiers", "duration_tiers") in create_fields

    assert edit.instance_model == "editable_meeting"
    edit_fields = {field.clean_name: field for field in edit.form_fields.all()}
    assert edit_fields["meeting"].field_type == "hidden"
    assert list(
        refund.form_fields.order_by("sort_order").values_list(
            "clean_name",
            flat=True,
        ),
    ) == ["meeting_request", "reason", "amount"]
    assert list(
        review.form_fields.order_by("sort_order").values_list(
            "clean_name",
            flat=True,
        ),
    ) == ["meeting_request", "rating", "comment"]


@pytest.fixture
def dashboard_seeded(seeded):
    seed_dashboard(force=True)
    return seeded


def _profile_tab(body):
    tabs_block = next(
        node for node in _raw_walk(body) if node.get("type") in {"tabs", "tabs_inline"}
    )
    return next(tab for tab in tabs_block["value"]["tabs"] if tab["key"] == "profile")


def _raw_walk(value):
    if isinstance(value, dict):
        yield value
        for item in value.values():
            yield from _raw_walk(item)
    elif isinstance(value, list):
        for item in value:
            yield from _raw_walk(item)


def test_profile_tab_has_six_headers_in_order(dashboard_seeded):
    tab = _profile_tab(dashboard_page_body(dashboard_seeded))
    headers = [
        node["value"]["text"]
        for node in _raw_walk(tab["content"])
        if node.get("type") == "header"
    ]
    assert headers == [group.label for group in PROFILE_GROUPS]


def test_profile_tab_has_all_profile_action_keys(dashboard_seeded):
    tab = _profile_tab(dashboard_page_body(dashboard_seeded))
    actions = {
        node["value"]["action"]
        for node in _raw_walk(tab["content"])
        if node.get("type") == "action_form"
    }
    assert actions == {section.key for section in PROFILE_SECTIONS}


def test_provider_groups_are_stacks_with_provider_audience(dashboard_seeded):
    tab = _profile_tab(dashboard_page_body(dashboard_seeded))
    stacks = [
        node for node in _raw_walk(tab["content"]) if node.get("type") == "stack_inline"
    ]
    assert len(stacks) == PROVIDER_STACK_COUNT
    for stack in stacks:
        assert stack["value"]["audience"] == {
            "audience": ["has_peer_profile"],
        }


def test_profile_tab_has_no_legacy_profile_ui(dashboard_seeded):
    tab = _profile_tab(dashboard_page_body(dashboard_seeded))
    actions = {
        node["value"]["action"]
        for node in _raw_walk(tab["content"])
        if node.get("type") == "action_form"
    }
    assert "settings.profile" not in actions
    assert "settings.privacy" not in actions
    assert "edit-profile" not in str(tab)


def test_non_provider_render_hides_provider_and_calendar_forms(
    dashboard_seeded,
    client,
):
    user = UserFactory(accepted_tos=True)
    client.force_login(user)
    response = client.get("/dashboard/?tab=profile")
    content = response.content.decode()
    assert response.status_code == HTTPStatus.OK
    assert "settings.user_profile.bio" in content
    assert "settings.peer_profile.bio" not in content
    assert "settings.user_profile.show_calendar" not in content
    assert "Edit profile" not in content


def test_provider_render_shows_all_six_groups(dashboard_seeded, client):
    user = UserFactory(accepted_tos=True)
    PeerProfileFactory(user=user)
    client.force_login(user)
    response = client.get("/dashboard/?tab=profile")
    content = response.content.decode()
    assert response.status_code == HTTPStatus.OK
    for group in PROFILE_GROUPS:
        assert group.label in content
    assert "settings.peer_profile.bio" in content
    assert "settings.user_profile.show_calendar" in content


def test_profile_edit_form_page_is_not_registered():
    labels = {
        f"{model._meta.app_label}.{model.__name__}"  # noqa: SLF001
        for model in get_page_models()
    }
    assert "users.ProfileEditFormPage" not in labels


def test_notifications_page_is_authenticated(seeded, client):
    page = by_slug(seeded, "notifications")
    assert isinstance(page, StandardPage)
    assert page.get_audience_keys() == ["authenticated"]
    assert page.audience_denied == "403"

    response = client.get("/notifications/")
    assert response.status_code == HTTPStatus.FOUND
    assert "/login" in response["Location"] or "/accounts/login" in response["Location"]

    client.force_login(UserFactory())
    assert client.get("/notifications/").status_code == HTTPStatus.OK


def test_notifications_page_body(seeded):
    page = by_slug(seeded, "notifications")
    actions = [
        node.value["action"] for node in _walk(page.body) if node.block_type == "action"
    ]
    forms = [
        node.value["action"]
        for node in _walk(page.body)
        if node.block_type == "action_form"
    ]
    feeds = [
        node.value["feed"].name
        for node in _walk(page.body)
        if node.block_type == "feed"
    ]
    headers = [
        node.value["text"] for node in _walk(page.body) if node.block_type == "header"
    ]

    assert "notifications.mark_all_read" in actions
    assert "settings.notifications" in forms
    assert "notifications" in feeds
    assert "Notifications" in headers
    assert "Notification settings" in headers


def test_notifications_page_renders_feed(seeded, client):
    user = UserFactory()
    Notification.objects.filter(recipient=user).delete()
    Notification.objects.create(
        recipient=user,
        event_type="review_created",
        title="Test notification",
        body="Test body",
        link_url="/my-bookings/",
        event_ref="test:1",
    )
    client.force_login(user)

    response = client.get("/notifications/")
    content = response.content.decode()

    assert response.status_code == HTTPStatus.OK
    assert "Test notification" in content
    assert "Test body" in content
    assert "/my-bookings/" in content
    assert "Mark as read" in content
    assert "Delete" in content
    assert "filter_unread" in content
    assert "/dashboard/forms/settings.notifications/" in content


def test_notifications_unread_filter(seeded, client):
    user = UserFactory()
    Notification.objects.filter(recipient=user).delete()
    Notification.objects.create(
        recipient=user,
        event_type="review_created",
        title="Unread notification",
        event_ref="test:unread",
    )
    Notification.objects.create(
        recipient=user,
        event_type="review_created",
        title="Read notification",
        read_at=timezone.now(),
        event_ref="test:read",
    )
    client.force_login(user)

    response = client.get("/notifications/?filter_unread=1")
    content = response.content.decode()

    assert "Unread notification" in content
    assert "Read notification" not in content


def test_dashboard_has_no_notifications_tab(dashboard_seeded):
    body = dashboard_page_body(dashboard_seeded)
    actions = {
        node["value"]["action"]
        for node in _raw_walk(body)
        if node.get("type") == "action_form"
    }
    tab_keys = [
        tab["key"]
        for node in _raw_walk(body)
        if node.get("type") in {"tabs", "tabs_inline"}
        for tab in node["value"]["tabs"]
    ]

    assert "settings.notifications" not in actions
    assert "notifications" not in tab_keys
    assert "Save notifications" not in str(body)


def test_calendar_tab_links_to_management(dashboard_seeded):
    body = dashboard_page_body(dashboard_seeded)
    calendar_tab = next(
        tab
        for node in _raw_walk(body)
        if node.get("type") in {"tabs", "tabs_inline"}
        for tab in node["value"]["tabs"]
        if tab["key"] == "calendar"
    )
    text = str(calendar_tab)

    assert "/dashboard/calendar/" in text
    assert "Sync now" in text
    assert "calendar_feed_url" not in text
    assert "calendar.rotate_token" not in text
    assert "calendar.revoke_token" not in text


def test_calendar_help_article_covers_sync_and_privacy():
    from neuromancers_network.core.management.commands.seed_help_guide import seed_help  # noqa: PLC0415
    from neuromancers_network.core.models import HelpArticle  # noqa: PLC0415

    seed_help(force=True)
    article = HelpArticle.objects.get(slug="your-diary-and-calendar-feed")
    text = str(article.body.raw_data)

    assert "Sync now" in text
    assert "Apple Calendar public link" in text
    assert "Google Calendar" in text
    assert "Microsoft 365" in text
    assert "public" in text.lower()
