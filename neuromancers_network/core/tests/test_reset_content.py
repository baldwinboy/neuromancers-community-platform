"""Tests for ``manage.py reset_content`` (SEED-3)."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from wagtail_daisIE.feeds.models import Feed
from wagtail_daisIE.menus.models import DaisyUIMenu

from neuromancers_network.core.models import HomePage
from neuromancers_network.core.seeds.content import SEED_PIPELINE
from neuromancers_network.core.seeds.content import ContentSeedError
from neuromancers_network.core.seeds.content import plan_wipe
from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def home() -> HomePage:
    page = HomePage.objects.first()
    if page is None:
        pytest.fail("The home page migration did not run.")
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


def test_pipeline_order_is_documented():
    assert [step.name for step in SEED_PIPELINE] == [
        "themes",
        "pages",
        "dashboard",
        "help",
        "email",
        "errors",
        "indexes",
        "validation",
    ]


def test_dry_run_reports_counts_and_changes_nothing(content, capsys):
    before = {
        "feeds": Feed.objects.count(),
        "menus": DaisyUIMenu.objects.count(),
        "pages": HomePage.objects.first().get_descendants().count(),
    }

    call_command("reset_content", "--dry-run", stdout=capsys.readouterr().out)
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
            "neuromancers_network.core.seeds.themes.seed_themes",
            side_effect=ContentSeedError("boom"),
        ),
        pytest.raises(CommandError, match="boom"),
    ):
        call_command("reset_content", "--yes")

    assert Feed.objects.filter(pk=feed_pk).exists()
    assert HomePage.objects.filter(pk=home.pk).exists()
