"""Human-readable helpers for the peer application submission chain."""

from __future__ import annotations

import logging
from datetime import date
from datetime import datetime
from datetime import time
from decimal import Decimal
from pathlib import PurePosixPath
from typing import TYPE_CHECKING
from typing import Any
from urllib.parse import urlparse
from uuid import UUID

from django.db import transaction
from django.utils import timezone
from django.utils.functional import Promise
from django.utils.translation import gettext_lazy as _

if TYPE_CHECKING:
    from collections.abc import Iterable

logger = logging.getLogger(__name__)


UPLOAD_FIELD_TYPES = frozenset(
    {"attachments", "document", "image", "file"},
)


def display_value(value: Any) -> str:
    if isinstance(value, bool):
        return str(_("Yes") if value else _("No"))
    if isinstance(value, (list, tuple)):
        return ", ".join(display_value(item) for item in value)
    if isinstance(value, dict):
        return "; ".join(f"{humanize_key(key)}: {item}" for key, item in value.items())
    if value in (None, ""):
        return "—"
    return str(value)


def humanize_key(key: str) -> str:
    return str(key).replace("_", " ").replace("-", " ").strip().title()


def _choices_for(form_field) -> list[str]:
    raw = getattr(form_field, "choices", "") or ""
    if isinstance(raw, (list, tuple)):
        return [str(item).strip() for item in raw if str(item).strip()]
    return [line.strip() for line in str(raw).splitlines() if line.strip()]


def build_schema(form_fields: Iterable) -> list[dict[str, Any]]:
    """Return the ordered field definitions for *form_fields*."""
    schema: list[dict[str, Any]] = []
    for form_field in form_fields:
        name = getattr(form_field, "clean_name", "") or ""
        if not name:
            continue
        definition: dict[str, Any] = {
            "name": name,
            "label": str(getattr(form_field, "label", "") or humanize_key(name)),
            "field_type": str(getattr(form_field, "field_type", "") or ""),
            "required": bool(getattr(form_field, "required", False)),
        }
        choices = _choices_for(form_field)
        if choices:
            definition["choices"] = choices
        schema.append(definition)
    return schema


def answer_items(
    schema: Iterable[dict[str, Any]] | None,
    answers: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    """Return answers in schema order, then any answers without a field."""
    if not isinstance(schema, (list, tuple)):
        schema = []

    if not isinstance(answers, dict):
        return [
            {
                "name": "legacy",
                "label": _("Legacy answer data"),
                "value": display_value(answers),
                "field_type": "",
            },
        ]

    seen: set[str] = set()
    items: list[dict[str, Any]] = []

    for definition in schema:
        if not isinstance(definition, dict):
            continue
        name = definition.get("name")
        if not name or name in seen:
            continue
        seen.add(name)
        items.append(
            {
                "name": name,
                "label": definition.get("label") or humanize_key(name),
                "value": answers.get(name),
                "field_type": definition.get("field_type") or "",
            },
        )

    for name, value in answers.items():
        if name in seen:
            continue
        items.append(
            {
                "name": name,
                "label": humanize_key(name),
                "value": value,
                "field_type": "",
            },
        )

    return items


def _json_safe(value: Any) -> Any:
    """Return a JSON-serialisable copy of a form-data value."""
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, (Decimal, UUID)):
        return str(value)
    if isinstance(value, Promise):
        return str(value)
    return value


def record_submission(  # noqa: PLR0913
    application,
    *,
    kind: str,
    schema: list[dict[str, Any]],
    answers: dict[str, Any],
    submitted_by=None,
    form_submission=None,
    submit_time=None,
):
    """Append one set of answers to *application*'s submission chain."""
    from neuromancers_network.peers.models.submission import PeerApplicationSubmission  # noqa: PLC0415
    from neuromancers_network.peers.models.submission import SubmissionKind  # noqa: PLC0415

    if kind not in SubmissionKind.values:
        message = f"Unknown submission kind: {kind!r}"
        raise ValueError(message)
    if not isinstance(schema, list) or not isinstance(answers, dict):
        message = "schema must be a list and answers must be a dict"
        raise TypeError(message)

    return PeerApplicationSubmission.objects.create(
        application=application,
        kind=kind,
        schema=_json_safe(schema),
        answers=_json_safe(answers),
        submitted_by=submitted_by,
        form_submission=form_submission,
        submit_time=submit_time or timezone.now(),
    )


