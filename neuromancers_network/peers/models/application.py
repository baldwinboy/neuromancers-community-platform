# ruff: noqa: PLC0415
from django.conf import settings
from django.db import models
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from neuromancers_network.core.models import Timestamped
from neuromancers_network.peers.submissions import summary

from .choices import PeerApplicationStatus


class PeerApplication(Timestamped):
    """A member's application to become a care provider.

    All user-posted answers live in :class:`PeerApplicationSubmission` rows
    (``application.submissions``); the model itself only tracks lifecycle.
    Approval is one-way: once ``is_approved`` is set it can never be cleared.
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="peer_application",
    )
    is_approved = models.BooleanField(
        _("Approved"),
        default=False,
        help_text=_("Mirrors the approved status; toggling either keeps both in sync."),
    )
    status = models.CharField(
        _("Status"),
        max_length=40,
        choices=PeerApplicationStatus.choices,
        default=PeerApplicationStatus.PENDING,
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_applications",
    )
    reviewed_at = models.DateTimeField(_("Reviewed at"), null=True, blank=True)
    acknowledged_at = models.DateTimeField(
        _("Acknowledged at"),
        null=True,
        blank=True,
        db_index=True,
        help_text=_("Set when the applicant reads the approval notification."),
    )

    class Meta:
        verbose_name = _("Peer application")
        verbose_name_plural = _("Peer applications")

    def __str__(self):
        return f"{self.user} ({self.get_status_display()})"

    @property
    def is_locked(self) -> bool:
        """Approved applications are immutable apart from acknowledgement."""
        return bool(self.is_approved)

    def submission_summary(self) -> str:
        return summary(self)

    submission_summary.short_description = _("Answers")  # type: ignore[attr-defined]

    def _apply_status_rules(self) -> None:
        # An explicit terminal status wins; otherwise approval promotes it.
        if self.status == PeerApplicationStatus.APPROVED:
            self.is_approved = True
        elif self.status == PeerApplicationStatus.REJECTED:
            self.is_approved = False
        elif self.is_approved:
            self.status = PeerApplicationStatus.APPROVED

    def save(self, *args, **kwargs):
        self._apply_status_rules()
        if self.pk is not None:
            tracked = [
                field.attname
                for field in self._meta.concrete_fields
                if field.attname not in {"id", "updated_at", "acknowledged_at"}
            ]
            previous = (
                PeerApplication.objects.filter(pk=self.pk).values(*tracked).first()
            )
            if previous is not None and previous["is_approved"]:
                self._check_locked_update(previous)
        super().save(*args, **kwargs)

    def _check_locked_update(self, previous: dict) -> None:
        """Refuse edits to an application that has already been approved."""
        tracked = [
            field.attname
            for field in self._meta.concrete_fields
            if field.attname not in {"id", "updated_at", "acknowledged_at"}
        ]
        changed = [
            name for name in tracked if getattr(self, name) != previous.get(name)
        ]
        if changed:
            message = (
                "An approved peer application cannot be modified "
                f"(attempted to change: {', '.join(changed)})."
            )
            raise ValueError(message)

    def acknowledge(self, *, when=None) -> bool:
        """Record that the applicant acknowledged the approval."""
        if not self.is_approved or self.acknowledged_at is not None:
            return False
        self.acknowledged_at = when or timezone.now()
        models.Model.save(self, update_fields=["acknowledged_at", "updated_at"])
        return True

    def approve(self, reviewer=None):
        """Approve the application and mark the applicant's peer profile.

        Writes the immutable audit snapshot before anything else so a failed
        snapshot can never leave an approved application behind. Approval is
        one-way.
        """
        from neuromancers_network.peers.models.audit import PeersPeerApplicationAudit
        from neuromancers_network.peers.models.profile import PeerProfile

        if self.is_approved:
            profile, _created = PeerProfile.objects.get_or_create(user=self.user)
            return profile

        with transaction.atomic():
            approved_at = timezone.now()
            self.reviewed_by = reviewer
            self.reviewed_at = approved_at
            self.is_approved = True
            self.status = PeerApplicationStatus.APPROVED

            PeersPeerApplicationAudit.record(
                self,
                approved_by=reviewer,
                approved_at=approved_at,
            )
            models.Model.save(self)

            profile, _created = PeerProfile.objects.get_or_create(user=self.user)
            profile.is_approved = True
            profile.approved_by = reviewer
            profile.approved_at = approved_at
            profile.save()

        return profile

    def reject(self, reviewer=None):
        """Reject a pending application; approved ones must be revoked first."""
        if self.is_approved:
            message = "An approved application cannot be rejected"
            raise ValueError(message)
        self.is_approved = False
        self.status = PeerApplicationStatus.REJECTED
        self.reviewed_by = reviewer
        self.reviewed_at = timezone.now()
        self.save()

    def ask_question(self, qst: str, *, asked_by=None):
        """Open one clarification question and request additional information."""
        from .question import PeerApplicationQuestion

        text = (qst or "").strip()
        if not text:
            msg = "A question is required."
            raise ValueError(msg)
        if self.is_approved:
            msg = "An approved application cannot be changed."
            raise ValueError(msg)
        if self.questions.filter(answered_at__isnull=True).exists():
            msg = "Only one question can be open at a time."
            raise ValueError(msg)

        with transaction.atomic():
            self.status = PeerApplicationStatus.ADDITIONAL_INFORMATION_NEEDED
            self.save(update_fields=["status", "updated_at"])
            return PeerApplicationQuestion.objects.create(
                application=self,
                question=text,
                asked_by=asked_by,
            )

    def unreject(self, target: str, reviewer=None):
        """Move a rejected application back to pending or additional information."""
        allowed = {
            PeerApplicationStatus.PENDING,
            PeerApplicationStatus.ADDITIONAL_INFORMATION_NEEDED,
        }
        if target not in allowed:
            msg = "Unreject must target pending or additional information."
            raise ValueError(msg)
        if self.is_approved:
            msg = "An approved application cannot be unrejected."
            raise ValueError(msg)
        if self.status != PeerApplicationStatus.REJECTED:
            msg = "Only rejected applications can be unrejected."
            raise ValueError(msg)
        if (
            target == PeerApplicationStatus.ADDITIONAL_INFORMATION_NEEDED
            and not self.questions.filter(answered_at__isnull=True).exists()
        ):
            msg = "An open question is required for additional information."
            raise ValueError(msg)

        self.status = target
        self.reviewed_by = reviewer
        self.reviewed_at = timezone.now()
        self.save()
        return self
