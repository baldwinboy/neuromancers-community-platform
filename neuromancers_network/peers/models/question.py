from __future__ import annotations

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from neuromancers_network.core.models import Timestamped


class PeerApplicationQuestion(Timestamped):
    """One admin question and, optionally, the applicant's answer."""

    application = models.ForeignKey(
        "peers.PeerApplication",
        on_delete=models.CASCADE,
        related_name="questions",
        db_index=True,
    )
    question = models.TextField(_("Question"))
    asked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="peer_application_questions_asked",
    )
    asked_at = models.DateTimeField(_("Asked at"), default=timezone.now)
    answer = models.TextField(_("Answer"), blank=True, default="")
    answered_at = models.DateTimeField(_("Answered at"), null=True, blank=True)
    answered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="peer_application_questions_answered",
    )

    class Meta:
        ordering = ["asked_at", "pk"]
        verbose_name = _("Peer application question")
        verbose_name_plural = _("Peer application questions")
        constraints = [
            models.UniqueConstraint(
                fields=["application"],
                condition=models.Q(answered_at__isnull=True),
                name="peers_peerq_one_open_uniq",
            ),
        ]
        indexes = [
            models.Index(
                fields=["application", "answered_at"],
                name="peers_peerq_app_answered_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"Question for application {self.application_id}"

    @property
    def is_open(self) -> bool:
        return self.answered_at is None

    def clean(self):
        super().clean()
        if not (self.question or "").strip():
            raise ValidationError({"question": _("Enter a question.")})

        if self.answered_at is None:
            open_questions = type(self).objects.filter(
                application_id=self.application_id,
                answered_at__isnull=True,
            )
            if self.pk is not None:
                open_questions = open_questions.exclude(pk=self.pk)
            if open_questions.exists():
                raise ValidationError(
                    {"application": _("Only one question can be open at a time.")},
                )

    def record_answer(self, ans: str, *, answered_by=None):
        """Record an answer, append a clarification submission, and reset to pending."""
        from neuromancers_network.peers.models.application import PeerApplication  # noqa: PLC0415
        from neuromancers_network.peers.models.choices import PeerApplicationStatus  # noqa: PLC0415
        from neuromancers_network.peers.models.submission import SubmissionKind  # noqa: PLC0415
        from neuromancers_network.peers.submissions import record_submission  # noqa: PLC0415

        text = (ans or "").strip()
        if not text:
            msg = "An answer is required."
            raise ValueError(msg)
        if not self.is_open:
            msg = "This question has already been answered."
            raise ValueError(msg)

        with transaction.atomic():
            application = PeerApplication.objects.select_for_update().get(
                pk=self.application_id,
            )
            if application.is_approved:
                msg = "An approved application cannot be changed."
                raise ValueError(msg)

            self.answer = text
            self.answered_by = answered_by
            self.answered_at = timezone.now()
            self.save(
                update_fields=[
                    "answer",
                    "answered_by",
                    "answered_at",
                    "updated_at",
                ],
            )

            record_submission(
                application,
                kind=SubmissionKind.CLARIFICATION,
                schema=[
                    {
                        "name": "answer",
                        "label": _("Your answer"),
                        "field_type": "multiline",
                        "required": True,
                    },
                ],
                answers={"answer": text},
                submitted_by=answered_by,
            )

            application.status = PeerApplicationStatus.PENDING
            application.save(update_fields=["status", "updated_at"])

        return self
