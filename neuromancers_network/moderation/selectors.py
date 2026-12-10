"""Context-model selectors for moderation feeds."""

from __future__ import annotations


def blocked_users(request=None, page=None):
    """Members the authenticated user has blocked (an unblock-list feed)."""
    from django.contrib.auth import get_user_model  # noqa: PLC0415

    user = getattr(request, "user", None)
    if user is None or not getattr(user, "is_authenticated", False):
        return get_user_model().objects.none()
    return get_user_model().objects.filter(blocks_received__blocker=user)


def user_support_tickets(request=None, page=None):
    """Return tickets visible in the member-facing support surfaces.

    Staff retain all-ticket access. Non-staff members only see tickets they
    raised. Anonymous visitors see nothing.
    """
    from neuromancers_network.moderation.models import SupportTicket  # noqa: PLC0415

    user = getattr(request, "user", None)
    if user is None or not getattr(user, "is_authenticated", False):
        return SupportTicket.objects.none()
    if getattr(user, "is_staff", False):
        return SupportTicket.objects.all().order_by("-created_at", "-pk")
    return SupportTicket.objects.filter(reporter=user).order_by("-created_at", "-pk")
