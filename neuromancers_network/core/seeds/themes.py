"""Seed both DaisyUI themes from the committed fixture.

``data/themes.json`` is generated once by ``scripts/extract_theme_fixture.py``
from the project's content snapshot; the seeder never reads that snapshot at
runtime.

Two shapes matter:

- ``DaisyUITheme`` is keyed by ``name`` and has no integer id.
- Every single-row relation (colours, radii, sizes, effects, background, fonts)
  is capped at one row per theme by the admin (``max_num=1``). Migration
  ``0003_seed_chrome`` already created one empty row for each, so the seeder
  updates that row rather than adding a second one.

A ``null`` value means the snapshot predates that column; the model default is
kept instead of writing ``None`` over it.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

FIXTURE_PATH = Path(__file__).with_name("data") / "themes.json"

#: Single-row relations, in the order the admin expects their panels.
SINGLE_ROW_FIELDS: dict[str, tuple[str, ...]] = {
    "colors": (
        "primary",
        "primary_content",
        "secondary",
        "secondary_content",
        "accent",
        "accent_content",
        "neutral",
        "neutral_content",
        "base_100",
        "base_200",
        "base_300",
        "base_content",
        "info",
        "info_content",
        "success",
        "success_content",
        "warning",
        "warning_content",
        "error",
        "error_content",
    ),
    "radii": ("box", "field", "selector"),
    "sizes": ("field", "selector", "border"),
    "effects": ("depth", "noise"),
}

#: ``null`` in these columns is meaningful (the column is nullable).
NULLABLE = {"color", "image"}


#: Models that own each single-row relation.
def single_row_models() -> dict[str, type]:
    """Return ``{relation: model}`` for the single-row relations."""
    from wagtail_daisIE.models import box  # noqa: PLC0415
    from wagtail_daisIE.models import colors  # noqa: PLC0415

    return {
        "colors": colors.DaisyUIThemeColors,
        "radii": box.DaisyUIThemeRadii,
        "sizes": box.DaisyUIThemeSizes,
        "effects": box.DaisyUIThemeEffects,
    }


class ThemeSeedError(RuntimeError):
    """Raised when the fixture cannot be applied."""


def load_fixture(path: Path = FIXTURE_PATH) -> dict[str, Any]:
    """Return the parsed theme fixture."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        message = (
            f"Theme fixture missing at {path}. Run "
            "scripts/extract_theme_fixture.py against the content snapshot."
        )
        raise ThemeSeedError(message) from exc
    except json.JSONDecodeError as exc:
        message = f"Theme fixture at {path} is not valid JSON: {exc}"
        raise ThemeSeedError(message) from exc


def _apply(row, values: dict[str, Any]) -> bool:
    """Assign the non-null *values* onto *row*; return whether anything changed."""
    changed = False
    for field, value in values.items():
        if value is None and field not in NULLABLE:
            continue
        if getattr(row, field) != value:
            setattr(row, field, value)
            changed = True
    return changed


def _single_row(theme, relation: str, values: dict[str, Any]) -> None:
    """Reconcile *relation* to exactly one row for *theme*.

    The admin caps these relations at one row (``max_num=1``); migration
    ``0003_seed_chrome`` created one per theme, and earlier seeding passes may
    have left more, so surplus rows are removed rather than left orphaned.
    """
    model = single_row_models()[relation]
    row = model.objects.filter(theme=theme).order_by("sort_order", "pk").first()
    if row is None:
        row = model(theme=theme)
    _apply(row, values)
    # Always save: a relation whose values already match the model defaults
    # (effects, for one) would otherwise stay unsaved and have no pk.
    row.save()

    surplus = model.objects.filter(theme=theme)
    if row.pk is not None:
        surplus = surplus.exclude(pk=row.pk)
    surplus.delete()


def _clear_children(manager, model) -> None:
    """Delete every row the child *manager* covers, through a plain queryset.

    A modelcluster child manager is a deferred relation: once it holds pending
    changes its queryset is a ``FakeQuerySet`` with no ``delete``. Deleting by
    primary key sidesteps that entirely.
    """
    pks = list(manager.values_list("pk", flat=True))
    if pks:
        model.objects.filter(pk__in=pks).delete()


def _non_null(values: dict[str, Any]) -> dict[str, Any]:
    return {
        key: value
        for key, value in values.items()
        if value is not None or key in NULLABLE
    }


#: Fixture keys written for each nested row. Anything else in the fixture
#: (such as a ``stops`` or ``fallbacks`` list) is handled separately.
LAYER_FIELDS = (
    "layer_type",
    "color",
    "gradient_shape",
    "gradient_angle",
    "position",
    "size",
    "repeat",
)
STOP_FIELDS = ("color", "position")
FAMILY_FIELDS = ("role", "name", "font_family", "generic_font_family", "url")
FALLBACK_FIELDS = ("name",)
CDN_FIELDS = ("url", "label")


