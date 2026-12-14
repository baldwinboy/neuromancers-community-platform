# ruff: noqa: PLC0415
"""Admin-authored meeting, booking, refund and review form pages."""

from __future__ import annotations

import logging

from django.core.exceptions import PermissionDenied
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.db import models
from django.utils.translation import gettext_lazy as _
from modelcluster.fields import ParentalKey
from wagtail_daisIE.forms.fields import DaisieFormField
from wagtail_daisIE.forms.models import FormSubmissionError

from neuromancers_network.core.forms_pages import ProjectDaisieFormPage
from neuromancers_network.meetings.constants import MEETING_FORM_FIELDS

logger = logging.getLogger(__name__)


def _as_list(value) -> list:
    if value in (None, ""):
        return []
    if isinstance(value, (list, tuple)):
        return list(value)
    return [item.strip() for item in str(value).split(",") if item.strip()]


def _as_pk(value) -> int | None:
    """Return a positive integer pk from untrusted form data, or ``None``."""
    try:
        pk = int(str(value).strip())
    except TypeError, ValueError:
        return None
    return pk if pk > 0 else None


def _tier_rows(page, data):
    """Return the cleaned duration-tier rows from *data*, if present."""
    for field in page.get_form_fields():
        if getattr(field, "field_type", "") == "duration_tiers":
            return data.get(field.clean_name)
    return None


def _meeting_only_fields(data):
    """Drop fields that do not apply to the selected meeting type."""
    if data.get("meeting_type") != "group":
        for name in ("max_participants", "scheduled_at", "duration_minutes"):
            data.pop(name, None)
    else:
        data.pop("duration_tiers", None)
    return data


class MeetingFormField(DaisieFormField):
    page = ParentalKey(
        "meetings.MeetingFormPage",
        on_delete=models.CASCADE,
        related_name="form_fields",
    )


class MeetingFormPage(ProjectDaisieFormPage):
    template = "wagtail_daisIE/forms/form_page.html"
    parent_page_types = ["core.HomePage"]
    subpage_types: list[str] = []

    def create_instance_from_submission(self, form, submission=None):
        from neuromancers_network.meetings.services import apply_duration_tiers
        from neuromancers_network.meetings.services import create_meeting

        request = getattr(self, "_daisie_request", None)
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            raise FormSubmissionError(_("Sign in to create a session."))

        data = _meeting_only_fields(form.cleaned_data)
        fields = {
            key: data[key]
            for key in MEETING_FORM_FIELDS
            if key in data and data[key] not in (None, "")
        }
        for name in ("tags", "countries", "languages"):
            values = _as_list(data.get(name))
            if values:
                fields[name] = values
        try:
            meeting = create_meeting(peer=user, **fields)
            rows = _tier_rows(self, data)
            if rows:
                apply_duration_tiers(meeting, rows)
        except ValidationError as exc:
            raise FormSubmissionError(
                _("We could not create this session: %(error)s")
                % {"error": "; ".join(str(message) for message in exc.messages)},
            ) from exc
        except (PermissionDenied, ValueError) as exc:
            logger.warning("Meeting form submission failed: %s", exc)
            raise FormSubmissionError(
                _(
                    "We could not create this session. Check the details and "
                    "try again.",
                ),
            ) from exc
        return meeting


class MeetingEditFormField(DaisieFormField):
    page = ParentalKey(
        "meetings.MeetingEditFormPage",
        on_delete=models.CASCADE,
        related_name="form_fields",
    )


