"""Cached chrome template tags for the base template."""

from __future__ import annotations

from django import template
from django.utils.safestring import mark_safe

from neuromancers_network.core import chrome

register = template.Library()


def _theme_css(name: str | None, key: str) -> str:
    if not name:
        return ""
    return chrome.theme_payload(name).get(key, "")


@register.simple_tag
def cached_theme_full_css(name: str | None) -> str:
    return mark_safe(_theme_css(name, "full_css"))  # noqa: S308


@register.simple_tag
def cached_theme_css(name: str | None) -> str:
    return mark_safe(_theme_css(name, "css"))  # noqa: S308


@register.simple_tag
def cached_theme_font_css(name: str | None) -> str:
    return mark_safe(_theme_css(name, "font_css"))  # noqa: S308


@register.simple_tag
def cached_theme_background_css(name: str | None) -> str:
    return mark_safe(_theme_css(name, "background_css"))  # noqa: S308


@register.simple_tag
def cached_spinner_background(name: str | None) -> str:
    return chrome.spinner_background_color(name)
