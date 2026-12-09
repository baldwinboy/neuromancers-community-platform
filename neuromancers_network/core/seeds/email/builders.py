"""Build validated email specs and MJML body streams for seeded templates.

Copy lives in ``content.yaml``; these builders own the structure and defaults so
every allauth and event email renders the same reusable header, body section and
footer. The value shapes reuse the project's page seed helpers because the email
blocks subclass the same web blocks.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from django.core.exceptions import ImproperlyConfigured

from neuromancers_network.core.seeds import compose
from neuromancers_network.core.seeds.blocks import block
from neuromancers_network.core.seeds.blocks import stream_data

if TYPE_CHECKING:
    from neuromancers_network.core.seeds.email.components import EmailComponents

DEFAULT_EVENT_BUTTON = "Open your dashboard"


@dataclass(frozen=True)
class EmailSpec:
    """One curated email template's copy and call to action."""

    name: str
    subject: str
    preheader: str
    heading: str
    text: str
    button: str = ""
    url: str = ""


def _required(mapping: dict, key: str, *, context: str) -> str:
    value = str(mapping.get(key) or "").strip()
    if not value:
        msg = f"{context}: missing required {key!r}."
        raise ImproperlyConfigured(msg)
    return value


def _optional(mapping: dict, key: str) -> str:
    return str(mapping.get(key) or "").strip()


def build_allauth_spec(prefix: str, label: object, entry: dict) -> EmailSpec:
    """Return the spec for one allauth email prefix."""
    subject = _required(entry, "subject", context=prefix)
    text = _required(entry, "text", context=prefix)
    button = _optional(entry, "button")
    url = _optional(entry, "url")
    if button and not url:
        msg = f"{prefix}: a button requires an explicit 'url'."
        raise ImproperlyConfigured(msg)
    return EmailSpec(
        name=f"Authentication — {label}",
        subject=subject,
        preheader=_optional(entry, "preheader"),
        heading=_optional(entry, "heading") or subject,
        text=text,
        button=button,
        url=url,
    )


def build_event_spec(
    key: str,
    label: object,
    entry: dict,
    *,
    dashboard_url: str,
) -> EmailSpec:
    """Return the spec for one notification event key."""
    subject = _required(entry, "subject", context=key)
    text = _required(entry, "text", context=key)
    button = str(entry.get("button", DEFAULT_EVENT_BUTTON) or "").strip()
    url = _optional(entry, "url")
    if button and not url:
        url = dashboard_url
    return EmailSpec(
        name=_optional(entry, "name") or str(label),
        subject=subject,
        preheader=_optional(entry, "preheader"),
        heading=_optional(entry, "heading") or subject,
        text=text,
        button=button,
        url=url,
    )


def build_body(
    spec: EmailSpec,
    components: EmailComponents,
    *,
    transactional: bool,
) -> list[tuple]:
    """Return the EmailTemplate content stream for *spec*."""
    leaves = [
        compose.header(spec.heading),
        compose.text(spec.text),
    ]
    if spec.button:
        leaves.append(compose.button(spec.button, spec.url))

    footer = components.transactional_footer if transactional else components.footer

    return stream_data(
        [
            block("reusable", {"reusable": components.header}),
            block(
                "section",
                {
                    "content": leaves,
                    "design": {},
                    "alignment": {},
                    "audience": {},
                },
            ),
            block("reusable", {"reusable": footer}),
        ],
    )


__all__ = [
    "DEFAULT_EVENT_BUTTON",
    "EmailSpec",
    "build_allauth_spec",
    "build_body",
    "build_event_spec",
]