class MeetingEditFormPage(ProjectDaisieFormPage):
    """Host-facing edit page for an existing 1:1 or group meeting."""

    template = "wagtail_daisIE/forms/form_page.html"
    form_mode = "edit"
    parent_page_types = ["core.HomePage"]
    subpage_types: list[str] = []

    def get_form(self, *args, **kwargs):
        request = getattr(self, "_daisie_request", None)
        raw_value = None
        if request is not None:
            raw_value = request.GET.get("meeting") or request.POST.get("meeting")
        raw_pk = _as_pk(raw_value)
        if request is not None and raw_pk is not None:
            request.daisie_path_params = {
                **(getattr(request, "daisie_path_params", None) or {}),
                "pk": raw_pk,
            }
        form = super().get_form(*args, **kwargs)
        if raw_pk is not None and "meeting" in form.fields:
            form.fields["meeting"].initial = raw_pk
        return form

    def update_instance_from_submission(self, form, instance, submission=None):
        from neuromancers_network.meetings.services import apply_duration_tiers

        request = getattr(self, "_daisie_request", None)
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            raise FormSubmissionError(_("Sign in to edit this session."))
        if instance is None:
            raise FormSubmissionError(_("This session could not be found."))
        if instance.peer_id != user.pk and not getattr(user, "is_moderator", False):
            raise FormSubmissionError(_("You cannot edit this session."))

        data = _meeting_only_fields(form.cleaned_data)
        if data.get("meeting_type") != "group":
            instance.max_participants = None
        result = super().update_instance_from_submission(
            form,
            instance,
            submission=submission,
        )
        if result is None:
            raise FormSubmissionError(_("This session could not be updated."))
        rows = _tier_rows(self, form.cleaned_data)
        if rows:
            apply_duration_tiers(result, rows)
        return result


class BookingFormField(DaisieFormField):
    page = ParentalKey(
        "meetings.BookingFormPage",
        on_delete=models.CASCADE,
        related_name="form_fields",
    )


class BookingFormPage(ProjectDaisieFormPage):
    template = "wagtail_daisIE/forms/form_page.html"
    parent_page_types = ["core.HomePage"]
    subpage_types: list[str] = []

    def get_form(self, *args, **kwargs):
        from neuromancers_network.meetings.models import Meeting
        from neuromancers_network.meetings.models import MeetingStatus
        from neuromancers_network.peers.services import is_eligible_peer

        form = super().get_form(*args, **kwargs)
        request = getattr(self, "_daisie_request", None)
        if request is None or request.method != "GET":
            return form

        raw_pk = request.GET.get("meeting")
        if not raw_pk:
            return form
        meeting = (
            Meeting.objects.select_related("peer")
            .filter(pk=raw_pk, status=MeetingStatus.PUBLISHED)
            .first()
        )
        if meeting is None or not is_eligible_peer(meeting.peer):
            return form

        for name, target in self.get_model_field_map().items():
            if target == "meeting" and name in form.fields:
                form.fields[name].initial = str(meeting.pk)
                break
        return form

    def create_instance_from_submission(self, form, submission=None):
        from neuromancers_network.meetings.models import Meeting
        from neuromancers_network.meetings.models import MeetingStatus
        from neuromancers_network.meetings.services import create_booking

        request = getattr(self, "_daisie_request", None)
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            raise FormSubmissionError(_("Sign in to book a session."))

        data = form.cleaned_data
        from neuromancers_network.peers.services import is_eligible_peer

        meeting_pk = _as_pk(data.get("meeting"))
        meeting = (
            Meeting.objects.select_related("peer")
            .filter(
                pk=meeting_pk,
                status=MeetingStatus.PUBLISHED,
            )
            .first()
            if meeting_pk is not None
            else None
        )
        if meeting is None or not is_eligible_peer(meeting.peer):
            raise FormSubmissionError(
                _("This care provider is not currently available for bookings."),
            )

        session = {
            "requested_start_time": data.get("requested_start_time"),
            "requested_duration_minutes": data.get("requested_duration_minutes")
            or meeting.duration_minutes,
        }
        sessions = [session] if session["requested_start_time"] else []
        try:
            return create_booking(
                meeting=meeting,
                seeker=user,
                sessions=sessions,
                access_needs=data.get("access_needs"),
                peer_terms=data.get("peer_terms") or meeting.terms,
                terms_accepted=bool(data.get("agree_to_terms")),
            )
        except ValidationError as exc:
            raise FormSubmissionError(
                _("We could not create this booking: %(error)s")
                % {"error": "; ".join(str(message) for message in exc.messages)},
            ) from exc
        except (PermissionDenied, ValueError) as exc:
            logger.warning("Booking form submission failed: %s", exc)
            raise FormSubmissionError(
                _(
                    "We could not create this booking. Check the details and "
                    "try again.",
                ),
            ) from exc


class RefundRequestFormField(DaisieFormField):
    page = ParentalKey(
        "meetings.RefundRequestFormPage",
        on_delete=models.CASCADE,
        related_name="form_fields",
    )


