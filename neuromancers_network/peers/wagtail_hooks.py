from __future__ import annotations

from typing import TYPE_CHECKING

import django_filters
from django import forms
from django.contrib.auth import get_user_model
from django.utils.translation import gettext_lazy as _
from wagtail import hooks
from wagtail.admin.filters import WagtailFilterSet
from wagtail.admin.panels import FieldPanel
from wagtail.admin.panels import FieldRowPanel
from wagtail.admin.panels import MultiFieldPanel
from wagtail.admin.panels import ObjectList
from wagtail.snippets.views.snippets import SnippetViewSet

from neuromancers_network.core.bulk_actions import ConfirmBulkAction
from neuromancers_network.core.views.viewset import HiddenFromSnippetIndexMixin
from neuromancers_network.peers.forms import PeerProfileAdminForm
from neuromancers_network.peers.models import PeerApplication
from neuromancers_network.peers.models import PeerApplicationStatus
from neuromancers_network.peers.models import PeerProfile
from neuromancers_network.peers.panels import PeerApplicationAnswersPanel
from neuromancers_network.users.models import UserProfile

if TYPE_CHECKING:
    from django.http import HttpRequest


def _visible_application_queryset(queryset, request):
    """Hide approved and rejected applications unless explicitly requested."""
    visibility = request.GET.get("visibility") or "open"

    if visibility == "rejected":
        return queryset.filter(status=PeerApplicationStatus.REJECTED)
    if visibility == "all":
        return queryset

    queryset = queryset.exclude(status=PeerApplicationStatus.REJECTED)
    requested_statuses = request.GET.getlist("status")
    if PeerApplicationStatus.APPROVED not in requested_statuses:
        queryset = queryset.exclude(status=PeerApplicationStatus.APPROVED)
    return queryset


class PeerApplicationFilterSet(WagtailFilterSet):
    visibility = django_filters.ChoiceFilter(
        label=_("Show"),
        method="filter_visibility",
        choices=(
            ("open", _("Open applications")),
            ("rejected", _("Rejected only")),
            ("all", _("All applications")),
        ),
    )

    class Meta:
        model = PeerApplication
        fields = ["status"]

    def filter_visibility(self, queryset, name, value):
        if value == "rejected":
            return queryset.filter(status=PeerApplicationStatus.REJECTED)
        if value == "all":
            return queryset
        return queryset.exclude(status=PeerApplicationStatus.REJECTED)


class PeerProfileFilterSet(WagtailFilterSet):
    class Meta:
        model = PeerProfile
        fields = ["is_approved", "is_verified", "countries", "languages"]


class UserProfileFilterSet(WagtailFilterSet):
    class Meta:
        model = UserProfile
        fields = ["user__accepted_tos", "visibility"]


class PeerApplicationViewSet(HiddenFromSnippetIndexMixin, SnippetViewSet):
    model = PeerApplication
    icon = "form"
    menu_label = _("Peer applications")
    menu_name = "peer_applications"
    menu_order = 1
    list_display = [
        "user",
        "status",
        "is_approved",
        "submission_summary",
        "acknowledged_at",
        "reviewed_by",
        "reviewed_at",
        "created_at",
    ]
    search_fields = ["user__username", "user__name"]
    filterset_class = PeerApplicationFilterSet
    panels = [
        FieldPanel("user"),
        PeerApplicationAnswersPanel(heading=_("Form answers")),
        FieldPanel("is_approved", read_only=True),
        FieldPanel("status", read_only=True),
        FieldPanel("reviewed_by", read_only=True),
        FieldPanel("reviewed_at", read_only=True),
        FieldPanel("acknowledged_at", read_only=True),
    ]
    list_per_page = 50

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if queryset is None:
            queryset = self.model._default_manager.all()  # noqa: SLF001

        queryset = queryset.prefetch_related("submissions", "questions")
        return _visible_application_queryset(queryset, request)


