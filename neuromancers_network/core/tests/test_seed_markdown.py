"""Tests for the Markdown seed converter."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from neuromancers_network.core.seeds.markdown import ContentSourceError
from neuromancers_network.core.seeds.markdown import load_markdown_file
from neuromancers_network.core.seeds.markdown import markdown_to_blocks


def test_headings_paragraphs_and_lists():
    blocks = markdown_to_blocks(
        "# Title\n\nA paragraph with **bold**.\n\n- One\n- Two\n",
    )
    assert [block["type"] for block in blocks] == ["header", "rich_text", "rich_text"]
    assert blocks[0]["value"]["text"] == "Title"
    assert "<strong>bold</strong>" in blocks[1]["value"]["text"]
    assert "<ul><li>One</li><li>Two</li></ul>" in blocks[2]["value"]["text"]


def test_loose_ordered_lists_stay_in_one_list():
    blocks = markdown_to_blocks("1. First item\n\n2. Second item\n")

    assert len(blocks) == 1
    html = blocks[0]["value"]["text"]
    assert html.count("<ol>") == 1
    assert html.count("<li>") == 2  # noqa: PLR2004


def test_standalone_link_becomes_a_button():
    page = SimpleNamespace(get_url=lambda: "/sessions/")
    blocks = markdown_to_blocks(
        "[Explore Network](page:sessions)",
        resolve_page=lambda slug: page if slug == "sessions" else None,
    )
    assert blocks[0]["type"] == "button"
    destination = blocks[0]["value"]["destination"][0]
    assert destination["type"] == "link_page"
    assert destination["value"] is page


def test_page_link_inside_a_paragraph_uses_the_page_url():
    page = SimpleNamespace(get_url=lambda: "/sessions/")
    blocks = markdown_to_blocks(
        "Read [sessions](page:sessions) now.",
        resolve_page=lambda slug: page if slug == "sessions" else None,
    )
    assert 'href="/sessions/"' in blocks[0]["value"]["text"]


def test_table_is_rendered_as_html():
    blocks = markdown_to_blocks(
        "| Name | Value |\n| --- | --- |\n| A | B |\n",
    )
    html = blocks[0]["value"]["text"]
    assert "<table>" in html
    assert "<th>Name</th>" in html
    assert "<td>B</td>" in html


def test_unsupported_link_scheme_is_rejected():
    with pytest.raises(ContentSourceError, match="Unsupported"):
        markdown_to_blocks("[bad](javascript:alert(1))")


def test_missing_page_link_is_rejected():
    with pytest.raises(ContentSourceError, match="does not exist"):
        markdown_to_blocks(
            "[Missing](page:missing)",
            resolve_page=lambda slug: None,
        )


def test_front_matter_is_split_from_body(tmp_path):
    path = tmp_path / "content.md"
    path.write_text("---\nslug: test\n---\n\n# Hello\n", encoding="utf-8")
    front_matter, body = load_markdown_file(path)
    assert front_matter == {"slug": "test"}
    assert body.strip() == "# Hello"
