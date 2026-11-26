"""Peer application submissions.

Every set of answers a member posts — the initial application and each
clarification response — is one :class:`PeerApplicationSubmission` row. The
rows form an ordered chain per application, so the admin, the applicant, the
approval audit and the audiences all read the same shape.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import Max
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from neuromancers_network.core.models import Timestamped
from neuromancers_network.peers.submissions import answer_items


class SubmissionKind(models.TextChoices):
    INITIAL = "initial", _("Initial application")
    CLARIFICATION = "clarification", _("Additional information")


class PeerApplicationSubmission(Timestamped):
    """One set of answers in an application's submission chain."""

    application = models.ForeignKey(
        "peers.PeerApplication",
        on_delete=models.CASCADE,
        related_name="submissions",
        db_index=True,
    )
    kind = models.CharField(
        _("Kind"),
        max_length=20,
        choices=SubmissionKind,
        default=SubmissionKind.INITIAL,
        db_index=True,
    )
    position = models.PositiveIntegerField(
        _("Position"),
        default=0,
        help_text=_("Order within the application's submission chain."),
    )
    schema = models.JSONField(
        _("Schema"),
        default=list,
        blank=True,
        help_text=_(
            "Ordered field definitions captured when the answers were posted: "
            "[{name, label, field_type, required, choices}].",
        ),
    )
    answers = models.JSONField(
        _("Answers"),
        default=dict,
        blank=True,
        help_text=_("Answers keyed by field name, matching the schema."),
    )
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="peer_application_submissions",
        verbose_name=_("Submitted by"),
    )
    submit_time = models.DateTimeField(_("Submitted at"), default=timezone.now)
    form_submission = models.OneToOneField(
        "wagtailforms.FormSubmission",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="peer_application_submission",
        verbose_name=_("Form submission"),
        help_text=_("Provenance only; answers are read from this row."),
    )

    class Meta:
        ordering = ["application", "position"]
        verbose_name = _("Application submission")
        verbose_name_plural = _("Application submissions")
        constraints = [
            models.UniqueConstraint(
                fields=["application", "position"],
                name="peers_peerappsub_application_position_uniq",
            ),
        ]
        indexes = [
            models.Index(
                fields=["application", "kind"],
                name="peers_peerappsub_app_kind_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.get_kind_display()} for application {self.application_id}"

    def save(self, *args, **kwargs):
        # New rows join the end of the chain unless a position is set.
        if self.pk is None and not self.position:
            latest = (
                PeerApplicationSubmission.objects.filter(
                    application_id=self.application_id,
                ).aggregate(latest=Max("position"))["latest"]
                or 0
            )
            self.position = latest + 1
        super().save(*args, **kwargs)

    def answer_items(self) -> list[dict[str, object]]:
        """Return answers in schema order, then any answers without a field."""
        return answer_items(self.schema, self.answers)
