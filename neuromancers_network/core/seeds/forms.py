"""Seeded form pages and their fields.

SEED-7 owns the care provider application (copy and fields from
``core/seeds/peer_application/content.yaml``), SEED-8 owns the booking form,
and the contact form is reconciled here as well.

Field rows are created with an explicit ``sort_order`` because
``AbstractFormField`` orders by it; leaving it implicit makes the rendered
field order depend on insertion timing.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING
from typing import Any

from neuromancers_network.core.seeds.blocks import content_column
from neuromancers_network.core.seeds.blocks import stream_data
from neuromancers_network.core.seeds.compose import action_form
from neuromancers_network.core.seeds.compose import form_field_wrapper
from neuromancers_network.core.seeds.compose import header
from neuromancers_network.core.seeds.compose import text
from neuromancers_network.core.seeds.contact.loader import load_contact_seed
from neuromancers_network.core.seeds.feeds import feed_block
from neuromancers_network.core.seeds.markdown import markdown_to_blocks
from neuromancers_network.core.seeds.peer_application.loader import (
    load_peer_application_seed,
)

if TYPE_CHECKING:
    from collections.abc import Iterable

#: Loader field types that do not exist in Wagtail's form builder.
YAML_TO_WAGTAIL_FIELD_TYPE = {"select": "dropdown"}

#: Slugs whose body is written by this module rather than ``_page_body``.
FORM_BODY_SLUGS: frozenset[str] = frozenset(
    {
        "care-provider-application",
        "care-provider-application-received",
        "booking",
        "contact",
    },
)


class FormSeedError(RuntimeError):
    """Raised when a seeded form cannot be reconciled."""


@dataclass(frozen=True)
class FieldSpec:
    """One seeded form field."""

    name: str
    label: str
    field_type: str
    required: bool
    help_text: str = ""
    choices: tuple[str, ...] = ()
    model_field: str = ""


BOOKING_FIELDS: tuple[FieldSpec, ...] = (
    FieldSpec(
        "meeting",
        "Meeting",
        "singleline",
        required=True,
        model_field="meeting",
    ),
    FieldSpec("requested_start_time", "Preferred start", "datetime", required=True),
    FieldSpec(
        "requested_duration_minutes",
        "Duration (minutes)",
        "number",
        required=False,
    ),
    FieldSpec("access_needs", "Access needs", "multiline", required=False),
    FieldSpec(
        "agree_to_terms",
        "I agree to the meeting terms",
        "checkbox",
        required=True,
    ),
)


def _child(home, slug: str):
    return home.get_children().filter(slug=slug).first()


def _ensure_fields(page, specs: Iterable[FieldSpec], *, force: bool) -> None:
    """Reconcile the page's field rows in spec order."""
    if not force and page.form_fields.exists():
        return
    page.form_fields.all().delete()
    model = page.form_fields.model
    for sort_order, spec in enumerate(specs):
        model.objects.create(
            page=page,
            sort_order=sort_order,
            label=spec.label,
            clean_name=spec.name,
            field_type=spec.field_type,
            required=spec.required,
            help_text=spec.help_text,
            choices="\n".join(spec.choices),
            model_field=spec.model_field,
        )


def _ensure_body(page, blocks: list[dict], *, force: bool) -> None:
    if page.body and not force:
        return
    page.body = stream_data(blocks)
    page.save_revision().publish()


def _application_field_specs(spec: dict) -> list[FieldSpec]:
    return [
        FieldSpec(
            name=item["name"],
            label=item["label"],
            field_type=YAML_TO_WAGTAIL_FIELD_TYPE.get(item["type"], item["type"]),
            required=item["required"],
            help_text=item["help_text"],
            choices=tuple(item["choices"]),
        )
        for item in spec["fields"]
    ]


def _intro_blocks(spec: dict) -> list[dict]:
    blocks = []
    for item in spec["intro"]:
        if item["type"] == "header":
            blocks.append(header(item["text"]))
        elif item["type"] == "text":
            blocks.append(text(item["text"]))
    return blocks


