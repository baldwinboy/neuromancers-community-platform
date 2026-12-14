"""Viewer-scoped profile selectors."""

from __future__ import annotations

from django.db.models import Q

from .models import UserProfile
from .models.choices import ProfileVisibility


def visible_user_profiles(request=None, page=None):
    """Return profiles the current viewer may see.

    Mirrors ``moderation.visibility.viewer_can_view_source`` for profile
    detail binding: moderators see all, owners see their own profile, and
    everyone else sees public/members profiles that are active, not
    deactivated, and not blocked.
    """
    from neuromancers_network.moderation.visibility import exclude_hidden  # noqa: PLC0415

    queryset = UserProfile.objects.select_related("user").order_by("user__name", "pk")
    viewer = getattr(request, "user", None)
    if viewer is not None and getattr(viewer, "is_authenticated", False):
        if getattr(viewer, "is_staff", False) or getattr(viewer, "is_superuser", False):
            return queryset
        queryset = exclude_hidden(queryset, viewer, owner_field="user")
        return queryset.filter(
            Q(user=viewer)
            | Q(
                user__is_active=True,
                user__deactivated_at__isnull=True,
                visibility__in=[ProfileVisibility.PUBLIC, ProfileVisibility.MEMBERS],
            ),
        )
    return queryset.filter(
        user__is_active=True,
        user__deactivated_at__isnull=True,
        visibility=ProfileVisibility.PUBLIC,
    )


__all__ = ["visible_user_profiles"]
