"""HTTP endpoints for user session management."""

from __future__ import annotations

from typing import TYPE_CHECKING

from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from django.views.generic import View

from neuromancers_network.users.sessions import end_sessions_for_user

if TYPE_CHECKING:
    from django.http import HttpRequest
    from django.http import HttpResponse


@method_decorator(login_required, name="dispatch")
@method_decorator(csrf_protect, name="dispatch")
class RevokeAllSessionsView(View):
    """End every session belonging to the authenticated user."""

    http_method_names = ["post"]

    def post(
        self,
        request: HttpRequest,
        *args: object,
        **kwargs: object,
    ) -> HttpResponse:
        end_sessions_for_user(request.user, request=request)
        return redirect("/")


__all__ = ["RevokeAllSessionsView"]
