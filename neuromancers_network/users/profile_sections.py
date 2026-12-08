"""Canonical registry of atomised profile settings.

This module is deliberately pure: it must be importable from settings modules
before Django has finished loading the app registry. It therefore imports no
models and reads no Django settings.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from django.core.exceptions import ImproperlyConfigured

SectionKind = Literal["field", "json", "image"]
Audience = Literal["authenticated", "has_peer_profile"]


@dataclass(frozen=True, slots=True)
class ProfileSection:
    """One editable profile field and its generated Dashboard action key."""

    key: str
    label: str
    model: str
    field: str
    kind: SectionKind
    audience: Audience
    model_field: str = ""


@dataclass(frozen=True, slots=True)
class ProfileGroup:
    """One visible header in the atomised Profile tab."""

    key: str
    label: str
    audience: Audience
    sections: tuple[ProfileSection, ...]


def _section(  # noqa: PLR0913
    *,
    label: str,
    model: str,
    field: str,
    kind: SectionKind = "field",
    audience: Audience = "authenticated",
    model_field: str = "",
) -> ProfileSection:
    prefix = (
        "settings.user_profile"
        if model == "users.UserProfile"
        else "settings.peer_profile"
    )
    return ProfileSection(
        key=f"{prefix}.{field}",
        label=label,
        model=model,
        field=field,
        kind=kind,
        audience=audience,
        model_field=model_field,
    )


PROFILE_GROUPS: tuple[ProfileGroup, ...] = (
    ProfileGroup(
        key="about_you",
        label="About you",
        audience="authenticated",
        sections=(
            _section(
                label="Profile picture",
                model="users.UserProfile",
                field="profile_picture",
                kind="image",
                model_field="profile_picture_url",
            ),
            _section(
                label="Bio",
                model="users.UserProfile",
                field="bio",
            ),
            _section(
                label="Country",
                model="users.UserProfile",
                field="country",
            ),
            _section(
                label="Timezone",
                model="users.UserProfile",
                field="timezone",
            ),
            _section(
                label="Languages",
                model="users.UserProfile",
                field="languages",
            ),
        ),
    ),
    ProfileGroup(
        key="access_needs",
        label="Access needs",
        audience="authenticated",
        sections=(
            _section(
                label="Access needs",
                model="users.UserProfile",
                field="access_needs",
            ),
            _section(
                label="Share access needs with peer",
                model="users.UserProfile",
                field="access_needs_visible_to_peer",
            ),
            _section(
                label="Access needs templates",
                model="users.UserProfile",
                field="access_needs_templates",
                kind="json",
            ),
        ),
    ),
    ProfileGroup(
        key="privacy",
        label="Privacy",
        audience="authenticated",
        sections=(
            _section(
                label="Visibility",
                model="users.UserProfile",
                field="visibility",
            ),
        ),
    ),
    ProfileGroup(
        key="care_provider",
        label="Care provider profile",
        audience="has_peer_profile",
        sections=(
            _section(
                label="Bio",
                model="peers.PeerProfile",
                field="bio",
                audience="has_peer_profile",
            ),
            _section(
                label="Languages",
                model="peers.PeerProfile",
                field="languages",
                audience="has_peer_profile",
            ),
            _section(
                label="Countries",
                model="peers.PeerProfile",
                field="countries",
                audience="has_peer_profile",
            ),
            _section(
                label="Tags",
                model="peers.PeerProfile",
                field="tags",
                audience="has_peer_profile",
            ),
            _section(
                label="Default terms & conditions",
                model="peers.PeerProfile",
                field="default_terms",
                audience="has_peer_profile",
            ),
            _section(
                label="Terms templates",
                model="peers.PeerProfile",
                field="terms_templates",
                kind="json",
                audience="has_peer_profile",
            ),
        ),
    ),
    ProfileGroup(
        key="calendar_visibility",
        label="Calendar visibility",
        audience="has_peer_profile",
        sections=(
            _section(
                label="Publish my calendar",
                model="users.UserProfile",
                field="show_calendar",
                audience="has_peer_profile",
            ),
            _section(
                label="Show 1:1 meeting titles",
                model="users.UserProfile",
                field="show_peer_meeting_details",
                audience="has_peer_profile",
            ),
            _section(
                label="Show group meeting titles",
                model="users.UserProfile",
                field="show_group_meeting_details",
                audience="has_peer_profile",
            ),
        ),
    ),
    ProfileGroup(
        key="review_preferences",
        label="Review preferences",
        audience="has_peer_profile",
        sections=(
            _section(
                label="Show review rating",
                model="peers.PeerProfile",
                field="show_review_rating",
                audience="has_peer_profile",
            ),
            _section(
                label="Show rating count",
                model="peers.PeerProfile",
                field="show_rating_count",
                audience="has_peer_profile",
            ),
            _section(
                label="Show sessions count",
                model="peers.PeerProfile",
                field="show_sessions_count",
                audience="has_peer_profile",
            ),
            _section(
                label="Accepts reviews",
                model="peers.PeerProfile",
                field="accepts_reviews",
                audience="has_peer_profile",
            ),
            _section(
                label="Reviews require approval",
                model="peers.PeerProfile",
                field="reviews_require_approval",
                audience="has_peer_profile",
            ),
        ),
    ),
)

PROFILE_SECTIONS: tuple[ProfileSection, ...] = tuple(
    section for group in PROFILE_GROUPS for section in group.sections
)


def _index_sections(
    sections: tuple[ProfileSection, ...],
) -> dict[str, ProfileSection]:
    index: dict[str, ProfileSection] = {}
    for section in sections:
        if section.key in index:
            message = f"Duplicate profile section key: {section.key!r}"
            raise ImproperlyConfigured(message)
        index[section.key] = section
    return index


PROFILE_SECTIONS_BY_KEY = _index_sections(PROFILE_SECTIONS)

_HANDLER = "neuromancers_network.users.settings.action_handler"

PROFILE_ACTION_CONFIG = {
    section.key: {
        "label": f"{section.label} ({group.label})",
        "handler": _HANDLER,
    }
    for group in PROFILE_GROUPS
    for section in group.sections
}
