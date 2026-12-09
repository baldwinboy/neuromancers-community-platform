"""Shared dataclasses and explicit errors for calendar providers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from datetime import datetime


@dataclass(frozen=True)
class TokenBundle:
    """The token fields a provider returns after connect or refresh."""

    access_token: str
    refresh_token: str
    expires_at: datetime | None


@dataclass(frozen=True)
class BusyWindow:
    """One busy or tentative window from an external calendar."""

    provider_event_id: str
    start: datetime
    end: datetime
    is_all_day: bool
    availability: str


class CalendarError(Exception):
    """Base class for calendar failures that are safe to classify."""


class CalendarLinkError(CalendarError):
    """A public calendar link is invalid, unsafe or unreadable."""


class ProviderConfigError(CalendarError):
    """A provider is not configured by an administrator."""


class CalendarOAuthStateError(ProviderConfigError):
    """The OAuth state is missing, expired, reused or bound elsewhere."""


class ProviderAuthError(CalendarError):
    """The provider rejected the credentials and needs reconnecting."""


class ProviderRateLimitError(CalendarError):
    """The provider asked us to slow down; retry later."""


class ProviderTransientError(CalendarError):
    """A temporary provider or network failure; retry later."""


class ProviderError(CalendarError):
    """Any other provider failure that should not be retried forever."""