class PeerProfileViewSet(HiddenFromSnippetIndexMixin, SnippetViewSet):
    model = PeerProfile
    icon = "group"
    menu_label = _("Peer profiles")
    menu_name = "peer_profiles"
    menu_order = 2
    list_display = [
        "user",
        "is_approved",
        "is_verified",
        "approved_by",
        "approved_at",
        "default_terms_updated_at",
    ]
    search_fields = ["user__username", "user__name", "bio"]
    filterset_class = PeerProfileFilterSet
    list_per_page = 50
    edit_handler = ObjectList(
        [
            FieldPanel("user"),
            FieldPanel("bio"),
            FieldPanel("default_terms"),
            MultiFieldPanel(
                [
                    FieldPanel("is_approved", read_only=True),
                    FieldPanel("approved_by", read_only=True),
                    FieldPanel("approved_at", read_only=True),
                    FieldPanel("is_verified", read_only=True),
                    FieldPanel("verified_by", read_only=True),
                    FieldPanel("verified_at", read_only=True),
                ],
                heading=_("Approval"),
                classname="collapsed",
                help_text=_(
                    "Peer and Verified status are changed from the Peer list actions "
                    "so every change is audited.",
                ),
            ),
            MultiFieldPanel(
                [
                    FieldPanel("show_review_rating"),
                    FieldPanel("show_rating_count"),
                    FieldPanel("show_sessions_count"),
                    FieldPanel("accepts_reviews"),
                    FieldPanel("reviews_require_approval"),
                ],
                heading=_("Public profile"),
                classname="collapsed",
            ),
            MultiFieldPanel(
                [
                    FieldRowPanel(
                        [
                            FieldPanel(
                                "languages",
                                classname="w-combobox__menu col6",
                                widget=forms.CheckboxSelectMultiple,
                            ),
                            FieldPanel(
                                "countries",
                                classname="w-combobox__menu col6",
                                widget=forms.CheckboxSelectMultiple,
                            ),
                        ],
                    ),
                    FieldPanel("tags"),
                ],
                heading=_("Filters"),
                classname="collapsed",
            ),
        ],
        base_form_class=PeerProfileAdminForm,
    )


class UserProfileViewSet(HiddenFromSnippetIndexMixin, SnippetViewSet):
    model = UserProfile
    icon = "user"
    menu_label = _("Member profiles")
    menu_name = "user_profiles"
    menu_order = 3
    list_display = ["user", "visibility", "access_needs_visible_to_peer"]
    search_fields = ["user__username", "user__name"]
    filterset_class = UserProfileFilterSet
    panels = [
        FieldPanel("user"),
        FieldPanel("visibility"),
        FieldPanel("bio"),
        FieldPanel("access_needs"),
        FieldPanel("access_needs_visible_to_peer"),
    ]
    list_per_page = 50


class PeerApplicationBulkActionMixin:
    models = [PeerApplication]
    request: HttpRequest

    def get_all_objects_in_listing_query(self, parent_id):
        queryset = _visible_application_queryset(
            PeerApplication.objects.all(),
            self.request,
        )
        return queryset.values_list("pk", flat=True)


class ApprovePeerApplicationBulkAction(
    PeerApplicationBulkActionMixin,
    ConfirmBulkAction,
):
    models = [PeerApplication]
    display_name = _("Approve application")
    action_type = "approve"
    aria_label = _("Approve selected applications")
    icon = "check"
    confirm_message = _("Approve the selected peer applications?")
    action_button_text = _("Yes, approve")
    no_action_button_text = _("No, go back")

    def get_execution_context(self):
        return {"reviewer": self.request.user}

    @classmethod
    def execute_action(cls, objects, *, reviewer=None, **kwargs):
        for application in objects:
            application.approve(reviewer)
        return len(objects), 0


