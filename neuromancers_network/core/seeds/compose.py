"""Content blocks shared by the page, form and menu seeders.

Every builder returns a plain ``{"type": ..., "value": ...}`` dict; convert the
finished body with :func:`neuromancers_network.core.seeds.blocks.stream_data`.

Buttons use ``link_page``, ``link_url`` or ``link_dynamic`` destinations so the
renderer can resolve template expressions such as ``{{ meeting.url }}``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from neuromancers_network.core.seeds.blocks import block
from neuromancers_network.core.seeds.blocks import default_design
from neuromancers_network.core.seeds.blocks import link_destination

if TYPE_CHECKING:
    from collections.abc import Iterable

AudienceKeys = list[str] | None


def _audience(audience_keys: AudienceKeys) -> dict:
    return {"audience": audience_keys or []}


def _button_design() -> dict:
    return {
        "text": "",
        "icon": "",
        "icon_after": True,
        "make_parent_clickable": False,
        "design": default_design(),
        "audience": {},
    }


def header(text: str, *, audience_keys: AudienceKeys = None) -> dict:
    return block(
        "header",
        {
            "text": text,
            "design": default_design(),
            "audience": _audience(audience_keys),
        },
    )


def text(content: str, *, audience_keys: AudienceKeys = None) -> dict:
    return block(
        "text",
        {
            "text": content,
            "design": default_design(),
            "audience": _audience(audience_keys),
        },
    )


def rich_text(html: str, *, audience_keys: AudienceKeys = None) -> dict:
    return block(
        "rich_text",
        {
            "text": html,
            "design": default_design(),
            "audience": _audience(audience_keys),
        },
    )


def _stack_value(content: list[dict], audience_keys: AudienceKeys) -> dict:
    return {
        "content": content,
        "design": default_design(),
        "alignment": {},
        "audience": _audience(audience_keys),
    }


def stack(content: list[dict], *, audience_keys: AudienceKeys = None) -> dict:
    return block("stack", _stack_value(content, audience_keys))


def stack_inline(
    content: list[dict],
    *,
    audience_keys: AudienceKeys = None,
) -> dict:
    """Return a stack allowed inside full tab content."""
    return block("stack_inline", _stack_value(content, audience_keys))


def centered_button(button_block: dict, *, audience_keys: AudienceKeys = None) -> dict:
    return block(
        "column",
        {
            "content": [button_block],
            "design": default_design(),
            "alignment": {
                "content_align": "items-center",
                "content_justify": "",
            },
            "audience": _audience(audience_keys),
        },
    )


def tabs(items: list[dict]) -> dict:
    return block(
        "tabs",
        {
            "tabs": items,
            "style": "tabs-box",
            "size": "",
            "placement": "",
            "panel_design": {},
        },
    )


def tab(
    label: str,
    key: str,
    content: Iterable[dict | None],
    *,
    audience_keys: AudienceKeys = None,
) -> dict:
    return {
        "label": label,
        "key": key,
        "icon": None,
        "audience": _audience(audience_keys),
        "content": [item for item in content if item is not None],
    }


def button(
    text: str,
    destination: dict | str,
    *,
    new_tab: bool = False,
    audience_keys: AudienceKeys = None,
) -> dict:
    """Return a button linking to *destination*.

    *destination* is either a prebuilt link destination or a URL string, which
    goes through :func:`link_destination` so template strings stay dynamic.
    """
    resolved = (
        link_destination(destination) if isinstance(destination, str) else destination
    )
    value = _button_design()
    value.update(
        {
            "text": text,
            "destination": [resolved],
            "open_in_new_tab": new_tab,
            "audience": _audience(audience_keys),
        },
    )
    return block("button", value)


def page_button(
    text: str,
    page,
    *,
    audience_keys: AudienceKeys = None,
) -> dict | None:
    """Return a button linking to *page*, or ``None`` when it is missing."""
    if page is None:
        return None
    return button(text, block("link_page", page), audience_keys=audience_keys)


def page_link(  # noqa: PLR0913
    text: str,
    page,
    *,
    audience_keys: AudienceKeys = None,
    icon: str = "",
    icon_after: bool = True,
    label: str = "",
) -> dict:
    """Return a menu link value pointing at *page*."""
    value = {
        "text": text,
        "destination": [block("link_page", page)],
        "open_in_new_tab": False,
        "audience": _audience(audience_keys),
    }
    if icon:
        value.update({"icon": icon, "icon_after": icon_after, "label": label})
    return value


def link_list(heading: str, content: list[dict]) -> dict:
    """Return a footer/navigation link-list block."""
    return block(
        "link_list",
        {
            "heading": {"text": heading, "design": {}, "audience": {}},
            "content": content,
            "design": {},
            "audience": {},
        },
    )


def newsletter(audience, *, audience_keys: AudienceKeys = None) -> dict:
    """Return a manual-audience newsletter signup menu block."""
    return block(
        "newsletter",
        {
            "mode": "daisie",
            "action": "",
            "target_audience": audience,
            "method": "post",
            "email_field": "email",
            "placeholder": "Enter your email",
            "button_label": "Subscribe",
            "success_message": "Thanks! Please check your inbox.",
            "button_appearance": {},
            "design": {},
            "audience": _audience(audience_keys),
        },
    )


def url_link(
    text: str,
    url: str,
    *,
    audience_keys: AudienceKeys = None,
) -> dict:
    """Return a menu link value pointing at *url*."""
    return {
        "text": text,
        "destination": [link_destination(url)],
        "open_in_new_tab": False,
        "audience": _audience(audience_keys),
    }


def action(
    action_key: str,
    text: str,
    *,
    audience_keys: AudienceKeys = None,
    icon: str = "",
) -> dict:
    return block(
        "action",
        {
            "action": action_key,
            "target_expression": "",
            "button": {
                "text": text,
                "icon": icon,
                "icon_after": True,
                "make_parent_clickable": False,
                "design": default_design(),
                "audience": _audience(audience_keys),
            },
            "confirmation": {},
        },
    )


def layout_item(content: list[dict], *, audience_keys: AudienceKeys = None) -> dict:
    """Return one layout item, optionally limited to an audience."""
    return block(
        "layout_item",
        {
            "content": content,
            "design": default_design(),
            "audience": _audience(audience_keys),
            "visibility": {},
        },
    )


def action_form(
    action_key: str,
    button_text: str = "",
    *,
    audience_keys: AudienceKeys = None,
) -> dict:
    """Return an inline action form with a submit button."""
    form_block = block(
        "action_form",
        {
            "action": action_key,
            "target_expression": "",
            "fields": [],
            "button": _button_design() | {"text": button_text},
            "behaviour": "inline",
            "confirmation": [],
            "container_design": {},
            "fields_layout": {},
            "field_wrapper_layout": {},
            "visibility": {},
        },
    )
    if audience_keys:
        return layout_item([form_block], audience_keys=audience_keys)
    return form_block


def form_field_wrapper(field_name: str, *, audience_keys: AudienceKeys = None) -> dict:
    return block(
        "form_field_wrapper",
        {
            "field": field_name,
            "design": default_design(),
            "audience": _audience(audience_keys),
        },
    )