def submission_chain(application) -> list[dict[str, Any]]:
    """Return the application's submissions with labelled answers."""
    return [
        {
            "kind": submission.get_kind_display(),
            "submit_time": submission.submit_time,
            "rows": labelled_rows(submission.answer_items()),
        }
        for submission in application.submissions.all()
    ]


def labelled_rows(items: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for item in items:
        field_type = str(item.get("field_type") or "")
        rows.append(
            {
                "label": str(item["label"]),
                "value": display_value(item["value"]),
                "links": file_links(item["value"])
                if field_type in UPLOAD_FIELD_TYPES
                else [],
            },
        )
    return rows


def answer_rows(application) -> list[dict[str, Any]]:
    """Return the chain as ``[{kind, submit_time, rows}]`` for admin panels."""
    return submission_chain(application)


def initial_submission(application):
    from neuromancers_network.peers.models.submission import SubmissionKind  # noqa: PLC0415

    submissions = list(application.submissions.all())
    for submission in submissions:
        if submission.kind == SubmissionKind.INITIAL:
            return submission
    return submissions[0] if submissions else None


def summary(application, *, limit: int = 2, max_length: int = 100) -> str:
    """Return a short answer preview for admin list views."""
    submission = initial_submission(application)
    if submission is None:
        return "—"
    parts = [
        f"{item['label']}: {display_value(item['value'])}"
        for item in submission.answer_items()
        if item["value"] not in (None, "")
    ]
    return (" · ".join(parts[:limit]) or "—")[:max_length]


def _safe_url(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    if value.startswith("//"):
        return ""
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https", ""}:
        return ""
    return value


def file_links(value: Any) -> list[dict[str, str]]:
    """Return safe link metadata for stored upload values."""
    values = value if isinstance(value, (list, tuple)) else [value]
    links: list[dict[str, str]] = []
    for item in values:
        url = _safe_url(item)
        if not url:
            continue
        path = urlparse(url).path
        links.append(
            {
                "url": url,
                "label": PurePosixPath(path).name or url,
            },
        )
    return links


def audit_submission_chain(application) -> list[dict[str, Any]]:
    """Return a JSON-safe submission chain for the audit snapshot."""
    chain = submission_chain(application)
    for entry in chain:
        submit_time = entry.get("submit_time")
        if submit_time is not None and hasattr(submit_time, "isoformat"):
            entry["submit_time"] = submit_time.isoformat()
    return chain


def serialize_question(question) -> dict[str, Any]:
    return {
        "question": question.question,
        "asked_by": (
            question.asked_by.username if question.asked_by is not None else ""
        ),
        "asked_at": (
            question.asked_at.isoformat() if question.asked_at is not None else ""
        ),
        "answer": question.answer,
        "answered_by": (
            question.answered_by.username if question.answered_by is not None else ""
        ),
        "answered_at": (
            question.answered_at.isoformat() if question.answered_at is not None else ""
        ),
    }


def question_chain(application) -> list[dict[str, Any]]:
    """Return the clarification chain in JSON-safe audit form."""
    return [
        serialize_question(question)
        for question in application.questions.select_related(
            "asked_by",
            "answered_by",
        ).all()
    ]


def record_initial_application(page, form, submission=None):
    """Create the one peer application for the signed-in user."""
    from django.contrib.auth import get_user_model  # noqa: PLC0415
    from wagtail_daisIE.forms.models import FormSubmissionError  # noqa: PLC0415

    from neuromancers_network.peers.models import PeerApplication  # noqa: PLC0415

    request = getattr(page, "_daisie_request", None)
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        raise FormSubmissionError(_("Sign in to apply."))

    with transaction.atomic():
        get_user_model().objects.select_for_update().get(pk=user.pk)
        if PeerApplication.objects.filter(user=user).exists():
            raise FormSubmissionError(
                _("You have already submitted a peer application."),
            )

        application = PeerApplication.objects.create(user=user)
        record_submission(
            application,
            kind="initial",
            schema=build_schema(page.get_form_fields()),
            answers=submission.form_data if submission is not None else {},
            submitted_by=user,
            form_submission=submission,
            submit_time=(submission.submit_time if submission is not None else None),
        )
        return application
