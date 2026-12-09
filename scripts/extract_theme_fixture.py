"""Extract the seeded DaisyUI themes from a database snapshot.

One-off maintenance tool. It restores nothing itself: point it at a database
whose theme tables were loaded from the project snapshot, and it writes the
committed fixture that ``neuromancers_network/core/seeds/themes.py`` reads.

    python scripts/extract_theme_fixture.py \\
        --database-url postgresql://postgres:postgres@localhost/theme_extract \\
        --out neuromancers_network/core/seeds/data/themes.json

The fixture is keyed by model field names and carries no primary keys, foreign
keys, ``sort_order`` values or Wagtail revision columns, so the seeder can
reconcile rows by name and order alone.

The snapshot predates daisIE 4.0.0, so a relation may be missing or a column may
not exist. The extractor reads ``information_schema.columns`` first and
selects only what is present; every omission is reported instead of failing.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING
from typing import Any

if TYPE_CHECKING:
    from collections.abc import Iterable

#: Relations read, as ``(key, table)`` pairs in dependency order.
TABLE_BY_KEY: dict[str, str] = {
    "theme": "wagtail_daisIE_daisyuitheme",
    "colors": "wagtail_daisIE_daisyuithemecolors",
    "radii": "wagtail_daisIE_daisyuithemeradii",
    "sizes": "wagtail_daisIE_daisyuithemesizes",
    "effects": "wagtail_daisIE_daisyuithemeeffects",
    "background": "wagtail_daisIE_daisyuithemebackground",
    "background_layer": "wagtail_daisIE_daisyuithemebackgroundlayer",
    "gradient_stop": "wagtail_daisIE_daisyuithemebackgroundlayergradientstop",
    "fonts": "wagtail_daisIE_daisyuithemefonts",
    "font_family": "wagtail_daisIE_daisyuithemefontfamily",
    "font_fallback": "wagtail_daisIE_daisyuithemefontfallback",
    "font_cdn": "wagtail_daisIE_daisyuithemefontcdn",
}

#: Theme columns the seeder owns; everything else is CMS bookkeeping.
THEME_FIELDS = ("name", "default", "prefers_dark", "color_scheme", "main_design")

#: Columns carried into the fixture for each relation.
VALUES: dict[str, tuple[str, ...]] = {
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
    "background_layer": (
        "layer_type",
        "color",
        "gradient_shape",
        "gradient_angle",
        "position",
        "size",
        "repeat",
    ),
    "gradient_stop": ("color", "position"),
    "fonts": ("base_font_size", "line_height"),
    "font_family": ("role", "name", "font_family", "generic_font_family", "url"),
    "font_fallback": ("font_family", "name"),
    "font_cdn": ("url", "label"),
}


class ExtractionError(RuntimeError):
    """Raised when the snapshot cannot yield a usable fixture."""


class Reader:
    """Reads the snapshot schema and rows with tolerant, logged queries."""

    def __init__(self, cursor) -> None:
        self.cursor = cursor
        self.tables = self._tables()
        self.columns = {
            key: self._columns(table)
            for key, table in TABLE_BY_KEY.items()
            if table in self.tables
        }
        for table in TABLE_BY_KEY.values():
            if table not in self.tables:
                _warn(f"relation not present in the snapshot: {table}")

    def _tables(self) -> set[str]:
        # Only base tables: indexes and sequences share the ``pg_class``
        # namespace and would otherwise be mistaken for tables. Uses
        # ``current_schemas(true)`` so a session whose ``search_path`` differs
        # from ``current_schema()`` still sees ``public``.
        self.cursor.execute(
            """
            select table_name
            from information_schema.tables
            where table_schema = any(current_schemas(true))
              and table_type = 'BASE TABLE'
            """,
        )
        return {row[0] for row in self.cursor.fetchall()}

    def _columns(self, table: str) -> set[str]:
        self.cursor.execute(
            """
            select column_name
            from information_schema.columns
            where table_schema = any(current_schemas(true)) and table_name = %s
            """,
            [table],
        )
        # ``information_schema`` reports quoted mixed-case names verbatim, so
        # ``table_name`` matches the physical name exactly.
        return {row[0] for row in self.cursor.fetchall()}

    def rows(
        self,
        key: str,
        wanted: Iterable[str],
        *,
        where: tuple[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """Return *wanted* columns from the relation *key*."""
        table = TABLE_BY_KEY[key]
        available = self.columns.get(key, set())
        requested = list(wanted)
        present = [column for column in requested if column in available]
        missing = [column for column in requested if column not in available]
        if missing:
            _warn(f"{table}: missing columns {', '.join(missing)}")
        if not present:
            if "id" not in available:
                return []
            present = ["id"]
        for column in present:
            if column not in requested:
                requested.insert(0, column)

        sql = (
            f"select {', '.join(_quote(column) for column in present)} "  # noqa: S608
            f"from {_quote(table)}"
        )
        params: list[Any] | None = None
        if where is not None:
            sql += f" where {_quote(where[0])} = %s"
            params = [where[1]]
        order = [
            _quote(column) for column in ("sort_order", "id") if column in available
        ]
        if order:
            sql += f" order by {', '.join(order)}"

        self.cursor.execute(sql, params)
        return [dict(zip(present, row, strict=True)) for row in self.cursor.fetchall()]


def _quote(identifier: str) -> str:
    """Quote a mixed-case PostgreSQL identifier."""
    return '"' + identifier.replace('"', '""') + '"'


def _warn(message: str) -> None:
    sys.stderr.write(f"warning: {message}\n")


def _pick(row: dict[str, Any], columns: Iterable[str]) -> dict[str, Any]:
    return {column: row.get(column) for column in columns}


def extract(cursor) -> dict[str, Any]:
    """Return the fixture document built from the open *cursor*'s database."""
    reader = Reader(cursor)

    if "theme" not in reader.columns:
        message = "The snapshot has no DaisyUI theme table."
        raise ExtractionError(message)

    themes = reader.rows("theme", THEME_FIELDS)
    if not themes:
        message = "The snapshot has no rows in the DaisyUI theme table."
        raise ExtractionError(message)

    document = [_theme_document(reader, theme) for theme in themes]
    document.sort(key=lambda theme: theme["name"])

    names = [theme["name"] for theme in document]
    if "neuromancers" not in names:
        message = f"The snapshot is missing the 'neuromancers' theme: {names}"
        raise ExtractionError(message)

    return {"themes": document}


