"""Convert committed Markdown seed content into DaisyUI block dictionaries."""

from __future__ import annotations

import html
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml
from wagtail_daisIE.base_blocks.markup import render_inline_markup

from neuromancers_network.core.seeds.blocks import block
from neuromancers_network.core.seeds.compose import button
from neuromancers_network.core.seeds.compose import header
from neuromancers_network.core.seeds.compose import rich_text

PageResolver = Callable[[str], Any]

_FRONT_MATTER_RE = re.compile(r"^---\r?\n(.*?)\r?\n---\r?\n?(.*)$", re.DOTALL)
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
_LIST_ITEM_RE = re.compile(r"^\s*(?:[-*+]|(\d+)\.)\s+(.*)$")
_RULE_RE = re.compile(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$")
_TABLE_SEPARATOR_RE = re.compile(
    r"^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*$",
)
_LINK_RE = re.compile(r"\]\(([^)\s]+)\)")
_STANDALONE_LINK_RE = re.compile(r"^\[([^\]]+)\]\(([^)\s]+)\)$")
_FENCE_RE = re.compile(r"^```")


class ContentSourceError(ValueError):
    """Raised when a seed content file is missing or malformed."""


def load_markdown_file(path: str | Path) -> tuple[dict[str, Any], str]:
    """Read a Markdown file, returning its front matter and body."""
    try:
        raw = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        msg = f"Seed content file not found: {path}"
        raise ContentSourceError(msg) from exc

    front_matter: dict[str, Any] = {}
    body = raw
    match = _FRONT_MATTER_RE.match(raw)
    if match:
        try:
            parsed = yaml.safe_load(match.group(1)) or {}
        except yaml.YAMLError as exc:
            msg = f"Seed content file is not valid YAML: {path}: {exc}"
            raise ContentSourceError(msg) from exc
        if not isinstance(parsed, dict):
            msg = f"Seed content front matter must be a mapping: {path}"
            raise ContentSourceError(msg)
        front_matter = parsed
        body = match.group(2)
    return front_matter, body


def require_string(front_matter: dict[str, Any], key: str, *, source: str) -> str:
    """Return a non-empty string front matter value."""
    value = front_matter.get(key)
    if not isinstance(value, str) or not value.strip():
        msg = f"{source} needs a non-empty {key!r}."
        raise ContentSourceError(msg)
    return value.strip()


def optional_string(front_matter: dict[str, Any], key: str) -> str:
    value = front_matter.get(key)
    return value.strip() if isinstance(value, str) else ""


def string_tuple(
    front_matter: dict[str, Any],
    key: str,
    *,
    source: str,
) -> tuple[str, ...]:
    value = front_matter.get(key, [])
    if value is None:
        return ()
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        msg = f"{source} {key!r} must be a list of strings."
        raise ContentSourceError(msg)
    return tuple(value)


def markdown_to_blocks(
    markdown: str,
    *,
    resolve_page: PageResolver | None = None,
) -> list[dict]:
    """Convert the supported Markdown subset to seed block dictionaries."""
    lines = markdown.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks: list[dict] = []
    index = 0

    while index < len(lines):
        line = lines[index]
        if not line.strip():
            index += 1
            continue

        heading = _HEADING_RE.match(line)
        if heading:
            blocks.append(header(heading.group(2).strip()))
            index += 1
            continue

        if _RULE_RE.match(line):
            blocks.append(rich_text("<hr>"))
            index += 1
            continue

        if _TABLE_SEPARATOR_RE.match(
            lines[index + 1] if index + 1 < len(lines) else "",
        ):
            index = _append_table(lines, index, blocks, resolve_page)
            continue

        list_match = _LIST_ITEM_RE.match(line)
        if list_match:
            index = _append_list(lines, index, blocks, resolve_page)
            continue

        if line.lstrip().startswith(">"):
            index = _append_blockquote(lines, index, blocks, resolve_page)
            continue

        if _FENCE_RE.match(line):
            index = _append_code_block(lines, index, blocks)
            continue

        index = _append_paragraph(lines, index, blocks, resolve_page)

    return blocks


def _append_paragraph(
    lines: list[str],
    index: int,
    blocks: list[dict],
    resolve_page: PageResolver | None,
) -> int:
    parts = [lines[index].strip()]
    index += 1
    while index < len(lines):
        line = lines[index]
        if not line.strip() or _starts_block(lines, index):
            break
        parts.append(line.strip())
        index += 1

    text = " ".join(parts)
    standalone = _STANDALONE_LINK_RE.match(text)
    if standalone:
        destination = _link_destination(standalone.group(2), resolve_page)
        blocks.append(button(standalone.group(1), destination))
        return index

    blocks.append(rich_text(f"<p>{_render_inline(text, resolve_page)}</p>"))
    return index


def _append_list(
    lines: list[str],
    index: int,
    blocks: list[dict],
    resolve_page: PageResolver | None,
) -> int:
    items: list[str] = []
    ordered = False
    while index < len(lines):
        match = _LIST_ITEM_RE.match(lines[index])
        if not match:
            # A single blank line between list items is a loose list, not two
            # lists. Two blank lines (or any other block) still separate them.
            if (
                not lines[index].strip()
                and index + 1 < len(lines)
                and _LIST_ITEM_RE.match(lines[index + 1])
            ):
                index += 1
                continue
            break
        ordered = ordered or match.group(1) is not None
        items.append(f"<li>{_render_inline(match.group(2), resolve_page)}</li>")
        index += 1
    tag = "ol" if ordered else "ul"
    blocks.append(rich_text(f"<{tag}>{''.join(items)}</{tag}>"))
    return index


def _append_table(
    lines: list[str],
    index: int,
    blocks: list[dict],
    resolve_page: PageResolver | None,
) -> int:
    headers = _split_table_row(lines[index])
    index += 2
    rows: list[list[str]] = []
    while index < len(lines) and "|" in lines[index] and lines[index].strip():
        rows.append(_split_table_row(lines[index]))
        index += 1

    head = "".join(f"<th>{_render_inline(cell, resolve_page)}</th>" for cell in headers)
    body = "".join(
        "<tr>"
        + "".join(f"<td>{_render_inline(cell, resolve_page)}</td>" for cell in row)
        + "</tr>"
        for row in rows
    )
    blocks.append(
        rich_text(
            f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>",
        ),
    )
    return index


def _append_blockquote(
    lines: list[str],
    index: int,
    blocks: list[dict],
    resolve_page: PageResolver | None,
) -> int:
    parts = []
    while index < len(lines) and lines[index].lstrip().startswith(">"):
        parts.append(lines[index].lstrip()[1:].strip())
        index += 1
    text = _render_inline(" ".join(parts), resolve_page)
    blocks.append(rich_text(f"<blockquote><p>{text}</p></blockquote>"))
    return index


def _append_code_block(lines: list[str], index: int, blocks: list[dict]) -> int:
    index += 1
    code: list[str] = []
    while index < len(lines) and not lines[index].startswith("```"):
        code.append(lines[index])
        index += 1
    if index < len(lines):
        index += 1
    escaped = html.escape("\n".join(code), quote=False)
    blocks.append(rich_text(f"<pre><code>{escaped}</code></pre>"))
    return index


def _starts_block(lines: list[str], index: int) -> bool:
    line = lines[index]
    if _HEADING_RE.match(line) or _RULE_RE.match(line) or _LIST_ITEM_RE.match(line):
        return True
    if line.lstrip().startswith(">") or _FENCE_RE.match(line):
        return True
    return bool(
        _TABLE_SEPARATOR_RE.match(lines[index + 1])
        if index + 1 < len(lines)
        else False,
    )


def _split_table_row(line: str) -> list[str]:
    value = line.strip()
    if value.startswith("|"):
        value = value[1:]
    if value.endswith("|"):
        value = value[:-1]
    return [cell.strip() for cell in value.split("|")]


def _render_inline(text: str, resolve_page: PageResolver | None) -> str:
    resolved = _replace_page_links(text, resolve_page)
    for match in _LINK_RE.finditer(resolved):
        if not _is_safe_url(match.group(1)):
            msg = f"Unsupported link destination in seed content: {match.group(1)!r}"
            raise ContentSourceError(msg)
    return str(render_inline_markup(resolved))


def _replace_page_links(text: str, resolve_page: PageResolver | None) -> str:
    def replace(match: re.Match[str]) -> str:
        url = match.group(1)
        if not url.startswith("page:"):
            return match.group(0)
        page = _resolve_page(url.removeprefix("page:"), resolve_page)
        return f"]({page.get_url()})"

    return _LINK_RE.sub(replace, text)


def _link_destination(url: str, resolve_page: PageResolver | None) -> dict | str:
    if url.startswith("page:"):
        return block(
            "link_page",
            _resolve_page(url.removeprefix("page:"), resolve_page),
        )
    if not _is_safe_url(url):
        msg = f"Unsupported link destination in seed content: {url!r}"
        raise ContentSourceError(msg)
    return url


def _resolve_page(slug: str, resolve_page: PageResolver | None) -> Any:
    if resolve_page is None:
        msg = f"Cannot resolve page link {slug!r} without a page resolver."
        raise ContentSourceError(msg)
    page = resolve_page(slug)
    if page is None:
        msg = f"Page link target does not exist: {slug!r}"
        raise ContentSourceError(msg)
    return page


def _is_safe_url(url: str) -> bool:
    if url.startswith(("/", "#")):
        return True
    return urlsplit(url).scheme.lower() in {"http", "https", "mailto", "tel"}


__all__ = [
    "ContentSourceError",
    "load_markdown_file",
    "markdown_to_blocks",
    "optional_string",
    "require_string",
    "string_tuple",
]
