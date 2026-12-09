"""Tests for the atomised profile section registry."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from django.apps import apps
from django.core.exceptions import ImproperlyConfigured
from wagtail_daisIE.dynamic.actions import get_action_choices
from wagtail_daisIE.dynamic.actions import resolve_action

from neuromancers_network.users.profile_sections import PROFILE_ACTION_CONFIG
from neuromancers_network.users.profile_sections import PROFILE_GROUPS
from neuromancers_network.users.profile_sections import PROFILE_SECTIONS
from neuromancers_network.users.profile_sections import PROFILE_SECTIONS_BY_KEY
from neuromancers_network.users.profile_sections import _index_sections

EXPECTED_SECTION_COUNT = 23
EXPECTED_GROUPS = [
    "About you",
    "Access needs",
    "Privacy",
    "Care provider profile",
    "Calendar visibility",
    "Review preferences",
]


def test_groups_are_exactly_expected_and_in_order():
    assert [group.label for group in PROFILE_GROUPS] == EXPECTED_GROUPS


def test_there_are_twenty_three_sections():
    assert len(PROFILE_SECTIONS) == EXPECTED_SECTION_COUNT
    assert len(PROFILE_SECTIONS_BY_KEY) == EXPECTED_SECTION_COUNT


def test_keys_are_unique():
    keys = [section.key for section in PROFILE_SECTIONS]
    assert len(keys) == len(set(keys))


def test_duplicate_keys_raise_improperly_configured():
    section = PROFILE_SECTIONS[0]
    with pytest.raises(ImproperlyConfigured, match="Duplicate"):
        _index_sections((section, section))


def test_every_section_model_and_field_exists():
    for section in PROFILE_SECTIONS:
        model = apps.get_model(section.model)
        model_field = section.model_field or section.field
        assert model._meta.get_field(model_field), section.key  # noqa: SLF001


def test_action_config_matches_sections_and_resolves():
    assert set(PROFILE_ACTION_CONFIG) == {s.key for s in PROFILE_SECTIONS}
    for key, config in PROFILE_ACTION_CONFIG.items():
        assert config["label"]
        assert resolve_action(key) is not None, key


def test_admin_action_choices_include_all_profile_keys():
    choices = {key for key, _label in get_action_choices()}
    assert {s.key for s in PROFILE_SECTIONS} <= choices


def test_module_imports_no_models_or_settings():
    source = (Path(__file__).parents[1] / "profile_sections.py").read_text(
        encoding="utf-8",
    )
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            assert node.module != "django.conf"
            assert "models" not in (node.module or "")
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name != "django.conf"
                assert "models" not in alias.name
