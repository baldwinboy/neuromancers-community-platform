"""Seed the manual audience used by the footer newsletter signup."""

from __future__ import annotations

from neuromancers_network.core.newsletter import newsletter_audience


def ensure_newsletter_audience():
    return newsletter_audience()


__all__ = ["ensure_newsletter_audience"]
