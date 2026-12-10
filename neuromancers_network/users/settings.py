"""App-owned sections loaded into the Dashboard tabs.

The Wagtail admin authors the Dashboard shell (``TabsBlock`` + ``ActionFormBlock``);
each ``settings.*`` action is intercepted by a project template override and
htmx-loads the matching section form from here. Forms own validation and
persistence; the plugin owns tabs, icons, audience gating and the ``?tab=``
state.
"""

from __future__ import annotations

from typing import cast

from django import forms
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.http import Http404
from django.shortcuts import render
from django.urls import path
from django.utils.translation import gettext_lazy as _

from neuromancers_network.core.actions import redirect_back
from neuromancers_network.core.actions import require_authenticated
from neuromancers_network.core.audience import has_peer_profile
from neuromancers_network.inbox.forms import EventTypeMultipleChoiceField
from neuromancers_network.inbox.forms import channel_lists
from neuromancers_network.inbox.forms import merge_channel_preferences
from neuromancers_network.inbox.models import NotificationPreference
from neuromancers_network.inbox.services import member_optout_choices
from neuromancers_network.inbox.services import notification_policy
from neuromancers_network.users.cooldown import ensure_username_change_allowed
from neuromancers_network.users.models import UserProfile
from neuromancers_network.users.profile_forms import build_profile_form
from neuromancers_network.users.profile_sections import PROFILE_SECTIONS
from neuromancers_network.users.profile_sections import PROFILE_SECTIONS_BY_KEY
from neuromancers_network.users.services import record_username_change
from neuromancers_network.users.utils import normalize_username
from neuromancers_network.users.validators import validate_username_not_blocked

User = get_user_model()


def profile_for(user) -> UserProfile:
    profile, _created = UserProfile.objects.get_or_create(user=user)
    return profile


class AccountForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ("name", "username", "date_of_birth")
        widgets = {"date_of_birth": forms.DateInput(attrs={"type": "date"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._original_username = self.instance.username

    def clean_username(self):
        value = normalize_username(self.cleaned_data["username"])
        if (
            User.objects.filter(username__iexact=value)
            .exclude(pk=self.instance.pk)
            .exists()
        ):
            raise forms.ValidationError(_("A user with that username already exists."))
        validate_username_not_blocked(value)
        if value != self._original_username:
            ensure_username_change_allowed(self.instance)
        return value

    def save(self, commit=True):  # noqa: FBT002 - required ModelForm signature
        user = super().save(commit=commit)
        new_username = self.cleaned_data.get("username")
        if commit and new_username and new_username != self._original_username:
            record_username_change(user, self._original_username)
        return user


class NotificationForm(forms.Form):
    website_event_types = EventTypeMultipleChoiceField(
        label=_("Website notifications"),
        help_text=_(
            "Both unchecked turns the event off. Website only shows it in your "
            "feed. Email only sends it by email. Both checked does both. "
            "Account, payment and security messages are always sent.",
        ),
    )
    email_event_types = EventTypeMultipleChoiceField(
        label=_("Email notifications"),
        help_text=_(
            "Both unchecked turns the event off. Website only shows it in your "
            "feed. Email only sends it by email. Both checked does both. "
            "Account, payment and security messages are always sent.",
        ),
    )

    def __init__(self, *args, profile=None, **kwargs):
        self.profile = profile
        policy = notification_policy()
        choices = member_optout_choices(policy=policy)
        self.event_choices: list[tuple[str, str]] = choices
        super().__init__(*args, **kwargs)
        website_field = cast(
            "EventTypeMultipleChoiceField",
            self.fields["website_event_types"],
        )
        email_field = cast(
            "EventTypeMultipleChoiceField",
            self.fields["email_event_types"],
        )
        website_field.choices = choices
        email_field.choices = choices
        if not self.is_bound:
            user = profile.user if profile is not None else None
            website, email = channel_lists(user, choices, policy)
            website_field.initial = website
            email_field.initial = email

    def save(self):
        preference, _created = NotificationPreference.objects.get_or_create(
            user=self.profile.user,
        )
        offered = [value for value, _label in self.event_choices]
        preference.channel_preferences = merge_channel_preferences(
            preference.channel_preferences,
            offered,
            self.cleaned_data.get("website_event_types", []),
            self.cleaned_data.get("email_event_types", []),
        )
        preference.save(update_fields=["channel_preferences", "updated_at"])


def _account_form(request, data=None, files=None):
    return AccountForm(
        data,
        files,
        instance=require_authenticated(request),
    )


def _notification_form(request, data=None, files=None):
    user = require_authenticated(request)
    return NotificationForm(data, files, profile=profile_for(user))


def _profile_form_factory(section):
    def factory(request, data=None, files=None):
        return build_profile_form(section, request, data, files)

    return factory


#: Kinds whose forms are implemented in the atomised Profile tab.
IMPLEMENTED_PROFILE_KINDS = frozenset({"field", "json", "image"})

#: action key -> form factory ``(request, data, files) -> Form``.
SECTIONS = {
    **{
        section.key: _profile_form_factory(section)
        for section in PROFILE_SECTIONS
        if section.kind in IMPLEMENTED_PROFILE_KINDS
    },
    "settings.account": _account_form,
    "settings.notifications": _notification_form,
}


def _render_section(request, form, key, *, saved=False):
    return render(
        request,
        "users/settings/_section.html",
        {
            "form": form,
            "key": key,
            "section_id": key.replace(".", "-"),
            "avatar_url": getattr(form, "avatar_url", ""),
            "saved": saved,
        },
    )


def settings_section(request, key):
    """Render and save one settings section (htmx fragment or full page)."""
    require_authenticated(request)

    section = PROFILE_SECTIONS_BY_KEY.get(key)
    if (
        section is not None
        and section.audience == "has_peer_profile"
        and not has_peer_profile(request)
    ):
        raise Http404

    factory = SECTIONS.get(key)
    if factory is None:
        raise Http404

    if request.method == "POST":
        form = factory(request, request.POST, request.FILES)
        if form.is_valid():
            form.save()
            if getattr(request, "htmx", False):
                return _render_section(
                    request,
                    factory(request),
                    key,
                    saved=True,
                )
            messages.success(request, _("Your settings have been saved."))
            return redirect_back(request)
    else:
        form = factory(request)

    return _render_section(request, form, key)


def action_handler(request, data):
    """daisIE action entry point (non-htmx fallback for ``settings.*``)."""
    key = (
        request.resolver_match.kwargs.get("action_key", "")
        if request.resolver_match
        else ""
    )
    return settings_section(request, key)


app_name = "settings"

urlpatterns = [
    path("<str:key>/", settings_section, name="section"),
]