def _section_blocks(section: dict, *, audience_keys: list[str]) -> list[dict]:
    blocks: list[dict] = []
    for item in section["blocks"]:
        block_type = item["type"]
        if block_type == "header":
            blocks.append(header(item["text"], audience_keys=audience_keys))
        elif block_type == "text":
            blocks.append(text(item["text"], audience_keys=audience_keys))
        elif block_type == "fields":
            blocks.extend(
                form_field_wrapper(name, audience_keys=audience_keys)
                for name in item["names"]
            )
        elif block_type == "feed":
            feed = feed_block(item["feed"], audience_keys=audience_keys)
            if feed is None:
                message = f"Application section feed {item['feed']!r} is missing."
                raise FormSeedError(message)
            blocks.append(feed)
        elif block_type == "action_form":
            blocks.append(
                action_form(
                    item["action"],
                    item.get("button_text", ""),
                    audience_keys=audience_keys,
                ),
            )
    return blocks


def _application_body(spec: dict) -> list[dict]:
    blocks = _intro_blocks(spec)
    for section in spec["sections"]:
        blocks.extend(
            _section_blocks(
                section,
                audience_keys=[section["audience"]],
            ),
        )
    return [content_column(blocks)]


def _success_body(spec: dict) -> list[dict]:
    blocks = []
    for item in spec["blocks"]:
        if item["type"] == "header":
            blocks.append(header(item["text"]))
        elif item["type"] == "text":
            blocks.append(text(item["text"]))
    return [content_column(blocks)]


def seed_application_pages(home, *, force: bool) -> None:
    """Seed the application page, its success page and their fields."""
    document = load_peer_application_seed()
    application_spec: dict[str, Any] = document["application"]
    success_spec: dict[str, Any] = document["success_page"]

    app = _child(home, application_spec["slug"])
    received = _child(home, success_spec["slug"])
    if app is None or received is None:
        message = "Application and success pages must exist before seeding fields."
        raise FormSeedError(message)

    app = app.specific
    received = received.specific

    _ensure_fields(app, _application_field_specs(application_spec), force=force)
    _ensure_body(app, _application_body(application_spec), force=force)
    app.submit_label = application_spec["submit_label"]
    app.success_redirect_page = received
    app.save_revision().publish()

    _ensure_body(received, _success_body(success_spec), force=force)


def seed_booking_form(home, *, force: bool) -> None:
    """Seed the booking page's fields and terms display."""
    page = _child(home, "booking")
    if page is None:
        message = "Booking page must exist before seeding its fields."
        raise FormSeedError(message)
    page = page.specific

    _ensure_fields(page, BOOKING_FIELDS, force=force)
    _ensure_body(
        page,
        [content_column([text("Terms: {{ meeting.terms }}")])],
        force=force,
    )


def _contact_field_specs(spec: dict) -> list[FieldSpec]:
    return [
        FieldSpec(
            name=item["name"],
            label=item["label"],
            field_type=YAML_TO_WAGTAIL_FIELD_TYPE.get(item["type"], item["type"]),
            required=item["required"],
            choices=tuple(item["choices"]),
            model_field=item["model_field"],
        )
        for item in spec["fields"]
    ]


def seed_contact_form(home, *, force: bool) -> None:
    """Seed the contact page's fields and intro copy."""
    page = _child(home, "contact")
    if page is None:
        message = "Contact page must exist before seeding its fields."
        raise FormSeedError(message)
    page = page.specific

    spec = load_contact_seed()
    _ensure_fields(page, _contact_field_specs(spec), force=force)
    _ensure_body(
        page,
        [content_column(markdown_to_blocks(spec["body"]))],
        force=force,
    )


def seed_form_pages(home, *, force: bool = False) -> None:
    """Reconcile every form page this module owns."""
    seed_application_pages(home, force=force)
    seed_booking_form(home, force=force)
    seed_contact_form(home, force=force)


def seed_forms(*, force: bool = False) -> None:
    """Create or update the seeded form pages and their fields."""
    from neuromancers_network.core.seeds.pages import seed_pages  # noqa: PLC0415

    seed_pages(force=force)


__all__ = [
    "BOOKING_FIELDS",
    "FORM_BODY_SLUGS",
    "FieldSpec",
    "FormSeedError",
    "seed_form_pages",
    "seed_forms",
]
