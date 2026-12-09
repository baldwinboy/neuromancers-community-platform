from __future__ import annotations

import json

import pytest
from django.test import override_settings

from neuromancers_network.core import bootstrap_state
from neuromancers_network.core.bootstrap_state import BootstrapPhase
from neuromancers_network.core.bootstrap_state import current_status
from neuromancers_network.core.bootstrap_state import read_status
from neuromancers_network.core.bootstrap_state import reset_status_cache
from neuromancers_network.core.bootstrap_state import write_status

SHA = "a" * 40
OTHER_SHA = "b" * 40


@pytest.fixture(autouse=True)
def _reset_cache() -> None:
    reset_status_cache()
    yield
    reset_status_cache()


def _settings(tmp_path, revision: str = SHA):
    return override_settings(
        BOOTSTRAP_STATE_DIR=str(tmp_path),
        GIT_COMMIT_SHA=revision,
    )


def test_complete_is_cached_indefinitely(tmp_path, monkeypatch) -> None:
    write_status(tmp_path, SHA, BootstrapPhase.COMPLETE)
    monkeypatch.setattr(bootstrap_state, "_monotonic", lambda: 100.0)

    with _settings(tmp_path):
        assert current_status().phase is BootstrapPhase.COMPLETE
        (tmp_path / "state.json").unlink()
        assert current_status().phase is BootstrapPhase.COMPLETE


def test_pending_expires_after_one_second(tmp_path, monkeypatch) -> None:
    write_status(tmp_path, SHA, BootstrapPhase.PENDING)
    now = 100.0
    monkeypatch.setattr(bootstrap_state, "_monotonic", lambda: now)

    with _settings(tmp_path):
        assert current_status().phase is BootstrapPhase.PENDING
        (tmp_path / "state.json").write_text(
            json.dumps({"revision": SHA, "phase": "complete"}),
            encoding="utf-8",
        )
        assert current_status().phase is BootstrapPhase.PENDING

        now = 101.1
        assert current_status().phase is BootstrapPhase.COMPLETE


def test_write_status_invalidates(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(bootstrap_state, "_monotonic", lambda: 100.0)
    write_status(tmp_path, SHA, BootstrapPhase.PENDING)

    with _settings(tmp_path):
        assert current_status().phase is BootstrapPhase.PENDING
        write_status(tmp_path, SHA, BootstrapPhase.COMPLETE)
        assert current_status().phase is BootstrapPhase.COMPLETE


def test_revision_change_uses_new_key(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(bootstrap_state, "_monotonic", lambda: 100.0)
    write_status(tmp_path, SHA, BootstrapPhase.COMPLETE)

    with _settings(tmp_path, SHA):
        assert current_status().phase is BootstrapPhase.COMPLETE

    with _settings(tmp_path, OTHER_SHA):
        assert current_status().phase is BootstrapPhase.PENDING


def test_read_status_remains_pure(tmp_path) -> None:
    write_status(tmp_path, SHA, BootstrapPhase.PENDING)

    with _settings(tmp_path):
        current_status()
        (tmp_path / "state.json").write_text(
            json.dumps({"revision": SHA, "phase": "complete"}),
            encoding="utf-8",
        )
        assert read_status(tmp_path, SHA).phase is BootstrapPhase.COMPLETE
