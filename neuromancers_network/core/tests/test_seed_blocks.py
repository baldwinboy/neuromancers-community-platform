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
from neuromancers_network.core.seeds.blocks import content_column
from neuromancers_network.core.seeds.blocks import link_destination
from neuromancers_network.core.seeds.blocks import stream_data
from neuromancers_network.core.seeds.feeds import ACCOUNT_FEED_NAMES
from neuromancers_network.core.seeds.feeds import ALL_FEEDS
from neuromancers_network.core.seeds.feeds import PAGE_FEEDS
from neuromancers_network.core.seeds.feeds import account_feeds

SEEDS_DIR = Path("neuromancers_network/core/seeds")

#: ``pages.py`` is the page-class registry; it intentionally imports page
#: classes at module scope so ``PAGE_SPECS`` can describe the tree.
MODEL_IMPORT_ALLOWLIST = frozenset({"pages.py"})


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


def test_content_column_matches_the_installed_column_block():
    """The built design must survive the real ColumnBlock schema."""
    from wagtail.blocks.stream_block import StreamValue  # noqa: PLC0415
    from wagtail_daisIE.blocks.layout import ColumnBlock  # noqa: PLC0415

    column_block = ColumnBlock()
    raw = content_column([block("text", {"text": "Body"})])["value"]
    content = StreamValue(
        column_block.child_blocks["content"],
        [stream_data(child) for child in raw["content"]],
    )

    bound = column_block.clean({**raw, "content": content})
    design = bound["design"]

    assert design["size"]["width"] == {
        "width": COLUMN_WIDTH,
        "max_width": COLUMN_MAX_WIDTH,
    }
    assert design["margin"] == {
        "left": COLUMN_MARGIN_LEFT,
        "right": COLUMN_MARGIN_RIGHT,
    }
    assert design["padding"]["all_padding"] == COLUMN_PADDING


@pytest.mark.parametrize(
    "module",
    sorted(path for path in SEEDS_DIR.glob("*.py") if path.name != "__init__.py"),
    ids=lambda path: path.name,
)
def test_modules_do_not_import_models_at_module_scope(module):
    """Importing a seed module must not import Django models at module level."""
    if module.name in MODEL_IMPORT_ALLOWLIST:
        pytest.skip("Page registry imports page classes at module scope.")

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


def test_feed_specs_are_unique_and_include_care_providers():
    """Ordering (``pk == 1``) is SEED-5's; SEED-2 only guarantees the spec set."""
    names = [spec.name for spec in ALL_FEEDS]

    assert len(names) == len(set(names))
    assert "care-providers" in names


def test_account_feeds_do_not_duplicate_page_specs():
    """The Dashboard resolves shared feeds from ``PAGE_FEEDS``, never a copy."""
    page_names = {spec.name for spec in PAGE_FEEDS}
    account = account_feeds()
    names = [spec.name for spec in account]

    assert len(names) == len(set(names))
    assert set(ACCOUNT_FEED_NAMES) <= page_names
    for spec in account:
        if spec.name in page_names:
            page_spec = next(item for item in PAGE_FEEDS if item.name == spec.name)
            assert spec.context_model == page_spec.context_model
            assert spec.title == page_spec.title
