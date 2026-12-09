"""Focused tests for the server-side JIT cache and single-flight lock."""

# ruff: noqa: SLF001

from __future__ import annotations

from unittest.mock import Mock

import pytest
from django.core.cache import cache
from wagtail_daisIE.tailwindcss.compiler import TailwindCompilationError

from neuromancers_network.core import css_jit

HTML = '<html><body><div class="flex p-4"></div></body></html>'
TOKEN = "a" * 64


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def token(monkeypatch):
    monkeypatch.setattr(css_jit.artifacts, "store_input", lambda _stylesheet: TOKEN)
    monkeypatch.setattr(
        css_jit.artifacts,
        "output_url",
        lambda _token: f"/daisie/tailwind/artifact/{TOKEN}/",
    )
    return TOKEN


def _injected_config(monkeypatch):
    monkeypatch.setattr(
        css_jit.placeholder,
        "inject_config",
        lambda _html, config, fragment=False, key="": config,
    )


def test_cache_hit_uses_fetch_mode(token, monkeypatch):
    _injected_config(monkeypatch)
    monkeypatch.setattr(css_jit.artifacts, "get_output", lambda _token: "body{}")

    config = css_jit.prepare_html(None, HTML, fragment=False)

    assert config["mode"] == "fetch"
    assert config["cssUrl"].endswith(f"{TOKEN}/")


def test_cache_miss_queues_one_compile(token, monkeypatch):
    _injected_config(monkeypatch)
    monkeypatch.setattr(css_jit.artifacts, "get_output", lambda _token: None)
    monkeypatch.setattr(css_jit.artifacts, "get_error", lambda _token: None)
    submitted = []
    monkeypatch.setattr(
        css_jit.executor,
        "submit_background",
        lambda fn, *args: submitted.append((fn, args)) or True,
    )

    config = css_jit.prepare_html(None, HTML, fragment=False)

    assert config["mode"] == "poll"
    assert len(submitted) == 1
    assert submitted[0][1] == (TOKEN, css_jit._lock_key(TOKEN))


def test_lock_contention_does_not_queue_compile(token, monkeypatch):
    _injected_config(monkeypatch)
    monkeypatch.setattr(css_jit.artifacts, "get_output", lambda _token: None)
    monkeypatch.setattr(css_jit.artifacts, "get_error", lambda _token: None)
    monkeypatch.setattr(
        css_jit.executor,
        "submit_background",
        Mock(return_value=True),
    )
    cache.add(css_jit._lock_key(TOKEN), "1", 120)

    config = css_jit.prepare_html(None, HTML, fragment=False)

    assert config["mode"] == "poll"
    css_jit.executor.submit_background.assert_not_called()


def test_recent_error_returns_error_mode(token, monkeypatch):
    _injected_config(monkeypatch)
    monkeypatch.setattr(css_jit.artifacts, "get_output", lambda _token: None)
    monkeypatch.setattr(css_jit.artifacts, "get_error", lambda _token: "failed")

    config = css_jit.prepare_html(None, HTML, fragment=False)

    assert config["mode"] == "error"


def test_background_compile_stores_output_and_releases_lock(token, monkeypatch):
    inputs = Mock(return_value="input")
    output = Mock(return_value="compiled")
    stored = Mock()
    errors = Mock()
    monkeypatch.setattr(css_jit.artifacts, "get_input", inputs)
    monkeypatch.setattr(css_jit.compiler, "compile_input_stylesheet", output)
    monkeypatch.setattr(css_jit.artifacts, "store_output", stored)
    monkeypatch.setattr(css_jit.artifacts, "store_error", errors)
    lock_key = css_jit._lock_key(TOKEN)
    cache.add(lock_key, "1", 120)

    css_jit._compile_and_store(TOKEN, lock_key)

    output.assert_called_once_with("input")
    stored.assert_called_once_with(TOKEN, "compiled")
    errors.assert_not_called()
    assert cache.get(lock_key) is None


def test_background_compile_stores_error_and_releases_lock(token, monkeypatch):
    monkeypatch.setattr(css_jit.artifacts, "get_input", lambda _token: "input")
    monkeypatch.setattr(
        css_jit.compiler,
        "compile_input_stylesheet",
        Mock(side_effect=TailwindCompilationError("failed")),
    )
    errors = Mock()
    monkeypatch.setattr(css_jit.artifacts, "store_error", errors)
    lock_key = css_jit._lock_key(TOKEN)
    cache.add(lock_key, "1", 120)

    css_jit._compile_and_store(TOKEN, lock_key)

    errors.assert_called_once_with(TOKEN, css_jit.ERROR_MESSAGE)
    assert cache.get(lock_key) is None


def test_compile_css_for_html_is_single_flight(monkeypatch):
    monkeypatch.setattr(css_jit, "_input_token", lambda html, fragment: TOKEN)
    monkeypatch.setattr(css_jit, "_server_lock_key", lambda token, theme: "lock")
    lock_key = "lock"
    cache.add(lock_key, "1", 120)

    with pytest.raises(TailwindCompilationError):
        css_jit.compile_css_for_html("<div class='flex'></div>")

    cache.delete(lock_key)


def test_compile_css_for_html_releases_lock_on_success(monkeypatch):
    monkeypatch.setattr(css_jit, "_input_token", lambda html, fragment: TOKEN)
    monkeypatch.setattr(css_jit, "_server_lock_key", lambda token, theme: "lock")
    monkeypatch.setattr(
        css_jit.daisie_server,
        "compile_css_for_html",
        lambda html, theme=None, fragment=False: "compiled",
    )

    assert css_jit.compile_css_for_html("<div class='flex'></div>") == "compiled"
    assert cache.get("lock") is None
