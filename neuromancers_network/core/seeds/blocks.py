"""Reusable builders for every seeded DaisyUI block.

Seeders describe content as plain ``{"type": ..., "value": ...}`` dicts and
convert them once with :func:`stream_data` before saving a ``StreamField``.
Keeping the block shapes here means the page, form, feed and menu seeders all
emit the same classes, link types and empty designs.

No Django model imports at module level: this package is imported while the app
registry is still loading, and several callers resolve models lazily.
"""

from __future__ import annotations

from typing import Any

#: Classes every content column carries. Home is the only page that places a
#: block outside the column.
COLUMN_WIDTH = "w-full"
COLUMN_MAX_WIDTH = "max-w-7xl"
COLUMN_MARGIN_LEFT = "ml-auto"
COLUMN_MARGIN_RIGHT = "mr-auto"
COLUMN_PADDING = "p-4"

#: Destination block type used for ``{{ ... }}`` template strings.
DYNAMIC_LINK = "link_dynamic"
STATIC_LINK = "link_url"

_BLOCK_FIELD = "type"
_VALUE_FIELD = "value"


def stream_data(value: Any) -> Any:
    """Recursively convert ``{"type", "value"}`` dicts to ``(type, value)`` tuples.

    Wagtail ``StreamField`` values are nested lists of ``(block_type, value)``
    tuples; seeding code is far easier to read as dicts.
    """
    if isinstance(value, dict):
        if _BLOCK_FIELD in value and _VALUE_FIELD in value:
            return (value[_BLOCK_FIELD], stream_data(value[_VALUE_FIELD]))
        return {key: stream_data(val) for key, val in value.items()}
    if isinstance(value, list):
        return [stream_data(item) for item in value]
    if isinstance(value, tuple):
        return tuple(stream_data(item) for item in value)
    return value


def default_design() -> dict:
    """Return an empty design value.

    Seeded content inherits the theme's colours and typography; a non-empty
    design here would override them.
    """
    return {}


def block(block_type: str, value: Any) -> dict:
    """Return one stream block as ``{"type", "value"}``."""
    return {_BLOCK_FIELD: block_type, _VALUE_FIELD: value}


def link_destination(url: str) -> dict:
    """Return the link destination block for *url*.

    Template expressions (``{{ meeting.url }}``) must be resolved by the
    renderer, which only ``link_dynamic`` does; plain URLs are static links.
    """
    destination_type = DYNAMIC_LINK if "{{" in url else STATIC_LINK
    return block(destination_type, url)


def audience(value: list[str] | None = None) -> dict:
    """Return an audience field value."""
    return {"audience": value or []}


def content_column(
    content: list[dict],
    *,
    audience_keys: list[str] | None = None,
    alignment: dict | None = None,
) -> dict:
    """Wrap *content* in the standard centred, padded column.

    ``ColumnBlock`` is a spaced block, so ``design.size`` is a ``BlockSizeBlock``
    whose ``width`` key holds the ``width``/``max_width`` choices; ``ml-auto``
    and ``mr-auto`` centre that capped width.
    """
    return block(
        "column",
        {
            "content": content,
            "design": {
                "size": {
                    "width": {
                        "width": COLUMN_WIDTH,
                        "max_width": COLUMN_MAX_WIDTH,
                    },
                },
                "margin": {
                    "left": COLUMN_MARGIN_LEFT,
                    "right": COLUMN_MARGIN_RIGHT,
                },
                "padding": {"all_padding": COLUMN_PADDING},
                "spacing": {"all": "gap-4"},
            },
            "alignment": alignment or {},
            "audience": audience(audience_keys),
        },
    )
