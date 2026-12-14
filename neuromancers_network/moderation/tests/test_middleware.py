from __future__ import annotations

from types import SimpleNamespace

import pytest
import redis.exceptions
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.db import DatabaseError
from django.test import RequestFactory

from neuromancers_network.moderation.middleware import BAN_ENFORCEMENT_CACHE_KEY
from neuromancers_network.moderation.middleware import BanMiddleware
from neuromancers_network.moderation.middleware import bust_ban_enforcement_cache
from neuromancers_network.moderation.middleware import ip_enforcement_enabled
from neuromancers_network.moderation.models import BanSettings
from neuromancers_network.moderation.models import IPBan

pytestmark = pytest.mark.django_db


def _request(ip="127.0.0.1"):
    request = RequestFactory().get("/")
    request.META["REMOTE_ADDR"] = ip
    return request


def _settings(request, *, enabled):
    settings_obj = BanSettings.load(request)
    settings_obj.ip_enforcement_enabled = enabled
    settings_obj.save()
    return settings_obj


class TestBanMiddleware:
    def setup_method(self):
        cache.delete(BAN_ENFORCEMENT_CACHE_KEY)

    def test_enforcement_off_uses_cache_without_query(
        self,
        django_assert_num_queries,
    ):
        request = _request()
        _settings(request, enabled=False)

        # Warm the cache.
        assert ip_enforcement_enabled(request) is False

        with django_assert_num_queries(0):
            response = BanMiddleware(lambda _request: "ok")(request)

        assert response == "ok"

    def test_enforcement_on_blocks_banned_ip(self):
        request = _request("203.0.113.9")
        _settings(request, enabled=True)
        IPBan.objects.create(ip_address="203.0.113.9")

        bust_ban_enforcement_cache()

        with pytest.raises(PermissionDenied):
            BanMiddleware(lambda _request: "ok")(request)

    def test_settings_save_invalidates_cache(self):
        request = _request("203.0.113.10")
        _settings(request, enabled=False)
        IPBan.objects.create(ip_address="203.0.113.10")

        # Warm cache with "off".
        assert ip_enforcement_enabled(request) is False

        # Turn enforcement on and invalidate via save.
        settings_obj = BanSettings.load(request)
        settings_obj.ip_enforcement_enabled = True
        settings_obj.save()

        with pytest.raises(PermissionDenied):
            BanMiddleware(lambda _request: "ok")(request)

    def test_cache_failure_falls_back_to_database(self, monkeypatch):
        request = _request()
        _settings(request, enabled=False)

        def raise_on_get(*args, **kwargs):
            msg = "boom"
            raise redis.exceptions.ConnectionError(msg)

        def raise_on_set(*args, **kwargs):
            msg = "boom"
            raise redis.exceptions.ConnectionError(msg)

        monkeypatch.setattr(
            "neuromancers_network.moderation.middleware.cache.get",
            raise_on_get,
        )
        monkeypatch.setattr(
            "neuromancers_network.moderation.middleware.cache.set",
            raise_on_set,
        )

        assert ip_enforcement_enabled(request) is False
        assert BanMiddleware(lambda _request: "ok")(request) == "ok"

    def test_settings_failure_with_no_known_value_fails_closed(self, monkeypatch):
        request = _request()
        cache.delete(BAN_ENFORCEMENT_CACHE_KEY)
        monkeypatch.setattr(
            "neuromancers_network.moderation.middleware._enforcement_state",
            SimpleNamespace(value=None),
        )

        def unavailable(cls, request_or_site=None):
            message = "settings unavailable"
            raise DatabaseError(message)

        monkeypatch.setattr(BanSettings, "load", classmethod(unavailable))

        assert ip_enforcement_enabled(request) is True
