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
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.generic import DetailView
from django.views.generic import ListView
from django.views.generic import View

from .export import verify_export_download_token
from .models import AccountDeletionRequest
from .models import DataExportRequest
from .models import DeletionStatus
from .models import ExportStatus
from .models import SupportMessage
from .models import SupportTicket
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
            filename=Path(export.file.name).name,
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


class SupportTicketListView(LoginRequiredMixin, ListView):
    """Member-facing list of the signed-in user's support tickets."""

    model = SupportTicket
    template_name = "moderation/support_list.html"
    context_object_name = "tickets"
    paginate_by = 20

    def get_queryset(self):
        user = self.request.user
        if getattr(user, "is_staff", False):
            return SupportTicket.objects.all().order_by("-created_at")
        return SupportTicket.objects.filter(reporter=user).order_by("-created_at")


class SupportTicketDetailView(LoginRequiredMixin, DetailView):
    """Thread view with a reply form for the owner or staff."""

    model = SupportTicket
    template_name = "moderation/support_detail.html"
    context_object_name = "ticket"

    def get_object(self, queryset=None):
        obj = super().get_object(queryset)
        user = self.request.user
        if not (getattr(user, "is_staff", False) or obj.reporter_id == user.pk):
            from django.core.exceptions import PermissionDenied  # noqa: PLC0415

            raise PermissionDenied
        return obj

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["messages"] = self.object.messages.select_related("author")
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
