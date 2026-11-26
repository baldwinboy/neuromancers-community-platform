"""Append-only approval audit for peer applications."""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from neuromancers_network.core.models import Timestamped


class PeersPeerApplicationAudit(Timestamped):
    """Immutable snapshot taken when a peer application is approved.

    Rows are written by :meth:`peers.models.application.PeerApplication.approve`
    and must never change, so the approved state remains verifiable even after
    the application is edited, retried or deleted.
    """

    application = models.ForeignKey(
        "peers.PeerApplication",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audits",
        verbose_name=_("Application"),
        help_text=_("Null when the source application has been deleted."),
    )
    user_id_snapshot = models.PositiveBigIntegerField(
        _("Applicant id"),
        null=True,
        blank=True,
    )
    applicant_label = models.CharField(
        _("Applicant"),
        max_length=255,
        blank=True,
        help_text=_("Username and email at approval time."),
    )
    submission = models.JSONField(
        _("Submission"),
        default=list,
        blank=True,
        help_text=_("Ordered submission chain at approval time."),
    )
    questions = models.JSONField(
        _("Clarification questions"),
        default=list,
        blank=True,
        help_text=_("Question and answer chain at approval time."),
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="peer_application_audits",
    )
    approved_at = models.DateTimeField(_("Approved at"))
    submitted_at = models.DateTimeField(_("Application submitted at"), null=True)

    class Meta:
        ordering = ["-approved_at"]
        verbose_name = _("Peer application audit")
        verbose_name_plural = _("Peer application audits")
        indexes = [
            models.Index(
                fields=["application", "-approved_at"],
                name="peers_peeraudit_app_time_idx",
            ),
        ]

    def __str__(self) -> str:
        return (
            f"Approval of application {self.application_id} "
            f"at {self.approved_at:%Y-%m-%d}"
        )

    @classmethod
    def snapshot(cls, application, *, approved_by=None, approved_at=None):
        """Build (but do not save) an audit row for *application*."""
        from neuromancers_network.peers.submissions import audit_submission_chain  # noqa: PLC0415
        from neuromancers_network.peers.submissions import question_chain  # noqa: PLC0415

        first = (
            application.submissions.order_by("position")
            .values_list("submit_time", flat=True)
            .first()
        )
        applicant = application.user
        return cls(
            application=application,
            user_id_snapshot=application.user_id,
            applicant_label=f"{applicant.username} <{applicant.email}>",
            submission=audit_submission_chain(application),
            questions=question_chain(application),
            approved_by=approved_by,
            approved_at=approved_at or timezone.now(),
            submitted_at=first,
        )

    @classmethod
    def record(cls, application, *, approved_by=None, approved_at=None):
        """Create and save an audit row for *application*."""
        audit = cls.snapshot(
            application,
            approved_by=approved_by,
            approved_at=approved_at,
        )
        audit.save()
        return audit

    def save(self, *args, **kwargs):
        if self.pk is not None:
            message = "Peer application audits are append-only and cannot be modified."
            raise ValueError(message)
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        message = "Peer application audits cannot be deleted."
        raise ValueError(message)
