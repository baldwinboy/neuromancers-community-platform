"""Member-facing download of a ready data export."""

from __future__ import annotations

from pathlib import Path

from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import FileResponse
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.generic import DetailView
from django.views.generic import TemplateView
from django.views.generic import View

from .export import verify_export_download_token
from .models import AccountDeletionRequest
from .models import DataExportRequest
from .models import DeletionStatus
from .models import ExportStatus
from .models import SupportMessage
from .models import SupportTicket
from .selectors import user_support_tickets
from .services import cancel_account_deletion
from .tokens import read_deletion_cancel_token


class DataExportDownloadView(View):
    """Stream a ready export to its owner (or staff) via a signed link."""

    def get(self, request, pk, token):
        if not verify_export_download_token(pk, token):
            raise Http404
        export = get_object_or_404(
            DataExportRequest,
            pk=pk,
            status=ExportStatus.READY,
        )

        user = request.user
        is_owner = (
            getattr(user, "is_authenticated", False) and user.pk == export.user_id
        )
        if not (is_owner or getattr(user, "is_staff", False)):
            message = "You do not have access to this export"
            raise PermissionDenied(message)

        if export.expires_at is not None and export.expires_at < timezone.now():
            raise Http404
        if not export.file:
            raise Http404

        return FileResponse(
            export.file.open("rb"),
            as_attachment=True,
            filename=Path(export.file.name or "export").name,
        )


@method_decorator(never_cache, name="dispatch")
class AccountDeletionCancelView(View):
    """Confirm and cancel a pending account deletion from a signed link."""

    template_name = "moderation/deletion_cancel.html"

    def get(self, request, token):
        deletion = self._pending_deletion(token)
        if deletion is None:
            return self._invalid(request)
        return render(
            request,
            self.template_name,
            {"deletion": deletion, "token": token, "state": "confirm"},
        )

    def post(self, request, token):
        payload = read_deletion_cancel_token(token)
        if payload is None:
            return self._invalid(request)
        with transaction.atomic():
            deletion = (
                AccountDeletionRequest.objects.select_for_update()
                .select_related("user")
                .filter(
                    pk=payload["deletion_id"],
                    user_id=payload["user_id"],
                    status=DeletionStatus.PENDING,
                )
                .first()
            )
            if deletion is None:
                return self._invalid(request)
            cancel_account_deletion(
                deletion.user,
                actor=deletion.user,
                request=request,
            )
        return render(
            request,
            self.template_name,
            {"deletion": deletion, "state": "cancelled"},
        )

    @staticmethod
    def _pending_deletion(token):
        payload = read_deletion_cancel_token(token)
        if payload is None:
            return None
        return (
            AccountDeletionRequest.objects.select_related("user")
            .filter(
                pk=payload["deletion_id"],
                user_id=payload["user_id"],
                status=DeletionStatus.PENDING,
            )
            .first()
        )

    def _invalid(self, request):
        return render(
            request,
            self.template_name,
            {"state": "invalid"},
            status=410,
        )


class SupportTicketListView(LoginRequiredMixin, TemplateView):
    """Member-facing support ticket list rendered from the seeded feed."""

    template_name = "moderation/support_list.html"

    def get_context_data(self, **kwargs):
        from wagtail_daisIE.dynamic.feeds import render_feed  # noqa: PLC0415
        from wagtail_daisIE.feeds.models import Feed  # noqa: PLC0415

        context = super().get_context_data(**kwargs)
        feed = get_object_or_404(Feed, name="support-tickets")
        data = render_feed(feed, self.request)
        data.update(
            {
                "feed": feed,
                "block_id": "support-tickets",
                "feed_url": reverse(
                    "wagtail_daisIE_dynamic:feed_items",
                    args=[feed.pk],
                ),
                "empty_message": feed.empty_message,
            },
        )
        context.update(data)
        return context


class SupportTicketDetailView(LoginRequiredMixin, DetailView):
    """Thread view with a reply form for the owner or staff."""

    model = SupportTicket
    template_name = "moderation/support_detail.html"
    context_object_name = "ticket"

    def get_queryset(self):
        return user_support_tickets(self.request)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["ticket_messages"] = self.object.messages.select_related(
            "author",
        ).order_by("created_at", "pk")
        return context

    def post(self, request, *args, **kwargs):
        ticket = self.get_object()
        body = (request.POST.get("body") or "").strip()
        if body:
            SupportMessage.objects.create(
                ticket=ticket,
                author=request.user,
                body=body,
                is_staff=bool(getattr(request.user, "is_staff", False)),
            )
        from django.shortcuts import redirect  # noqa: PLC0415

        return redirect("support_ticket_detail", pk=ticket.pk)
