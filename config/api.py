from typing import TYPE_CHECKING

from django.conf import settings
from django.contrib.auth.decorators import user_passes_test
from django.core.cache import cache
from django.db import DatabaseError
from django.db import connection
from django.http import JsonResponse
from ninja import NinjaAPI
from ninja.security import SessionAuth

from neuromancers_network.core.bootstrap_state import current_status

if TYPE_CHECKING:
    from django.http import HttpRequest

staff_required = user_passes_test(lambda u: u.is_active and u.is_staff)

READY_CACHE_KEY = "config.api.ready"
READY_CACHE_TIMEOUT_SECONDS = 5


api = NinjaAPI(
    urls_namespace="api",
    auth=SessionAuth(),
    docs_decorator=staff_required,
)

api.add_router("/users/", "neuromancers_network.users.api.views.router")
api.add_router("/peers/", "neuromancers_network.peers.api.router")
api.add_router("/meetings/", "neuromancers_network.meetings.api.router")
api.add_router("/analytics/", "neuromancers_network.analytics.api.router")


@api.get("/health", auth=None)
def health(request: HttpRequest) -> dict[str, str]:
    return {"status": "ok", "revision": settings.GIT_COMMIT_SHA}


def _json(payload: dict[str, str], *, status: int = 200) -> JsonResponse:
    response = JsonResponse(payload, status=status)
    response["Cache-Control"] = "no-store"
    return response


def _database_ready() -> bool:
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except DatabaseError:
        return False
    return True


def _cache_ready() -> bool:
    try:
        import redis.exceptions  # noqa: PLC0415
    except ImportError:  # pragma: no cover - redis is a production dependency
        cache_errors: tuple[type[BaseException], ...] = (OSError,)
    else:
        cache_errors = (redis.exceptions.RedisError, OSError)

    try:
        cache.set(READY_CACHE_KEY, "1", READY_CACHE_TIMEOUT_SECONDS)
        return cache.get(READY_CACHE_KEY) == "1"
    except cache_errors:
        return False


@api.get("/ready", auth=None)
def ready(request: HttpRequest) -> JsonResponse:
    revision = settings.GIT_COMMIT_SHA
    if not _database_ready():
        return _json(
            {"status": "database-unavailable", "revision": revision},
            status=503,
        )
    if not _cache_ready():
        return _json(
            {"status": "cache-unavailable", "revision": revision},
            status=503,
        )
    if not settings.BOOTSTRAP_GATE_ENABLED:
        return _json({"status": "ready", "revision": revision})

    status = current_status()
    http_status = 200 if status.serving_allowed else 503
    public_status = "ready" if status.serving_allowed else status.phase.value
    return _json(
        {"status": public_status, "revision": revision},
        status=http_status,
    )
