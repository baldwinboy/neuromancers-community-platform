"""Action handlers for account lifecycle and disclosure preferences."""

from __future__ import annotations

from django.core.exceptions import PermissionDenied

from neuromancers_network.core.actions import redirect_back
from neuromancers_network.core.actions import require_authenticated


def accept_tos(request, data):
    """Record that the authenticated user has accepted the Terms and Conditions."""
    user = require_authenticated(request)
    if not user.accepted_tos:
        user.accepted_tos = True
        user.save(update_fields=["accepted_tos"])
    return redirect_back(request)


def _lifecycle_target(actor, data):
    """Return the user to act on: the actor, or a moderator-chosen target."""
    from django.contrib.auth import get_user_model  # noqa: PLC0415

    target = None
    if hasattr(data, "get"):
        target = data.get("user") or data.get("user_id") or data.get("target")
    if not target or str(target) == str(actor.pk):
        return actor
    if not actor.is_moderator:
        message = "You cannot manage this account"
        raise PermissionDenied(message)
    user_model = get_user_model()
    user = user_model.objects.filter(pk=target).first()
    if user is None:
        message = "Unknown account"
        raise PermissionDenied(message)
    return user


def account_deactivate(request, data):
    """Deactivate the member's own account, or a target as a moderator."""
    from neuromancers_network.users.services import deactivate_account  # noqa: PLC0415

    actor = require_authenticated(request)
    target = _lifecycle_target(actor, data)
    reason = data.get("reason", "") if hasattr(data, "get") else ""
    deactivate_account(target, actor=actor, request=request, reason=reason)
    return redirect_back(request)


def account_reactivate(request, data):
    """Reactivate the member's own account, or a target as a moderator."""
    from neuromancers_network.users.services import reactivate_account  # noqa: PLC0415

    actor = require_authenticated(request)
    target = _lifecycle_target(actor, data)
    reactivate_account(target, actor=actor, request=request)
    return redirect_back(request)


def account_logout(request, data):
    """Sign the member out and return to the home page."""
    from allauth.account.internal.flows.logout import logout as allauth_logout  # noqa: PLC0415
    from django.shortcuts import redirect  # noqa: PLC0415

    allauth_logout(request, show_message=False)
    return redirect("/")


def account_revoke_sessions(request, data):
    """Sign the member out of every device."""
    from django.shortcuts import redirect  # noqa: PLC0415

    from neuromancers_network.users.sessions import end_sessions_for_user  # noqa: PLC0415

    user = require_authenticated(request)
    end_sessions_for_user(user, request=request)
    return redirect("/")


def account_revoke_other_sessions(request, data):
    """Sign the member out of every device except this one."""

    from neuromancers_network.users.sessions import end_other_sessions  # noqa: PLC0415

    user = require_authenticated(request)
    end_other_sessions(request, user)
    return redirect_back(request)
