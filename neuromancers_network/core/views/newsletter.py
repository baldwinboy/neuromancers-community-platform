"""Public newsletter unsubscribe endpoint."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from django.shortcuts import render
from django.views.decorators.http import require_GET

from neuromancers_network.core.newsletter import deactivate_subscriptions_for_email
from neuromancers_network.core.newsletter import parse_unsubscribe_token

if TYPE_CHECKING:
    from django.http import HttpRequest
    from django.http import HttpResponse

logger = logging.getLogger(__name__)


@require_GET
def unsubscribe(request: HttpRequest, token: str) -> HttpResponse:
    """Deactivate newsletter memberships for the signed token's email."""
    email = parse_unsubscribe_token(token)
    valid = email is not None
    deactivated = 0
    if email is not None:
        deactivated = deactivate_subscriptions_for_email(email)
        logger.info("Newsletter unsubscribe deactivated %d membership(s)", deactivated)
    return render(
        request,
        "core/newsletter/unsubscribe.html",
        {"valid": valid, "deactivated": deactivated},
    )


__all__ = ["unsubscribe"]
