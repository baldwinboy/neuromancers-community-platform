from __future__ import annotations

import pytest
from django.conf import settings
from django.test import RequestFactory
from django.utils import translation

from neuromancers_network.core import middleware as middleware_module
from neuromancers_network.core.middleware import LocalizationMiddleware

LOCALIZATION = {
    "enabled": False,
    "default_language": "en",
    "detect_browser_language": True,
    "force_default_language": False,
}


@pytest.fixture
def _localization(monkeypatch):
    monkeypatch.setattr(
        "neuromancers_network.core.middleware.get_localization",
        lambda: LOCALIZATION,
    )
    monkeypatch.setattr(
        "neuromancers_network.core.middleware.available_language_choices",
        lambda data=None: [("en", "English")],
    )
    yield
    translation.deactivate()


@pytest.mark.usefixtures("_localization")
def test_disabled_localization_forces_the_default():
    request = RequestFactory().get(
        "/",
        HTTP_COOKIE=f"{settings.LANGUAGE_COOKIE_NAME}=fr",
    )

    LocalizationMiddleware(lambda _request: None)(request)

    assert request.LANGUAGE_CODE == "en"
    assert translation.get_language() == "en"


def test_localization_is_loaded_once_per_request(monkeypatch):
    calls = {"get": 0}

    def fake_get_localization():
        calls["get"] += 1
        return LOCALIZATION

    monkeypatch.setattr(middleware_module, "get_localization", fake_get_localization)
    monkeypatch.setattr(
        middleware_module,
        "available_language_choices",
        lambda data=None: [("en", "English")],
    )

    request = RequestFactory().get("/")
    LocalizationMiddleware(lambda _request: None)(request)

    assert calls["get"] == 1
