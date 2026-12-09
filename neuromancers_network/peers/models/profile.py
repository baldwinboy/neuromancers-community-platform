# ruff: noqa: PLC0415
from __future__ import annotations

import logging

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from taggit.managers import TaggableManager
from wagtail.search import index

from neuromancers_network.core.audit import record_audit
from neuromancers_network.core.models import Timestamped

from .tag import PeerProfileTag

logger = logging.getLogger(__name__)

PROVIDER_AGREEMENT_VERSION = "1"


def _audit_peer_status(profile, action: str, actor, *, reason: str = "") -> None:
    """Record a Peer/Verified status transition in the account audit trail."""
    try:
        record_audit(
            action=action,
            actor=actor,
            user=profile.user,
            event_type=action,
            changes={
                "peer_profile_id": profile.pk,
                "is_approved": profile.is_approved,
                "is_verified": profile.is_verified,
            },
            reason=reason,
        )
    except Exception:
        # The status change already committed; a failed audit must not undo it.
        logger.exception("Failed to audit %s for peer profile %s", action, profile.pk)


class PeerProfile(index.Indexed, Timestamped):  # type: ignore[django-manager-missing]
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="peer_profile",
    )
    bio = models.TextField(_("Bio"), blank=True)
    # Profile picture lives on UserProfile (all users get one)
    languages = models.ManyToManyField(
        "taxonomy.Language",
        blank=True,
        related_name="peers",
    )
    countries = models.ManyToManyField(
        "taxonomy.Country",
        blank=True,
        related_name="peers",
        verbose_name=_("Countries"),
    )
    tags = TaggableManager(
        blank=True,
        through=PeerProfileTag,
        to="taxonomy.AllowedTag",
    )

    # Peer terms & conditions — offered to seekers, snapshotted per request
    default_terms = models.TextField(_("Default terms & conditions"), blank=True)
    default_terms_updated_at = models.DateTimeField(
        _("Terms updated at"),
        null=True,
        blank=True,
    )
    # Named terms templates: [{"name": ..., "body": ...}]
    terms_templates = models.JSONField(
        _("Terms templates"),
        default=list,
        blank=True,
    )

    # Provider agreement — accepted before Stripe onboarding / publishing
    provider_agreement_accepted_at = models.DateTimeField(
        _("Provider agreement accepted at"),
        null=True,
        blank=True,
    )
    provider_agreement_version = models.CharField(
        _("Provider agreement version"),
        max_length=20,
        blank=True,
    )

    # Peer approval
    is_approved = models.BooleanField(_("Approved by moderator"), default=False)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_peers",
    )
    approved_at = models.DateTimeField(_("Approved at"), null=True, blank=True)

    # Peer verification
    is_verified = models.BooleanField(_("Verified by moderator"), default=False)
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="verified_peers",
    )
    verified_at = models.DateTimeField(_("Verified at"), null=True, blank=True)

    # Public profile & review preferences (defaults: public)
    show_review_rating = models.BooleanField(_("Show review rating"), default=True)
    show_rating_count = models.BooleanField(_("Show rating count"), default=True)
    show_sessions_count = models.BooleanField(_("Show sessions count"), default=True)
    accepts_reviews = models.BooleanField(_("Accepts reviews"), default=True)
    reviews_require_approval = models.BooleanField(
        _("Reviews require approval"),
        default=False,
    )

    class Meta:
        verbose_name = "Peer profile"
        verbose_name_plural = "Peer profiles"
        indexes = [
            models.Index(fields=["is_approved"], name="peers_peerprofile_approved_idx"),
        ]

    search_fields = [
        index.SearchField("bio"),
        index.RelatedFields("user", [index.SearchField("name")]),
        index.FilterField("is_approved"),
        index.FilterField("is_verified"),
        index.RelatedFields("countries", [index.FilterField("code")]),
        index.RelatedFields("languages", [index.FilterField("code")]),
        index.RelatedFields(
            "tags",
            [index.FilterField("is_active"), index.FilterField("slug")],
        ),
    ]

    def save(self, *args, **kwargs):
        if self.pk:
            previous = (
                PeerProfile.objects.filter(pk=self.pk)
                .values_list("default_terms", flat=True)
                .first()
            )
            if previous is not None and previous != self.default_terms:
                self.default_terms_updated_at = timezone.now()
                update_fields = kwargs.get("update_fields")
                if (
                    update_fields is not None
                    and "default_terms_updated_at" not in update_fields
                ):
                    kwargs["update_fields"] = [
                        *update_fields,
                        "default_terms_updated_at",
                    ]
        super().save(*args, **kwargs)

    def approve(self, reviewer=None):
        """Grant Peer status directly from the Peer list (not via an application)."""
        if self.is_approved:
            return False
        self.is_approved = True
        self.approved_by = reviewer
        self.approved_at = timezone.now()
        self.save(
            update_fields=[
                "is_approved",
                "approved_by",
                "approved_at",
                "updated_at",
            ],
        )
        _audit_peer_status(self, "peer_profile.granted", reviewer)
        return True

    def revoke_peer_status(self, reviewer=None, *, reason: str = "") -> bool:
        """Remove Peer status; the member's meetings drop out of eligibility."""
        if not self.is_approved:
            return False
        self.is_approved = False
        self.approved_by = reviewer
        self.approved_at = timezone.now()
        self.save(
            update_fields=[
                "is_approved",
                "approved_by",
                "approved_at",
                "updated_at",
            ],
        )
        _audit_peer_status(self, "peer_profile.revoked", reviewer, reason=reason)
        return True

    def verify(self, reviewer=None):
        self.is_verified = True
        self.verified_by = reviewer
        self.verified_at = timezone.now()
        self.save(
            update_fields=[
                "is_verified",
                "verified_by",
                "verified_at",
                "updated_at",
            ],
        )
        _audit_peer_status(self, "peer_profile.verified", reviewer)

    def unverify(self, reviewer=None):
        self.is_verified = False
        self.verified_by = reviewer
        self.verified_at = timezone.now()
        self.save(
            update_fields=[
                "is_verified",
                "verified_by",
                "verified_at",
                "updated_at",
            ],
        )
        _audit_peer_status(self, "peer_profile.unverified", reviewer)

    @property
    def display_title(self) -> str:
        return self.user.display_name

    @property
    def username(self) -> str:
        return self.user.username

    @property
    def is_live(self) -> bool:
        return bool(self.is_approved)

    @property
    def has_accepted_provider_agreement(self) -> bool:
        return self.provider_agreement_accepted_at is not None

    def get_absolute_url(self) -> str:
        from django.contrib.contenttypes.models import ContentType

        from neuromancers_network.core.models.pages import PeerIndexPage
        from neuromancers_network.core.models.pages import PeerProfileDetailPage

        page = PeerProfileDetailPage.objects.filter(
            source_content_type=ContentType.objects.get_for_model(type(self)),
            source_object_id=self.pk,
            live=True,
        ).first()
        if page is not None:
            url = page.get_url()
            if url:
                return url
        index = PeerIndexPage.objects.live().first()
        if index is not None:
            url = index.get_url()
            if url:
                return url
        return "/"
