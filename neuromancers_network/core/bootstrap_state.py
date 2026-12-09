"""Deployment bootstrap state shared by web, init, and Celery containers."""

from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
import time
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from django.conf import settings

logger = logging.getLogger(__name__)

STATE_FILE_NAME = "state.json"
CACHE_TTL_SECONDS = 1.0


class BootstrapPhase(StrEnum):
    PENDING = "pending"
    MIGRATING = "migrating"
    SEEDING = "seeding"
    COMPLETE = "complete"
    FAILED_MIGRATE = "failed-migrate"
    FAILED_BOOTSTRAP = "failed-bootstrap"


@dataclass(frozen=True)
class BootstrapStatus:
    revision: str
    phase: BootstrapPhase

    @property
    def serving_allowed(self) -> bool:
        return self.phase is BootstrapPhase.COMPLETE


#: In-process cache keyed by ``(state_dir, revision)``. ``COMPLETE`` entries
#: never expire; every other phase expires after one second so the gate sees
#: progress without reading the state file on every request.
_STATUS_CACHE: dict[tuple[str, str], tuple[BootstrapStatus, float | None]] = {}
_STATUS_CACHE_LOCK = threading.Lock()


def _monotonic() -> float:
    return time.monotonic()


def reset_status_cache() -> None:
    """Drop the in-process bootstrap state cache (used by tests and writes)."""
    with _STATUS_CACHE_LOCK:
        _STATUS_CACHE.clear()


def _state_path(state_dir: str | Path) -> Path:
    return Path(state_dir) / STATE_FILE_NAME


def read_status(state_dir: str | Path, revision: str) -> BootstrapStatus:
    path = _state_path(state_dir)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return BootstrapStatus(revision=revision, phase=BootstrapPhase.PENDING)
    except OSError, TypeError, ValueError:
        logger.warning("Could not read bootstrap state from %s", path, exc_info=True)
        return BootstrapStatus(revision=revision, phase=BootstrapPhase.PENDING)

    if not isinstance(data, dict) or data.get("revision") != revision:
        return BootstrapStatus(revision=revision, phase=BootstrapPhase.PENDING)

    try:
        phase = BootstrapPhase(data["phase"])
    except KeyError, TypeError, ValueError:
        logger.warning("Invalid bootstrap phase in %s: %r", path, data.get("phase"))
        return BootstrapStatus(revision=revision, phase=BootstrapPhase.PENDING)

    return BootstrapStatus(revision=revision, phase=phase)


def write_status(state_dir: str | Path, revision: str, phase: BootstrapPhase) -> None:
    directory = Path(state_dir)
    directory.mkdir(parents=True, exist_ok=True)
    payload = json.dumps({"revision": revision, "phase": phase.value})

    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            dir=directory,
            prefix=".state-",
            encoding="utf-8",
            delete=False,
        ) as handle:
            temporary = Path(handle.name)
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(_state_path(directory))
        temporary = None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)

    reset_status_cache()


def current_status() -> BootstrapStatus:
    key = (str(settings.BOOTSTRAP_STATE_DIR), settings.GIT_COMMIT_SHA)
    now = _monotonic()

    with _STATUS_CACHE_LOCK:
        cached = _STATUS_CACHE.get(key)
        if cached is not None:
            status, expires_at = cached
            if expires_at is None or now < expires_at:
                return status

    status = read_status(*key)
    expires_at = (
        None if status.phase is BootstrapPhase.COMPLETE else now + CACHE_TTL_SECONDS
    )

    with _STATUS_CACHE_LOCK:
        _STATUS_CACHE[key] = (status, expires_at)

    return status
