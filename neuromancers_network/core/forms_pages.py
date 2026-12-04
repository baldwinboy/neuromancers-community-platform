"""Shared form-page block configuration.

All admin-authored form pages use this base so the padded form-field wrapper is
available everywhere, without changing the package-level ``FormContentBlock``.
"""

from __future__ import annotations

from collections.abc import Mapping
from collections.abc import Sequence

from django.core.exceptions import ValidationError
from django.db import models
from django.utils.module_loading import import_string
from django.utils.translation import gettext_lazy as _
from modelcluster.fields import ParentalKey
from wagtail import blocks
from wagtail.admin.panels import FieldPanel
from wagtail.fields import StreamField
from wagtail_daisIE.base_blocks import ThemedBlock
from wagtail_daisIE.base_blocks.compact import DaisieStreamBlock
from wagtail_daisIE.blocks.content import ALL_CONTENT_BLOCKS
from wagtail_daisIE.blocks.layout import ColumnBlock
from wagtail_daisIE.blocks.palettes import get_palette
from wagtail_daisIE.forms.blocks import FormContentBlock
from wagtail_daisIE.forms.blocks import FormFieldBlock
from wagtail_daisIE.forms.fields import DaisieFormField
from wagtail_daisIE.forms.models import DaisieFormPage

from neuromancers_network.core.page_mixins import AnonymousLoginOnAudienceDenialMixin

FORM_FIELD_BLOCK_TYPE = "form_field"
FORM_FIELD_WRAPPER_BLOCK_TYPE = "form_field_wrapper"
FORM_SUBMISSION_HANDLERS = {
    "peer_application": (
        "neuromancers_network.peers.submissions.record_initial_application"
    ),
}


def form_submission_handler_choices():
    return [(key, key.replace("_", " ").title()) for key in FORM_SUBMISSION_HANDLERS]


class FormFieldWrapperBlock(ThemedBlock):
    """Wrap one bound form field in an admin-designed container."""

    field = FormFieldBlock()

    class Meta:
        icon = "form"
        label = _("Form field (padded)")
        template = "core/blocks/form_field_wrapper.html"
        form_layout = blocks.BlockGroup(
            children=["field"],
            settings=["design"],
        )

    def get_context(self, value, parent_context=None):
        context = super().get_context(value, parent_context)
        # ThemedBlock does not copy ``form``; the nested FormFieldBlock needs it
        # to resolve the bound field during rendering.
        context["form"] = (parent_context or {}).get("form")
        return context


class ProjectColumnContentBlock(DaisieStreamBlock):
    """Column content that also accepts the page's placed form fields."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault(
            "local_blocks",
            [
                *get_palette("column_content"),
                (FORM_FIELD_BLOCK_TYPE, FormFieldBlock()),
                (FORM_FIELD_WRAPPER_BLOCK_TYPE, FormFieldWrapperBlock()),
            ],
        )
        super().__init__(*args, **kwargs)


class ProjectColumnBlock(ColumnBlock):
    """A column that can contain ``form_field`` and ``form_field_wrapper``."""

    content = ProjectColumnContentBlock()


class ProjectFormContentBlock(FormContentBlock):
    """Form body that accepts both plain and padded bound fields."""

    def __init__(self, *args, **kwargs):
        entries = [
            (name, ProjectColumnBlock() if name == "column" else child)
            for name, child in ALL_CONTENT_BLOCKS
        ]
        kwargs.setdefault(
            "local_blocks",
            [
                *entries,
                (FORM_FIELD_BLOCK_TYPE, FormFieldBlock()),
                (FORM_FIELD_WRAPPER_BLOCK_TYPE, FormFieldWrapperBlock()),
            ],
        )
        super().__init__(*args, **kwargs)


def _field_names_in(value):
    """Yield every placed field name, descending into layout containers.

    ``StreamValue`` is a ``MutableSequence``, not a ``list``, so containers
    such as ``column`` and ``stack`` are only reached when any sequence is
    traversed.
    """
    if hasattr(value, "block_type"):
        if value.block_type == FORM_FIELD_BLOCK_TYPE and value.value:
            yield value.value
        elif value.block_type == FORM_FIELD_WRAPPER_BLOCK_TYPE:
            name = (value.value or {}).get("field")
            if name:
                yield name
        yield from _field_names_in(value.value)
        return
    if isinstance(value, Mapping):
        for item in value.values():
            yield from _field_names_in(item)
        return
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        for item in value:
            yield from _field_names_in(item)


class ProjectDaisieFormPage(
    AnonymousLoginOnAudienceDenialMixin,
    DaisieFormPage,
):
    """Common base for project form pages with padded field wrappers."""

    body = StreamField(
        ProjectFormContentBlock(),
        blank=True,
        use_json_field=True,
        verbose_name=_("Body"),
        help_text=_(
            "Add content blocks and place the form's fields in any order. Fields "
            "that are not placed here are shown above the submit button.",
        ),
    )

    class Meta:
        abstract = True

    def get_context(self, request, *args, **kwargs):
        context = super().get_context(request, *args, **kwargs)
        context.setdefault("show_form", True)
        return context

    def get_placed_field_names(self):
        return list(_field_names_in(self.body))

    def clean(self):
        names = self.get_placed_field_names()
        seen = set()
        duplicates = []
        for name in names:
            if name in seen and name not in duplicates:
                duplicates.append(name)
            seen.add(name)
        if duplicates:
            message = _(
                "These form fields are placed more than once: %(names)s",
            ) % {"names": ", ".join(duplicates)}
            raise ValidationError({"body": message})
        super().clean()


class ConfigurableFormField(DaisieFormField):
    page = ParentalKey(
        "core.ConfigurableFormPage",
        on_delete=models.CASCADE,
        related_name="form_fields",
    )


class ConfigurableFormPage(ProjectDaisieFormPage):
    """Generic admin-authored form page with a configured submission handler."""

    parent_page_types = ["core.HomePage"]
    subpage_types: list[str] = []

    submission_handler = models.CharField(
        _("Submission handler"),
        max_length=128,
        blank=True,
        choices=form_submission_handler_choices,
        help_text=_(
            "Optional project handler that runs after the form submission is "
            "created. Leave blank for a plain form submission.",
        ),
    )

    content_panels = [
        *ProjectDaisieFormPage.content_panels,
        FieldPanel("submission_handler"),
    ]

    def clean(self):
        super().clean()
        if (
            self.submission_handler
            and self.submission_handler not in FORM_SUBMISSION_HANDLERS
        ):
            raise ValidationError(
                {"submission_handler": _("Unknown submission handler.")},
            )

    def get_submission_handler(self):
        path = FORM_SUBMISSION_HANDLERS.get(self.submission_handler)
        if not path:
            return None
        return import_string(path)

    def get_context(self, request, *args, **kwargs):
        context = super().get_context(request, *args, **kwargs)
        if self.submission_handler == "peer_application":
            from wagtail_daisIE.base_blocks.audience import evaluate_audience  # noqa: PLC0415

            context["show_form"] = evaluate_audience(["can_apply_as_peer"], request)
        return context

    def save_instance_from_submission(self, form, submission=None):
        handler = self.get_submission_handler()
        if handler is None:
            return super().save_instance_from_submission(form, submission)
        return handler(self, form, submission)