class RefundRequestFormPage(ProjectDaisieFormPage):
    template = "wagtail_daisIE/forms/form_page.html"
    parent_page_types = ["core.HomePage"]
    subpage_types: list[str] = []

    def get_form(self, *args, **kwargs):
        form = super().get_form(*args, **kwargs)
        request = getattr(self, "_daisie_request", None)
        raw_pk = request.GET.get("meeting_request") if request is not None else None
        if raw_pk and "meeting_request" in form.fields:
            form.fields["meeting_request"].initial = raw_pk
        return form

    def create_instance_from_submission(self, form, submission=None):
        from neuromancers_network.meetings.models import MeetingRequest

        request = getattr(self, "_daisie_request", None)
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            raise FormSubmissionError(_("Sign in to request a refund."))

        data = form.cleaned_data
        request_pk = _as_pk(data.get("meeting_request"))
        meeting_request = (
            MeetingRequest.objects.filter(
                pk=request_pk,
                support_seeker=user,
            ).first()
            if request_pk is not None
            else None
        )
        if meeting_request is None:
            raise FormSubmissionError(_("This booking could not be found."))
        if (
            not meeting_request.price_paid
            or not meeting_request.stripe_payment_intent_id
        ):
            raise FormSubmissionError(_("This session has no payment to refund."))
        try:
            meeting_request.request_refund(
                data.get("reason", ""),
                amount=data.get("amount") or None,
            )
        except ValidationError as exc:
            raise FormSubmissionError(
                _("We could not request this refund: %(error)s")
                % {"error": "; ".join(str(message) for message in exc.messages)},
            ) from exc
        except (PermissionDenied, ValueError) as exc:
            logger.warning("Refund form submission failed: %s", exc)
            raise FormSubmissionError(
                _(
                    "We could not request this refund. Check the details and "
                    "try again.",
                ),
            ) from exc
        return meeting_request


class ReviewFormField(DaisieFormField):
    page = ParentalKey(
        "meetings.ReviewFormPage",
        on_delete=models.CASCADE,
        related_name="form_fields",
    )


class ReviewFormPage(ProjectDaisieFormPage):
    template = "wagtail_daisIE/forms/form_page.html"
    parent_page_types = ["core.HomePage"]
    subpage_types: list[str] = []

    def get_form(self, *args, **kwargs):
        form = super().get_form(*args, **kwargs)
        request = getattr(self, "_daisie_request", None)
        raw_pk = request.GET.get("meeting_request") if request is not None else None
        if raw_pk and "meeting_request" in form.fields:
            form.fields["meeting_request"].initial = raw_pk
        return form

    def create_instance_from_submission(self, form, submission=None):
        from neuromancers_network.meetings.models import MeetingRequest
        from neuromancers_network.meetings.models import MeetingRequestStatus
        from neuromancers_network.meetings.models import Review
        from neuromancers_network.meetings.models import ReviewStatus

        request = getattr(self, "_daisie_request", None)
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            raise FormSubmissionError(_("Sign in to write a review."))

        data = form.cleaned_data
        request_pk = _as_pk(data.get("meeting_request"))
        meeting_request = (
            MeetingRequest.objects.filter(
                pk=request_pk,
                support_seeker=user,
                status=MeetingRequestStatus.COMPLETED,
            ).first()
            if request_pk is not None
            else None
        )
        if meeting_request is None:
            raise FormSubmissionError(
                _("Only a completed session can be reviewed."),
            )
        if Review.objects.filter(meeting_request=meeting_request).exists():
            raise FormSubmissionError(_("You have already reviewed this session."))
        peer_profile = getattr(meeting_request.meeting.peer, "peer_profile", None)
        if peer_profile is not None and not peer_profile.accepts_reviews:
            raise FormSubmissionError(_("This care provider does not accept reviews."))
        status = (
            ReviewStatus.PENDING_APPROVAL
            if peer_profile is not None and peer_profile.reviews_require_approval
            else ReviewStatus.PUBLISHED
        )
        review = Review(
            meeting_request=meeting_request,
            reviewer=user,
            peer=meeting_request.meeting.peer,
            rating=data.get("rating"),
            comment=data.get("comment", ""),
            status=status,
        )
        try:
            review.full_clean()
            review.save()
        except (ValidationError, IntegrityError) as exc:
            raise FormSubmissionError(
                _("This review could not be saved. Check the rating and try again."),
            ) from exc
        return review
