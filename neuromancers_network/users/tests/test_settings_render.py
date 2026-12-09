"""Rendering tests for the shared settings section and lazy wrapper."""

from __future__ import annotations

import pytest
from django import forms
from django.template.loader import render_to_string
from django.test import RequestFactory

pytestmark = pytest.mark.django_db


class _SampleForm(forms.Form):
    name = forms.CharField()
    enabled = forms.BooleanField(required=False, help_text="Enable this option.")


def test_settings_action_form_uses_revealed_once():
    request = RequestFactory().get("/dashboard/")
    html = render_to_string(
        "wagtail_daisIE/blocks/data/action_form.html",
        {"value": {"action": "settings.account"}},
        request=request,
    )
    assert 'hx-trigger="revealed once"' in html


def test_settings_action_form_keeps_noscript_fallback():
    request = RequestFactory().get("/dashboard/")
    html = render_to_string(
        "wagtail_daisIE/blocks/data/action_form.html",
        {"value": {"action": "settings.account"}},
        request=request,
    )
    assert "<noscript>" in html


def test_shared_section_template_renders_widget_classes():
    request = RequestFactory().get("/dashboard/forms/settings.account/")
    html = render_to_string(
        "users/settings/_section.html",
        {
            "form": _SampleForm(),
            "key": "settings.account",
            "section_id": "settings-account",
            "request": request,
        },
        request=request,
    )
    assert 'id="settings-section-settings-account"' in html
    assert "input w-full" in html
    assert 'class="checkbox"' in html
    assert "Enable this option." in html


def test_avatar_section_shows_current_url():
    path = "/dashboard/forms/settings.user_profile.profile_picture/"
    request = RequestFactory().get(path)
    html = render_to_string(
        "users/settings/_section.html",
        {
            "form": _SampleForm(),
            "key": "settings.user_profile.profile_picture",
            "section_id": "settings-user_profile-profile_picture",
            "avatar_url": "https://img.example/avatar",
            "request": request,
        },
        request=request,
    )
    assert "https://img.example/avatar" in html
