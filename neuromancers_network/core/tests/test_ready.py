"""Readiness must report dead dependencies, not just bootstrap state."""

from __future__ import annotations

from django.test import RequestFactory

from config.api import ready

UNAVAILABLE = 503


def test_ready_reports_database_failure(monkeypatch):
    monkeypatch.setattr("config.api._database_ready", lambda: False)
    monkeypatch.setattr("config.api._cache_ready", lambda: True)

    response = ready(RequestFactory().get("/api/ready"))

    assert response.status_code == UNAVAILABLE
    assert b"database-unavailable" in response.content


def test_ready_reports_cache_failure(monkeypatch):
    monkeypatch.setattr("config.api._database_ready", lambda: True)
    monkeypatch.setattr("config.api._cache_ready", lambda: False)

    response = ready(RequestFactory().get("/api/ready"))

    assert response.status_code == UNAVAILABLE
    assert b"cache-unavailable" in response.content