class RejectPeerApplicationBulkAction(
    PeerApplicationBulkActionMixin,
    ConfirmBulkAction,
):
    models = [PeerApplication]
    display_name = _("Reject application")
    action_type = "reject"
    aria_label = _("Reject selected applications")
    icon = "no"
    confirm_message = _("Reject the selected peer applications?")
    action_button_text = _("Yes, reject")
    no_action_button_text = _("No, go back")

    def get_execution_context(self):
        return {"reviewer": self.request.user}

    @classmethod
    def execute_action(cls, objects, *, reviewer=None, **kwargs):
        rejected = 0
        failed = 0
        for application in objects:
            try:
                application.reject(reviewer)
            except ValueError:
                failed += 1
                continue
            rejected += 1
        return rejected, failed


class GrantPeerStatusBulkAction(ConfirmBulkAction):
    models = [PeerProfile]
    display_name = _("Grant Peer status")
    action_type = "grant_peer_status"
    aria_label = _("Grant Peer status to selected members")
    icon = "check"
    confirm_message = _("Grant Peer status to the selected care providers?")
    action_button_text = _("Yes, grant")
    no_action_button_text = _("No, go back")

    def get_execution_context(self):
        return {"reviewer": self.request.user}

    @classmethod
    def execute_action(cls, objects, *, reviewer=None, **kwargs):
        granted = 0
        for profile in objects:
            if profile.approve(reviewer):
                granted += 1
        return granted, len(objects) - granted


class RevokePeerStatusBulkAction(ConfirmBulkAction):
    models = [PeerProfile]
    display_name = _("Revoke Peer status")
    action_type = "revoke_peer_status"
    aria_label = _("Revoke Peer status from selected members")
    icon = "no"
    confirm_message = _("Revoke Peer status from the selected care providers?")
    action_button_text = _("Yes, revoke")
    no_action_button_text = _("No, go back")

    def get_execution_context(self):
        return {"reviewer": self.request.user}

    @classmethod
    def execute_action(cls, objects, *, reviewer=None, **kwargs):
        revoked = 0
        for profile in objects:
            if profile.revoke_peer_status(reviewer):
                revoked += 1
        return revoked, len(objects) - revoked


class VerifyPeerBulkAction(ConfirmBulkAction):
    models = [PeerProfile]
    display_name = _("Verify")
    action_type = "verify"
    aria_label = _("Verify selected peers")
    icon = "check"
    confirm_message = _("Mark the selected peers as verified?")
    action_button_text = _("Yes, verify")
    no_action_button_text = _("No, go back")

    def get_execution_context(self):
        return {"reviewer": self.request.user}

    @classmethod
    def execute_action(cls, objects, *, reviewer=None, **kwargs):
        for profile in objects:
            profile.verify(reviewer)
        return len(objects), 0


class UnverifyPeerBulkAction(ConfirmBulkAction):
    models = [PeerProfile]
    display_name = _("Unverify")
    action_type = "unverify"
    aria_label = _("Unverify selected peers")
    icon = "no"
    confirm_message = _("Remove verification from the selected peers?")
    action_button_text = _("Yes, unverify")
    no_action_button_text = _("No, go back")

    def get_execution_context(self):
        return {"reviewer": self.request.user}

    @classmethod
    def execute_action(cls, objects, *, reviewer=None, **kwargs):
        for profile in objects:
            profile.unverify(reviewer)
        return len(objects), 0


class ResetTosBulkAction(ConfirmBulkAction):
    models = [UserProfile]
    display_name = _("Reset Terms acceptance")
    action_type = "reset_tos"
    aria_label = _("Reset Terms acceptance for selected members")
    icon = "warning"
    confirm_message = _("Require the selected members to accept the Terms again?")
    action_button_text = _("Yes, reset")
    no_action_button_text = _("No, go back")

    def get_all_objects_in_listing_query(self, parent_id):
        """Honour the listing filters so select-all reproduces the filter."""
        queryset = UserProfile.objects.all()
        filterset_class = UserProfileViewSet.filterset_class
        if filterset_class is not None:
            filterset = filterset_class(data=self.request.GET, queryset=queryset)
            if filterset.is_valid():
                queryset = filterset.qs
        return queryset.values_list("pk", flat=True)

    @classmethod
    def execute_action(cls, objects, **kwargs):
        user_ids = [profile.user_id for profile in objects]
        updated = (
            get_user_model()
            .objects.filter(
                pk__in=user_ids,
                accepted_tos=True,
            )
            .update(accepted_tos=False)
        )
        return updated, 0


