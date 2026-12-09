from __future__ import annotations

from unittest.mock import Mock

import pytest
from django.test import Client
from django.test import override_settings

from neuromancers_network.core import bootstrap_page
from neuromancers_network.core import middleware
from neuromancers_network.core.bootstrap_page import reset_snapshot_cache

SHA = "a" * 40
OK = 200
UNAVAILABLE = 503
VALID_SNAPSHOT = (
    b"<!DOCTYPE html><html><head><style>body{}</style></head><body>status</body></html>"
)
PLAIN_TEXT = "Service temporarily unavailable during deployment.\n"

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _reset_caches() -> None:
    reset_snapshot_cache()
    yield
    reset_snapshot_cache()


def _pending_settings(tmp_path):
    return override_settings(
        BOOTSTRAP_GATE_ENABLED=True,
        BOOTSTRAP_STATE_DIR=str(tmp_path),
        GIT_COMMIT_SHA=SHA,
    )


def test_gate_disabled_passes_through() -> None:
    with override_settings(BOOTSTRAP_GATE_ENABLED=False):
        response = Client().get("/")

    assert response.status_code == OK


def test_exempt_paths_pass_through(tmp_path) -> None:
    for path in ("/api/health", "/api/ready", "/favicon.ico"):
        with _pending_settings(tmp_path):
            response = Client().get(path)

        assert response.content.decode() != PLAIN_TEXT


def test_pending_serves_html_snapshot(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(middleware, "read_snapshot", lambda: VALID_SNAPSHOT)

    with _pending_settings(tmp_path):
        response = Client().get("/")

    assert response.status_code == UNAVAILABLE
    assert response["Content-Type"] == "text/html; charset=utf-8"
    assert response["Retry-After"] == "30"
    assert response["Cache-Control"] == "no-store"
    assert response.content == VALID_SNAPSHOT


def test_missing_snapshot_serves_exact_plain_text(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(middleware, "read_snapshot", lambda: None)

    with _pending_settings(tmp_path):
        response = Client().get("/")

    assert response.status_code == UNAVAILABLE
    assert response["Content-Type"] == "text/plain; charset=utf-8"
    assert response.content.decode() == PLAIN_TEXT


def test_gate_path_uses_no_database_queries(
    tmp_path,
    monkeypatch,
    django_assert_num_queries,
) -> None:
    monkeypatch.setattr(middleware, "read_snapshot", lambda: VALID_SNAPSHOT)

    with _pending_settings(tmp_path), django_assert_num_queries(0):
        response = Client().get("/")

    assert response.status_code == UNAVAILABLE


def test_snapshot_cache_hits_once(monkeypatch) -> None:
    loader = Mock(return_value=VALID_SNAPSHOT)
    monkeypatch.setattr(bootstrap_page, "_load_snapshot_bytes", loader)
    monkeypatch.setattr(bootstrap_page, "_monotonic", lambda: 100.0)

    assert bootstrap_page.read_snapshot() == VALID_SNAPSHOT
    assert bootstrap_page.read_snapshot() == VALID_SNAPSHOT

    loader.assert_called_once()


def test_snapshot_failure_is_cached(monkeypatch) -> None:
    loader = Mock(return_value=None)
    monkeypatch.setattr(bootstrap_page, "_load_snapshot_bytes", loader)
    monkeypatch.setattr(bootstrap_page, "_monotonic", lambda: 100.0)

    assert bootstrap_page.read_snapshot() is None
    assert bootstrap_page.read_snapshot() is None

    loader.assert_called_once()
