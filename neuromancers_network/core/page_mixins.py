from __future__ import annotations


class AnonymousLoginOnAudienceDenialMixin:
    """Send anonymous denied users to login; use configured policy otherwise."""

    def audience_denied_response(self, request):
        if not getattr(request.user, "is_authenticated", False):
            # Imported here, not at module scope: importing auth.views while the
            # app registry is still loading calls get_user_model(), which imports
            # users.models -> users.forms_pages -> core.forms_pages (incomplete).
            from django.contrib.auth.views import redirect_to_login  # noqa: PLC0415

            return redirect_to_login(request.get_full_path())
        return super().audience_denied_response(request)  # type: ignore[misc]