def _theme_document(reader: Reader, theme: dict[str, Any]) -> dict[str, Any]:
    name = theme["name"]
    main_design = theme.get("main_design") or []
    if isinstance(main_design, str):
        main_design = json.loads(main_design)

    document: dict[str, Any] = {
        "name": name,
        "default": bool(theme.get("default", False)),
        "prefers_dark": bool(theme.get("prefers_dark", False)),
        "color_scheme": theme.get("color_scheme") or "light",
        "main_design": main_design,
    }

    # ``DaisyUITheme`` is keyed by its ``name``; there is no integer id.
    def children(key: str) -> list[dict[str, Any]]:
        if key not in reader.columns:
            return []
        return reader.rows(key, VALUES[key], where=("theme_id", name))

    # Single-row relations: the admin enforces max_num=1.
    for key in ("colors", "radii", "sizes", "effects"):
        rows = children(key)
        if not rows:
            continue
        if len(rows) > 1:
            _warn(f"{name}: {len(rows)} {TABLE_BY_KEY[key]} rows; using the first")
        document[key] = _pick(rows[0], VALUES[key])

    if "background" in reader.columns:
        document["background"] = _background(reader, theme)
    if "fonts" in reader.columns:
        document["fonts"] = _fonts(reader, theme)
    if "font_cdn" in reader.columns:
        document["font_cdns"] = [
            _pick(row, VALUES["font_cdn"]) for row in children("font_cdn")
        ]

    return document


def _background(reader: Reader, theme: dict[str, Any]) -> dict[str, Any]:
    rows = reader.rows("background", ("id",), where=("theme_id", theme["name"]))
    if not rows:
        return {"layers": []}

    layers = []
    for layer in reader.rows(
        "background_layer",
        ("id", *VALUES["background_layer"], "image"),
        where=("background_id", rows[0]["id"]),
    ):
        if layer.get("image"):
            # A fresh database has no such image; shipping the id would leave a
            # dangling reference, so the layer keeps its solid/gradient form.
            _warn(
                f"{theme['name']}: background layer {layer['id']} uses image "
                f"{layer['image']}; the reference is dropped from the fixture",
            )
        stops = reader.rows(
            "gradient_stop",
            ("layer", *VALUES["gradient_stop"]),
            where=("layer_id", layer["id"]),
        )
        layers.append(
            {
                **_pick(layer, VALUES["background_layer"]),
                "stops": [_pick(stop, VALUES["gradient_stop"]) for stop in stops],
            },
        )
    return {"layers": layers}


def _fonts(reader: Reader, theme: dict[str, Any]) -> dict[str, Any]:
    rows = reader.rows(
        "fonts",
        ("id", *VALUES["fonts"]),
        where=("theme_id", theme["name"]),
    )
    if not rows:
        return {"base_font_size": "1rem", "line_height": 1.5, "font_families": []}

    fonts = rows[0]
    families = []
    for family in reader.rows(
        "font_family",
        ("id", *VALUES["font_family"]),
        where=("fonts_id", fonts["id"]),
    ):
        fallbacks = reader.rows(
            "font_fallback",
            ("id", *VALUES["font_fallback"]),
            where=("font_family_id", family["id"]),
        )
        families.append(
            {
                **_pick(family, VALUES["font_family"]),
                "fallbacks": [_pick(row, VALUES["font_fallback"]) for row in fallbacks],
            },
        )

    return {
        "base_font_size": fonts.get("base_font_size"),
        "line_height": fonts.get("line_height"),
        "font_families": families,
    }


def write(document: dict[str, Any], out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n")


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database-url",
        required=True,
        help="PostgreSQL URL for a database loaded from the project snapshot.",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("neuromancers_network/core/seeds/data/themes.json"),
        help="Fixture path to write.",
    )
    parser.add_argument("--dry-run", action="store_true", help="Print instead of write")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)

    import psycopg  # noqa: PLC0415

    try:
        with (
            psycopg.connect(args.database_url) as connection,
            connection.cursor() as cursor,
        ):
            document = extract(cursor)
    except psycopg.Error as exc:
        sys.stderr.write(f"error: cannot read the snapshot: {exc}\n")
        return 1
    except ExtractionError as exc:
        sys.stderr.write(f"error: {exc}\n")
        return 1

    if args.dry_run:
        sys.stdout.write(json.dumps(document, indent=2, ensure_ascii=False) + "\n")
        return 0

    write(document, args.out)
    sys.stdout.write(f"wrote {args.out} ({len(document['themes'])} themes)\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
