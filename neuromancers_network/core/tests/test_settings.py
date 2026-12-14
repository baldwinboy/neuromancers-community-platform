from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from allauth.core.internal.httpkit import get_client_ip as allauth_get_client_ip
from django.test import RequestFactory
from django.test import override_settings
from django_smart_ratelimit.key_functions import get_ip_key

from neuromancers_network.core.audit import client_ip
from neuromancers_network.core.audit import record_audit

REPO_ROOT = Path(__file__).resolve().parents[3]
TRUSTED_PROXIES = ["172.16.0.0/12"]
PUBLIC_VISITOR = "198.51.100.7"
SPOOFED_CLIENT = "203.0.113.99"
ONE_YEAR_SECONDS = 31_536_000

PRODUCTION_ENV = {
    "DJANGO_SECRET_KEY": "test-secret",
    "DATABASE_URL": "postgres://user:pass@localhost:5432/db",
    "DJANGO_AWS_ACCESS_KEY_ID": "test",
    "DJANGO_AWS_SECRET_ACCESS_KEY": "test",
    "DJANGO_AWS_STORAGE_BUCKET_NAME": "bucket",
    "DJANGO_AWS_S3_CUSTOM_DOMAIN": "media.example.test",
    "SENTRY_DSN": "",
    "PYTHONPATH": str(REPO_ROOT),
    "PATH": os.environ.get("PATH", ""),
    "HOME": os.environ.get("HOME", ""),
}


def _request(*, remote: str, xff: str | None = None) -> object:
    request = RequestFactory().get("/")
    request.META["REMOTE_ADDR"] = remote
    if xff is not None:
        request.META["HTTP_X_FORWARDED_FOR"] = xff
    return request


def _production_settings(**overrides: str) -> dict:
    env = {**PRODUCTION_ENV, **overrides}
    code = """
import json
from config.settings import production as s
print(json.dumps({
    "canonical": getattr(s, "CANONICAL_DOMAIN", None),
    "allowed": s.ALLOWED_HOSTS,
    "csrf": getattr(s, "CSRF_TRUSTED_ORIGINS", []),
    "wagtail": s.WAGTAILADMIN_BASE_URL,
    "notification_email": getattr(
        s, "WAGTAILADMIN_NOTIFICATION_FROM_EMAIL", None
    ),
    "trusted": s.RATELIMIT_TRUSTED_PROXIES,
    "allauth": getattr(s, "ALLAUTH_TRUSTED_CLIENT_IP_HEADER", None),
    "hsts": s.SECURE_HSTS_SECONDS,
    "hsts_preload": s.SECURE_HSTS_PRELOAD,
}))
"""
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", code],
        cwd=REPO_ROOT,
        env=env,
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    return json.loads(result.stdout)


class TestClientIp:
    @override_settings(RATELIMIT_TRUSTED_PROXIES=TRUSTED_PROXIES)
    def test_trusted_proxy_uses_rightmost_public_hop(self):
        request = _request(
            remote="172.18.0.2",
            xff=f"{SPOOFED_CLIENT}, {PUBLIC_VISITOR}",
        )

        assert client_ip(request) == PUBLIC_VISITOR

    @override_settings(RATELIMIT_TRUSTED_PROXIES=TRUSTED_PROXIES)
    def test_untrusted_address_ignores_forwarded_header(self):
        request = _request(remote="203.0.113.5", xff=PUBLIC_VISITOR)

        assert client_ip(request) == "203.0.113.5"

    @override_settings(RATELIMIT_TRUSTED_PROXIES=TRUSTED_PROXIES)
    def test_leftmost_spoofed_entry_does_not_win(self):
        request = _request(
            remote="172.18.0.2",
            xff=f"{SPOOFED_CLIENT}, {PUBLIC_VISITOR}",
        )

        assert client_ip(request) != SPOOFED_CLIENT
        assert client_ip(request) == PUBLIC_VISITOR