def _layer_values(spec: dict[str, Any]) -> dict[str, Any]:
    return {field: spec.get(field) for field in LAYER_FIELDS}


def _family_values(spec: dict[str, Any]) -> dict[str, Any]:
    return {field: spec.get(field) for field in FAMILY_FIELDS}


def _fallback_values(spec: dict[str, Any]) -> dict[str, Any]:
    return {field: spec.get(field) for field in FALLBACK_FIELDS}


def _seed_background(theme, background: dict[str, Any] | None) -> None:
    from wagtail_daisIE.models.background import DaisyUIThemeBackgroundLayer  # noqa: PLC0415
    from wagtail_daisIE.models.background import DaisyUIThemeBackgroundLayerGradientStop  # noqa: PLC0415

    layers = (background or {}).get("layers") or []
    # The theme keeps its background row even with no layers: the snapshot's
    # themes have a row and no layers, and the email renderer reads the row.
    background_row = (
        theme.background.model.objects.filter(theme=theme)
        .order_by("sort_order", "pk")
        .first()
    )
    if background_row is None:
        background_row = theme.background.model.objects.create(theme=theme)

    _clear_children(background_row.layers, DaisyUIThemeBackgroundLayer)
    for layer_index, spec in enumerate(layers):
        stops = spec.get("stops") or []
        created = DaisyUIThemeBackgroundLayer.objects.create(
            background=background_row,
            sort_order=layer_index,
            **_non_null(_layer_values(spec)),
        )
        for stop_index, stop in enumerate(stops):
            DaisyUIThemeBackgroundLayerGradientStop.objects.create(
                layer=created,
                sort_order=stop_index,
                **{field: stop.get(field) for field in STOP_FIELDS},
            )


def _seed_fonts(theme, fonts: dict[str, Any] | None) -> None:
    from wagtail_daisIE.models.fonts import DaisyUIThemeFontFallback  # noqa: PLC0415
    from wagtail_daisIE.models.fonts import DaisyUIThemeFontFamily  # noqa: PLC0415

    data = fonts or {}
    fonts_row = (
        theme.fonts.model.objects.filter(theme=theme)
        .order_by("sort_order", "pk")
        .first()
    )
    if fonts_row is None:
        fonts_row = theme.fonts.model.objects.create(theme=theme)
    _apply(
        fonts_row,
        {
            "base_font_size": data.get("base_font_size"),
            "line_height": data.get("line_height"),
        },
    )
    fonts_row.save()

    _clear_children(fonts_row.font_families, DaisyUIThemeFontFamily)
    for index, family in enumerate(data.get("font_families") or []):
        fallbacks = family.get("fallbacks") or []
        created = DaisyUIThemeFontFamily.objects.create(
            fonts=fonts_row,
            sort_order=index,
            **_non_null(_family_values(family)),
        )
        for fallback_index, fallback in enumerate(fallbacks):
            DaisyUIThemeFontFallback.objects.create(
                font_family=created,
                sort_order=fallback_index,
                **_non_null(_fallback_values(fallback)),
            )


def _seed_cdns(theme, cdns: list[dict[str, Any]] | None) -> None:
    from wagtail_daisIE.models.fonts import DaisyUIThemeFontCDN  # noqa: PLC0415

    _clear_children(theme.font_cdns, DaisyUIThemeFontCDN)
    for index, cdn in enumerate(cdns or []):
        DaisyUIThemeFontCDN.objects.create(
            theme=theme,
            sort_order=index,
            **{field: cdn.get(field) for field in CDN_FIELDS},
        )


def seed_themes(*, force: bool = False) -> None:
    """Create or update the seeded DaisyUI themes.

    ``force`` rewrites existing rows; without it the seeder only fills gaps.
    """
    from wagtail_daisIE.models import DaisyUITheme  # noqa: PLC0415

    fixture = load_fixture()
    themes = fixture.get("themes") or []
    if not themes:
        message = "The theme fixture contains no themes."
        raise ThemeSeedError(message)

    for spec in themes:
        name = spec["name"]
        theme, created = DaisyUITheme.objects.get_or_create(name=name)
        if not created and not force:
            logger.debug("Theme %s already exists; leaving it untouched.", name)
            continue

        for field in ("default", "prefers_dark", "color_scheme", "main_design"):
            value = spec.get(field)
            if value is None:
                continue
            setattr(theme, field, value)
        theme.save()

        for relation in SINGLE_ROW_FIELDS:
            _single_row(theme, relation, spec.get(relation) or {})
        _seed_background(theme, spec.get("background"))
        _seed_fonts(theme, spec.get("fonts"))
        _seed_cdns(theme, spec.get("font_cdns"))

    defaults = [theme for theme in themes if theme.get("default")]
    if len(defaults) != 1:
        message = f"Expected exactly one default theme, found {len(defaults)}."
        raise ThemeSeedError(message)
