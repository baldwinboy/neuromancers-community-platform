"""Template context processors."""

from __future__ import annotations

import logging

from django.conf import settings
from django.db import DatabaseError

from . import chrome
from .i18n import available_language_choices
from .i18n import get_localization


def localization(request):
    """Expose the localization configuration to templates."""
    data = getattr(request, "localization", None) or get_localization()
    languages = getattr(request, "available_languages", None)
    if languages is None:
        languages = available_language_choices(data)
    return {
        "localization": data,
        "available_languages": languages,
        "show_language_switcher": data.get("show_language_switcher", True),
    }


def site_chrome(request):
    """Expose cached theme, favicon and JIT loader chrome to templates."""
    payload = chrome.favicon_payload(request)
    return {
        **payload,
        "daisyui_alternate_theme_name": chrome.alternate_theme_name(),
        "css_jit_enabled": getattr(settings, "CSS_JIT_ENABLED", True),
        "jit_spinner_timeout_ms": getattr(
            settings,
            "CSS_JIT_SPINNER_TIMEOUT_MS",
            20000,
        ),
    }


logger = logging.getLogger(__name__)


def site_scripts(request):
    """Expose audience-matching, consented head/body scripts."""
    from wagtail_daisIE.base_blocks.audience import evaluate_audience  # noqa: PLC0415

    from .consent import consent_allows  # noqa: PLC0415
    from .models import ScriptsSetting  # noqa: PLC0415

    try:
        configured = ScriptsSetting.load(request).scripts
    except DatabaseError:
        logger.exception("Could not load script settings")
        return {"head_scripts": [], "body_scripts": []}

    head_scripts: list[str] = []
    body_scripts: list[str] = []
    for block in configured:
        value = block.value
        if not consent_allows(request, value["category"]):
            continue
        if not evaluate_audience(value["audience"], request):
            continue
        target = head_scripts if value["placement"] == "head" else body_scripts
        target.append(value["code"])
    return {"head_scripts": head_scripts, "body_scripts": body_scripts}


def consent_banner(request):
    """Expose the signed consent and admin-authored banner copy."""
    from .consent import consent_needs_update  # noqa: PLC0415
    from .consent import read_consent  # noqa: PLC0415
    from .models import ConsentSettings  # noqa: PLC0415
    from .models import CookieCategory  # noqa: PLC0415

    try:
        settings_obj = ConsentSettings.load(request)
    except DatabaseError:
        logger.exception("Could not load consent settings")
        return {
            "consent": {},
            "consent_needs_update": False,
            "consent_settings": None,
            "consent_categories": [],
        }
    return {
        "consent": read_consent(request),
        "consent_needs_update": consent_needs_update(request, settings_obj),
        "consent_settings": settings_obj,
        "consent_categories": [
            (value, label)
            for value, label in CookieCategory.choices
            if value != CookieCategory.NECESSARY
        ],
    }
