"""Tests for the committed theme fixture and the seeder (SEED-4)."""

from __future__ import annotations

import pytest
from wagtail_daisIE.models import DaisyUITheme

from neuromancers_network.core.seeds.themes import seed_themes

pytestmark = pytest.mark.django_db

SINGLE_ROW = ("colors", "radii", "sizes", "effects", "background", "fonts")


@pytest.fixture(autouse=True)
def _clean_themes():
    """Start each test from the migration-seeded rows only."""
    yield
    DaisyUITheme.objects.all().delete()


def _theme(name: str) -> DaisyUITheme:
    return DaisyUITheme.objects.get(name=name)


def test_seed_creates_both_themes_with_one_row_per_relation():
    seed_themes(force=True)

    for name in ("neuromancers", "Other Mode"):
        theme = _theme(name)
        for relation in SINGLE_ROW:
            rows = getattr(theme, relation).all()
            assert rows.count() == 1, f"{name}: {relation}"

    # A second pass must not duplicate or drop anything.
    seed_themes(force=True)

    for name in ("neuromancers", "Other Mode"):
        theme = _theme(name)
        for relation in SINGLE_ROW:
            rows = getattr(theme, relation).all()
            assert rows.count() == 1, f"{name}: {relation}"


def test_neuromancers_carries_its_fonts_and_cdns():
    seed_themes(force=True)

    theme = _theme("neuromancers")
    families = theme.fonts.first().font_families.all()
    roles = {family.role: family.font_family for family in families}
    labels = {cdn.label for cdn in theme.font_cdns.all()}

    assert roles["heading"] == "Handjet"
    assert roles["body"] == "Atkinson Hyperlegible"
    assert "Handjet" in labels


def test_other_mode_tolerates_the_missing_fonts_row():
    seed_themes(force=True)

    theme = _theme("Other Mode")
    fonts = theme.fonts.first()

    assert fonts is not None
    assert fonts.font_families.count() == 0
    assert theme.font_cdns.count() == 0


def test_seeding_is_idempotent():
    seed_themes(force=True)
    first = {
        name: _theme(name).colors.count() for name in ("neuromancers", "Other Mode")
    }

    seed_themes(force=True)

    for name, count in first.items():
        assert _theme(name).colors.count() == count


def test_without_force_existing_themes_are_left_alone():
    DaisyUITheme.objects.filter(name="neuromancers").delete()
    theme = DaisyUITheme.objects.create(name="neuromancers", default=True)

    seed_themes()

    assert theme.colors.count() == 0
