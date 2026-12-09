"""Seeded reusable header and footer snippets for email templates."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from django.core.exceptions import ImproperlyConfigured

from neuromancers_network.core.seeds import compose
from neuromancers_network.core.seeds.blocks import block
from neuromancers_network.core.seeds.blocks import stream_data
from neuromancers_network.core.utils import absolute_url

if TYPE_CHECKING:
    from wagtail_daisIE.notifications.models import EmailReusableBlock

HEADER_NAME = "Email header"
FOOTER_NAME = "Email footer"
TRANSACTIONAL_FOOTER_NAME = "Email footer (transactional)"
DEFAULT_UNSUBSCRIBE_TEXT = "Unsubscribe from these emails"


@dataclass(frozen=True)
class EmailComponents:
    """The reusable snippets every seeded template references."""

    header: EmailReusableBlock
    footer: EmailReusableBlock
    transactional_footer: EmailReusableBlock


def _required(mapping: dict, key: str, *, context: str) -> str:
    value = str(mapping.get(key) or "").strip()
    if not value:
        msg = f"{context}: missing required {key!r}."
        raise ImproperlyConfigured(msg)
    return value


def _section(content: list[dict]) -> dict:
    return block(
        "section",
        {
            "content": content,
            "design": {},
            "alignment": {},
            "audience": {},
        },
    )


def _link(text: str, url: str) -> dict:
    value = compose.url_link(text, url)
    value["design"] = {}
    return block("link", value)


def _header_content(data: dict) -> list[tuple]:
    text = _required(data, "text", context="components.header")
    return stream_data([_section([compose.header(text)])])


def _footer_links(data: dict) -> list[dict]:
    links = data.get("links")
    if not isinstance(links, list) or not links:
        msg = "components.footer: 'links' must be a non-empty list."
        raise ImproperlyConfigured(msg)
    content = []
    for index, link in enumerate(links):
        if not isinstance(link, dict):
            msg = f"components.footer.links[{index}] must be a mapping."
            raise ImproperlyConfigured(msg)
        text = _required(link, "text", context=f"components.footer.links[{index}]")
        url = str(link.get("url") or "").strip()
        path = str(link.get("path") or "").strip()
        if bool(url) == bool(path):
            msg = (
                f"components.footer.links[{index}] needs exactly one of "
                "'url' or 'path'."
            )
            raise ImproperlyConfigured(msg)
        content.append(_link(text, url or absolute_url(path)))
    return content


def _footer_content(data: dict, *, transactional: bool) -> list[tuple]:
    text_key = "transactional_text" if transactional else "notification_text"
    text = _required(data, text_key, context="components.footer")
    content: list[dict] = [
        block("divider", {"design": {}, "audience": {}}),
        compose.text(text),
        *_footer_links(data),
    ]
    if not transactional:
        unsubscribe_text = (
            str(data.get("unsubscribe_text") or "").strip() or DEFAULT_UNSUBSCRIBE_TEXT
        )
        content.append(_link(unsubscribe_text, "{{ unsubscribe_url }}"))
    return stream_data([_section(content)])


def _ensure_reusable(
    name: str,
    content: list[tuple],
    *,
    force: bool,
) -> EmailReusableBlock:
    from wagtail_daisIE.notifications.models import EmailReusableBlock  # noqa: PLC0415

    reusable, created = EmailReusableBlock.objects.get_or_create(name=name)
    if created or force or not reusable.content:
        reusable.content = content
        reusable.save()
    return reusable


def ensure_components(data: dict, *, force: bool) -> EmailComponents:
    """Create or refresh the reusable header and footer snippets."""
    if not isinstance(data, dict):
        msg = "content.yaml: 'components' must be a mapping."
        raise ImproperlyConfigured(msg)
    header = data.get("header")
    footer = data.get("footer")
    if not isinstance(header, dict) or not isinstance(footer, dict):
        msg = "content.yaml: components.header and components.footer are required."
        raise ImproperlyConfigured(msg)

    return EmailComponents(
        header=_ensure_reusable(
            HEADER_NAME,
            _header_content(header),
            force=force,
        ),
        footer=_ensure_reusable(
            FOOTER_NAME,
            _footer_content(footer, transactional=False),
            force=force,
        ),
        transactional_footer=_ensure_reusable(
            TRANSACTIONAL_FOOTER_NAME,
            _footer_content(footer, transactional=True),
            force=force,
        ),
    )


__all__ = [
    "FOOTER_NAME",
    "HEADER_NAME",
    "TRANSACTIONAL_FOOTER_NAME",
    "EmailComponents",
    "ensure_components",
]
