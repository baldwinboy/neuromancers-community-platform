"""Tests for the shared seed package introduced by SEED-2."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from neuromancers_network.core.seeds.blocks import COLUMN_MARGIN_LEFT
from neuromancers_network.core.seeds.blocks import COLUMN_MARGIN_RIGHT
from neuromancers_network.core.seeds.blocks import COLUMN_MAX_WIDTH
from neuromancers_network.core.seeds.blocks import COLUMN_PADDING
from neuromancers_network.core.seeds.blocks import COLUMN_WIDTH
from neuromancers_network.core.seeds.blocks import DYNAMIC_LINK
from neuromancers_network.core.seeds.blocks import STATIC_LINK
from neuromancers_network.core.seeds.blocks import block
from neuromancers_network.core.seeds.blocks import default_design
from neuromancers_network.core.seeds.blocks import link_destination
from neuromancers_network.core.seeds.blocks import stream_data
from neuromancers_network.core.seeds.compose import content_column
from neuromancers_network.core.seeds.feeds import ALL_FEEDS
from neuromancers_network.core.seeds.feeds import PAGE_FEEDS

SEEDS_DIR = Path("neuromancers_network/core/seeds")

#: Modules SEED-2 requires in the existing ``core/seeds`` package.
REQUIRED_MODULES = (
    "blocks.py",
    "feeds.py",
    "pages.py",
    "forms.py",
    "menus.py",
    "themes.py",
    "auth_pages.py",
    "errors.py",
    "content.py",
)


def test_seed_package_modules_exist():
    missing = [name for name in REQUIRED_MODULES if not (SEEDS_DIR / name).is_file()]

    assert missing == []


def test_no_second_singular_seed_package():
    assert not (SEEDS_DIR.parent / "seed").exists()


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("{{ meeting.url }}", DYNAMIC_LINK),
        ("/dashboard/", STATIC_LINK),
        ("https://example.com", STATIC_LINK),
        ("{{ peer_profile.url }}/edit", DYNAMIC_LINK),
        ("", STATIC_LINK),
    ],
)
def test_link_destination_switches_on_template_expressions(url, expected):
    assert link_destination(url) == {"type": expected, "value": url}


def test_stream_data_converts_typed_blocks_recursively():
    raw = [
        block("header", {"text": "Hello", "nested": [block("text", {"text": "x"})]}),
    ]

    assert stream_data(raw) == [
        ("header", {"text": "Hello", "nested": [("text", {"text": "x"})]}),
    ]


def test_stream_data_leaves_plain_values_untouched():
    value = {"audience": ["authenticated"], "count": 3}

    assert stream_data(value) == {"audience": ["authenticated"], "count": 3}


def test_default_design_is_a_fresh_empty_mapping():
    design = default_design()

    assert design == {}
    design["background"] = "x"
    assert default_design() == {}


def test_content_column_carries_the_standard_layout():
    column = content_column([block("text", {"text": "Body"})])
    design = column["value"]["design"]

    assert column["type"] == "column"
    assert design["size"] == {
        "size": COLUMN_WIDTH,
        "max_width": COLUMN_MAX_WIDTH,
    }
    assert design["margin"] == {
        "left": COLUMN_MARGIN_LEFT,
        "right": COLUMN_MARGIN_RIGHT,
    }
    assert design["padding"] == {"all_padding": COLUMN_PADDING}


def test_content_column_passes_content_and_audience_through():
    child = block("text", {"text": "Body"})

    column = content_column([child], audience_keys=["authenticated"])

    assert column["value"]["content"] == [child]
    assert column["value"]["audience"] == {"audience": ["authenticated"]}


@pytest.mark.parametrize(
    "module",
    sorted(path for path in SEEDS_DIR.glob("*.py") if path.name != "__init__.py"),
    ids=lambda path: path.name,
)
def test_modules_do_not_import_models_at_module_scope(module):
    """Importing a seed module must not import Django models at module level."""
    tree = ast.parse(module.read_text())

    offenders = []
    for node in tree.body:
        if not isinstance(node, ast.ImportFrom):
            continue
        for alias in node.names:
            target = f"{node.module or ''}.{alias.name}"
            if ".models" in target or target.endswith(".models"):
                offenders.append(target)

    assert offenders == []


def test_feed_specs_lead_with_care_providers():
    assert PAGE_FEEDS[0].name == "care-providers"


def test_every_feed_spec_has_a_title_case_title():
    for spec in ALL_FEEDS:
        assert spec.title, spec.name
        assert spec.title[0].isupper(), spec.name
        assert "-" not in spec.title, spec.name
