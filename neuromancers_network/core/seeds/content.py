"""The application seed pipeline and the wipe helpers behind ``reset_content``.

:func:`seed_app` is the single code-owned seed path for local startup,
production bootstrap and ``reset_content``:

    themes → pages/forms/feeds/menus → errors → cookies → periodic tasks →
    auth pages → help → dashboard → email → detail-page validation →
    reference and search index rebuilds.

:func:`wipe_content` removes everything those steps own and nothing else. It is
the inverse of :func:`seed_app` and is only called from
``manage.py reset_content``.

Seeding steps re-create feeds and menus through the page seeder, so they share
that step on the way in. On the way out every owned table is emptied explicitly.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING
from typing import Any

from django.core.management.color import no_style
from django.db import connection
from django.db import transaction

from neuromancers_network.core.seeds.auth_pages import seed_auth_pages
from neuromancers_network.core.seeds.cookies import seed_cookies
from neuromancers_network.core.seeds.errors import seed_error_pages
from neuromancers_network.core.seeds.pages import seed_pages
from neuromancers_network.core.seeds.periodic_tasks import seed_periodic_tasks
from neuromancers_network.core.seeds.themes import seed_themes

if TYPE_CHECKING:
    from collections.abc import Callable
    from collections.abc import Iterable

logger = logging.getLogger(__name__)


class ContentSeedError(RuntimeError):
    """Raised when a content seed step cannot complete."""


@dataclass(frozen=True)
class SeedStep:
    """One step of the content pipeline."""

    name: str
    run: Callable[[], None]


def _seed_help() -> None:
    from django.core.management import call_command  # noqa: PLC0415

    call_command("seed_help_guide", force=True)


def _seed_email() -> None:
    from django.core.management import call_command  # noqa: PLC0415

    call_command("seed_email_templates", force=True)


def _clear_reusable_blocks() -> None:
    """Keep the reusable-block library empty (SEED-11)."""
    from wagtail_daisIE.models import ReusableBlock  # noqa: PLC0415

    ReusableBlock.objects.all().delete()


def _rebuild_indexes() -> None:
    from django.core.management import call_command  # noqa: PLC0415

    call_command("rebuild_references_index")
    call_command("update_index")


def _validate_pages() -> None:
    from wagtail_daisIE.detail_pages.validation import validate_detail_pages  # noqa: PLC0415

    validate_detail_pages(records=True)


def _seed_dashboard() -> None:
    from django.core.management import call_command  # noqa: PLC0415

    call_command("seed_dashboard", force=True)


#: The single application seed path, run with forced code-owned content.
#:
#: This is the pipeline used by local startup, production bootstrap and
#: ``reset_content``. Steps share one transaction so a failure leaves the
#: previous content intact.
SEED_APP_PIPELINE: tuple[SeedStep, ...] = (
    SeedStep("themes", lambda: seed_themes(force=True)),
    # Feeds, pages, forms and menus are created together by the page seeder.
    SeedStep("pages", lambda: seed_pages(force=True)),
    SeedStep("errors", lambda: seed_error_pages(force=True)),
    SeedStep("cookies", lambda: seed_cookies(force=True)),
    SeedStep("periodic_tasks", seed_periodic_tasks),
    SeedStep("auth", lambda: seed_auth_pages(force=True)),
    SeedStep("help", _seed_help),
    SeedStep("dashboard", _seed_dashboard),
    SeedStep("email", _seed_email),
    SeedStep("validation", _validate_pages),
    SeedStep("indexes", _rebuild_indexes),
)


def seed_app() -> None:
    """Seed every piece of code-owned application content.

    Code owns the seeded pages, forms, themes, feeds, menus, errors, cookies,
    auth pages, help rows, dashboard body and email templates. A run therefore
    converges those objects to the committed seed values and overwrites admin
    edits to them. User-owned data is never touched.
    """
    with transaction.atomic():
        for step in SEED_APP_PIPELINE:
            logger.info("Seeding application content step %s", step.name)
            try:
                step.run()
            except Exception as exc:
                message = f"Content seed step {step.name!r} failed: {exc}"
                raise ContentSeedError(message) from exc


def finalize_reset() -> None:
    """Run the reusable-block cleanup owned by a reset.

    Search indexes are rebuilt by the final ``seed_app`` step so every seed
    path (local start, bootstrap, reset) leaves the same index state.
    """
    _clear_reusable_blocks()


# ---------------------------------------------------------------------------
# Wipe
# ---------------------------------------------------------------------------

#: ``(label, model)`` pairs emptied by a reset. Order matters: child rows
#: before their parents, pages before feeds and menus.
WIPE_TARGETS: tuple[tuple[str, str], ...] = (
    ("core.GlossaryTerm", "core.GlossaryTerm"),
    ("core.HelpArticle", "core.HelpArticle"),
    ("core.HelpCategory", "core.HelpCategory"),
    ("core.Cookie", "core.Cookie"),
    ("wagtail_daisIE_errors.ErrorPage", "wagtail_daisIE_errors.ErrorPage"),
    ("wagtail_daisIE.ReusableBlock", "wagtail_daisIE.ReusableBlock"),
    (
        "wagtail_daisIE_allauth_ui.AllauthPageOverride",
        "wagtail_daisIE_allauth_ui.AllauthPageOverride",
    ),
    ("wagtail_daisIE_feeds.Feed", "wagtail_daisIE_feeds.Feed"),
    ("wagtail_daisIE_menus.DaisyUIMenu", "wagtail_daisIE_menus.DaisyUIMenu"),
    ("wagtail_daisIE.DaisyUITheme", "wagtail_daisIE.DaisyUITheme"),
    (
        "wagtail_daisIE_notifications.EmailTemplate",
        "wagtail_daisIE_notifications.EmailTemplate",
    ),
    (
        "wagtail_daisIE_notifications.EmailReusableBlock",
        "wagtail_daisIE_notifications.EmailReusableBlock",
    ),
    ("django_celery_beat.PeriodicTask", "django_celery_beat.PeriodicTask"),
)


def _model(label: str) -> Any:
    from django.apps import apps  # noqa: PLC0415

    return apps.get_model(label)


def _page_descendants():
    """Return the page queryset a reset removes: every child of the home page."""
    from neuromancers_network.core.models import HomePage  # noqa: PLC0415

    home = HomePage.objects.live().first() or HomePage.objects.first()
    if home is None:
        return None
    return home.get_descendants()


def plan_wipe() -> dict[str, int]:
    """Return what a wipe would delete, keyed by label, without changing data."""
    plan: dict[str, int] = {}
    pages = _page_descendants()
    if pages is not None:
        plan["wagtailcore.Page (descendants of home)"] = pages.count()
    for label, _app_model in WIPE_TARGETS:
        model = _model(_app_model)
        count = model.objects.count()
        if count:
            plan[label] = count
    return plan


def _delete_queryset(queryset, label: str) -> None:
    """Delete *queryset* honouring protected foreign keys.

    ``EmailTemplate`` rows referenced by a campaign are protected and must be
    reconciled by the seeder rather than removed here.
    """
    from django.db.models import ProtectedError  # noqa: PLC0415

    try:
        queryset.delete()
    except ProtectedError:
        logger.warning(
            "Skipping %s: rows are protected by a campaign reference.",
            label,
        )


def reset_page_tree() -> None:
    """Delete every page below the live home page, keeping root and home."""
    pages = _page_descendants()
    if pages is None:
        return
    pages.delete()


def reset_feeds() -> None:
    """Delete every feed and reset its identity sequence."""
    from wagtail_daisIE.feeds.models import Feed  # noqa: PLC0415

    Feed.objects.all().delete()
    statements = connection.ops.sequence_reset_sql(no_style(), [Feed])
    if not statements:
        logger.warning(
            "Backend %s has no Feed sequence reset; pk == 1 is not guaranteed.",
            connection.vendor,
        )
        return
    with connection.cursor() as cursor:
        for statement in statements:
            cursor.execute(statement)


def wipe_content(*, keep: Iterable[str] = ()) -> None:
    """Delete the content this pipeline owns. Call inside a transaction.

    *keep* lists labels from :data:`WIPE_TARGETS` to leave alone.
    """
    kept = set(keep)
    with transaction.atomic():
        reset_page_tree()
        for label, app_model in WIPE_TARGETS:
            if label in kept:
                continue
            model = _model(app_model)
            if label == "wagtail_daisIE_feeds.Feed":
                reset_feeds()
                continue
            _delete_queryset(model.objects.all(), label)