class UnrejectToPendingBulkAction(
    PeerApplicationBulkActionMixin,
    ConfirmBulkAction,
):
    display_name = _("Unreject to pending")
    action_type = "unreject_pending"
    aria_label = _("Return selected applications to pending")
    icon = "undo"
    confirm_message = _("Return the selected rejected applications to pending?")
    action_button_text = _("Yes, return to pending")
    no_action_button_text = _("No, go back")

    def get_execution_context(self):
        return {"reviewer": self.request.user}

    @classmethod
    def execute_action(cls, objects, *, reviewer=None, **kwargs):
        updated = 0
        for application in objects:
            try:
                application.unreject(
                    PeerApplicationStatus.PENDING,
                    reviewer,
                )
            except ValueError:
                continue
            updated += 1
        return updated, len(objects) - updated


class UnrejectToAdditionalInformationBulkAction(
    PeerApplicationBulkActionMixin,
    ConfirmBulkAction,
):
    display_name = _("Unreject to additional information")
    action_type = "unreject_additional"
    aria_label = _("Return selected applications to additional information")
    icon = "undo"
    confirm_message = _(
        "Return the selected rejected applications to additional information?",
    )
    action_button_text = _("Yes, request more information")
    no_action_button_text = _("No, go back")

    def get_execution_context(self):
        return {"reviewer": self.request.user}

    @classmethod
    def execute_action(cls, objects, *, reviewer=None, **kwargs):
        updated = 0
        for application in objects:
            try:
                application.unreject(
                    PeerApplicationStatus.ADDITIONAL_INFORMATION_NEEDED,
                    reviewer,
                )
            except ValueError:
                continue
            updated += 1
        return updated, len(objects) - updated


class AskQuestionForm(forms.Form):
    question = forms.CharField(
        label=_("Question"),
        max_length=4000,
        widget=forms.Textarea(attrs={"rows": 5}),
    )


class AskQuestionBulkAction(
    PeerApplicationBulkActionMixin,
    ConfirmBulkAction,
):
    form_class = AskQuestionForm
    template_name = "wagtailadmin/bulk_actions/confirmation/ask_question.html"
    display_name = _("Ask a question")
    action_type = "ask_question"
    aria_label = _("Ask the applicant a question")
    icon = "help"
    confirm_message = _("Ask this applicant one clarification question?")
    action_button_text = _("Send question")
    no_action_button_text = _("No, go back")

    def get_execution_context(self):
        return {
            "question": self.cleaned_form.cleaned_data["question"],
            "asked_by": self.request.user,
        }

    @classmethod
    def execute_action(cls, objects, *, question, asked_by, **kwargs):
        if len(objects) != 1:
            return 0, len(objects)

        try:
            objects[0].ask_question(question, asked_by=asked_by)
        except ValueError:
            return 0, 1
        return 1, 0


for action_class in [
    ApprovePeerApplicationBulkAction,
    RejectPeerApplicationBulkAction,
    UnrejectToPendingBulkAction,
    UnrejectToAdditionalInformationBulkAction,
    AskQuestionBulkAction,
    GrantPeerStatusBulkAction,
    RevokePeerStatusBulkAction,
    VerifyPeerBulkAction,
    UnverifyPeerBulkAction,
    ResetTosBulkAction,
]:
    hooks.register("register_bulk_action", action_class)