class TestVisitorIdentity:
    @override_settings(ALLAUTH_TRUSTED_CLIENT_IP_HEADER="CF-Connecting-IP")
    def test_allauth_uses_cloudflare_header(self):
        request = _request(
            remote="172.18.0.2",
            xff=SPOOFED_CLIENT,
        )
        request.META["HTTP_CF_CONNECTING_IP"] = PUBLIC_VISITOR

        assert allauth_get_client_ip(request) == PUBLIC_VISITOR

    @override_settings(RATELIMIT_TRUSTED_PROXIES=TRUSTED_PROXIES)
    def test_rate_limit_key_uses_visitor_ip(self):
        request = _request(
            remote="172.18.0.2",
            xff=f"{SPOOFED_CLIENT}, {PUBLIC_VISITOR}",
        )

        assert get_ip_key(request) == f"ip:{PUBLIC_VISITOR}"

    @pytest.mark.django_db
    @override_settings(RATELIMIT_TRUSTED_PROXIES=TRUSTED_PROXIES)
    def test_audit_row_uses_visitor_ip(self):
        request = _request(
            remote="172.18.0.2",
            xff=f"{SPOOFED_CLIENT}, {PUBLIC_VISITOR}",
        )

        log = record_audit(action="settings.test", request=request)

        assert log.ip_address == PUBLIC_VISITOR


class TestProductionSettings:
    def test_canonical_domain_drives_hosts_csrf_and_wagtail(self):
        settings = _production_settings(CANONICAL_DOMAIN="App.Example.Test.")

        assert settings["canonical"] == "app.example.test"
        assert "app.example.test" in settings["allowed"]
        assert "1.1.1.1" not in settings["allowed"]
        assert "neuromancers.org.uk" not in settings["allowed"]
        assert settings["csrf"] == ["https://app.example.test"]
        assert settings["wagtail"] == "https://app.example.test"
        assert settings["trusted"] == [
            "10.0.0.0/8",
            "172.16.0.0/12",
            "192.168.0.0/16",
            "127.0.0.1/32",
            "::1/128",
            "fd00::/8",
        ]
        assert settings["allauth"] == "CF-Connecting-IP"

    def test_empty_proxy_setting_restores_safe_defaults(self):
        settings = _production_settings(
            CANONICAL_DOMAIN="app.example.test",
            RATELIMIT_TRUSTED_PROXIES="",
        )

        assert settings["trusted"] == [
            "10.0.0.0/8",
            "172.16.0.0/12",
            "192.168.0.0/16",
            "127.0.0.1/32",
            "::1/128",
            "fd00::/8",
        ]

    def test_without_canonical_domain_settings_still_import(self):
        settings = _production_settings()

        assert settings["canonical"] is None
        assert settings["csrf"] == []
        assert settings["wagtail"] == ""

    def test_optional_wagtail_notification_email(self):
        unset = _production_settings(CANONICAL_DOMAIN="app.example.test")
        configured = _production_settings(
            CANONICAL_DOMAIN="app.example.test",
            WAGTAILADMIN_NOTIFICATION_FROM_EMAIL="alerts@example.test",
        )

        assert unset["notification_email"] is None
        assert configured["notification_email"] == "alerts@example.test"

    def test_hsts_is_preload_valid_and_preload_is_opt_in(self):
        settings = _production_settings(CANONICAL_DOMAIN="app.example.test")

        assert settings["hsts"] == ONE_YEAR_SECONDS
        assert settings["hsts_preload"] is False

    def test_production_imports_without_a_sentry_dsn(self):
        env = {
            key: value for key, value in PRODUCTION_ENV.items() if key != "SENTRY_DSN"
        }
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                "from config.settings import production as s; print(s.SENTRY_DSN)",
            ],
            cwd=REPO_ROOT,
            env=env,
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )

        assert result.stdout.strip() == ""
