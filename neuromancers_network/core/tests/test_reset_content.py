"""Tests for ``manage.py reset_content`` (SEED-3)."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from wagtail_daisIE.feeds.models import Feed
from wagtail_daisIE.menus.models import DaisyUIMenu

from neuromancers_network.core.models import HomePage
from neuromancers_network.core.seeds.content import ContentSeedError
from neuromancers_network.core.seeds.content import plan_wipe
from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def home() -> HomePage:
    from neuromancers_network.core.seeds.pages import ensure_home_page  # noqa: PLC0415

    page = HomePage.objects.first()
    if page is None:
        page = ensure_home_page()
    return page.specific


@pytest.fixture
def content(home):
    feed = Feed.objects.create(
        name="care-providers",
        context_model="peer_profile",
        item=[],
    )
    menu = DaisyUIMenu.objects.create(name="Navigation", layout="navbar")
    page = HomePage.objects.first().get_children().first()
    return {"feed": feed, "menu": menu, "page": page}


def test_dry_run_reports_counts_and_changes_nothing(content, capsys):
    before = {
        "feeds": Feed.objects.count(),
        "menus": DaisyUIMenu.objects.count(),
        "pages": HomePage.objects.first().get_descendants().count(),
    }

    call_command("reset_content", "--dry-run")
    output = capsys.readouterr().out

    assert "would remove" in output
    assert "wagtail_daisIE_feeds.Feed" in output
    assert "wagtail_daisIE_menus.DaisyUIMenu" in output
    assert Feed.objects.count() == before["feeds"]
    assert DaisyUIMenu.objects.count() == before["menus"]
    assert HomePage.objects.first().get_descendants().count() == before["pages"]


def test_reset_requires_yes(content):
    with pytest.raises(CommandError, match="--yes"):
        call_command("reset_content")

    assert Feed.objects.filter(pk=content["feed"].pk).exists()


def test_dry_run_and_yes_are_mutually_exclusive():
    with pytest.raises(CommandError, match="not both"):
        call_command("reset_content", "--dry-run", "--yes")


def test_plan_wipe_lists_owned_rows(content):
    plan = plan_wipe()

    assert plan["wagtail_daisIE_feeds.Feed"] >= 1
    assert plan["wagtail_daisIE_menus.DaisyUIMenu"] >= 1


def test_wipe_keeps_non_content_rows(content, home):
    from neuromancers_network.core.seeds.content import wipe_content  # noqa: PLC0415

    user = UserFactory.create()
    user_pk = user.pk

    wipe_content()

    assert Feed.objects.count() == 0
    assert DaisyUIMenu.objects.count() == 0
    assert HomePage.objects.filter(pk=home.pk).exists()
    assert user.__class__.objects.filter(pk=user_pk).exists()


def test_failed_seed_rolls_back_the_wipe(content, home):
    feed_pk = content["feed"].pk

    with (
        patch(
            "neuromancers_network.core.seeds.content.seed_themes",
            side_effect=ContentSeedError("boom"),
        ),
        pytest.raises(CommandError, match="boom"),
    ):
        call_command("reset_content", "--yes")

    assert Feed.objects.filter(pk=feed_pk).exists()
    assert HomePage.objects.filter(pk=home.pk).exists()


def test_pages_seed_repopulates_the_tree_after_a_wipe(home):
    from wagtail_daisIE.models import DaisyUITheme  # noqa: PLC0415

    from neuromancers_network.core.models.pages import ProfileIndexPage  # noqa: PLC0415
    from neuromancers_network.core.models.pages import SearchPage  # noqa: PLC0415
    from neuromancers_network.core.seeds.content import wipe_content  # noqa: PLC0415
    from neuromancers_network.core.seeds.pages import PAGE_SPECS  # noqa: PLC0415
    from neuromancers_network.core.seeds.pages import seed_pages  # noqa: PLC0415
    from neuromancers_network.core.seeds.themes import seed_themes  # noqa: PLC0415

    # Only the steps SEED-6 owns: the full pipeline still contains unimplemented
    # steps owned by other stories (SEED-11).
    wipe_content()
    seed_themes(force=True)
    seed_pages(force=True)

    slugs = set(home.get_children().values_list("slug", flat=True))
    assert SearchPage.objects.filter(slug="search").exists()
    assert ProfileIndexPage.objects.filter(slug="u").exists()
    assert {"edit-profile", "support", "meetings", "diary", "explore"}.isdisjoint(
        slugs,
    )
    assert {spec.slug for spec in PAGE_SPECS} <= slugs

    theme = DaisyUITheme.objects.get(name="neuromancers")
    for spec in PAGE_SPECS:
        page = home.get_children().get(slug=spec.slug).specific
        assert page.live, spec.slug
        assert page.page_theme_id == theme.pk, spec.slug


def test_reset_content_seeds_the_full_page_tree(home):
    from django_celery_beat.models import PeriodicTask  # noqa: PLC0415
    from wagtail_daisIE.errors.models import ErrorPage  # noqa: PLC0415
    from wagtail_daisIE.models import DaisyUITheme  # noqa: PLC0415
    from wagtail_daisIE.notifications.models import EmailTemplate  # noqa: PLC0415

    from neuromancers_network.core.models import Cookie  # noqa: PLC0415
    from neuromancers_network.core.models import GlossaryTerm  # noqa: PLC0415
    from neuromancers_network.core.models import HelpArticle  # noqa: PLC0415
    from neuromancers_network.core.models import HelpCategory  # noqa: PLC0415
    from neuromancers_network.core.seeds.cookies import SEED_COOKIES  # noqa: PLC0415
    from neuromancers_network.core.seeds.pages import PAGE_SPECS  # noqa: PLC0415
    from neuromancers_network.core.seeds.periodic_tasks import TASKS  # noqa: PLC0415

    call_command("reset_content", "--yes")

    slugs = set(home.get_children().values_list("slug", flat=True))
    assert {spec.slug for spec in PAGE_SPECS} <= slugs
    assert {"edit-profile", "support", "meetings", "diary", "explore"}.isdisjoint(
        slugs,
    )

    theme = DaisyUITheme.objects.get(name="neuromancers")
    for spec in PAGE_SPECS:
        page = home.get_children().get(slug=spec.slug).specific
        assert page.live, spec.slug
        assert page.page_theme_id == theme.pk, spec.slug

    assert HelpCategory.objects.count() == 5  # noqa: PLR2004
    assert HelpArticle.objects.count() == 68  # noqa: PLR2004
    assert GlossaryTerm.objects.count() == 51  # noqa: PLR2004

    assert ErrorPage.objects.count() == 6  # noqa: PLR2004
    assert not ErrorPage.objects.exclude(page_theme=theme).exists()

    assert Cookie.objects.filter(
        name__in=[row[0] for row in SEED_COOKIES],
    ).count() == len(SEED_COOKIES)
    assert PeriodicTask.objects.filter(
        name__in=[spec.name for spec in TASKS],
    ).count() == len(TASKS)

    assert not EmailTemplate.objects.filter(email_theme__isnull=True).exists()
