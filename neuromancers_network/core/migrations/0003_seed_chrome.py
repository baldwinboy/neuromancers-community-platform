"""Seed the default theme, chrome menus and error pages."""

from django.db import migrations

ERROR_PAGES = {
    400: "Bad request",
    401: "Not authorised",
    403: "Forbidden",
    404: "Page not found",
    429: "Too many requests",
    500: "Something went wrong",
}


def _seed_theme(apps):
    DaisyUITheme = apps.get_model("wagtail_daisIE", "DaisyUITheme")
    theme, _ = DaisyUITheme.objects.get_or_create(
        name="neuromancers",
        defaults={"default": True},
    )
    for relation in ("colors", "radii", "sizes", "effects", "background"):
        manager = getattr(theme, relation)
        if not manager.exists():
            manager.create()
    return theme


def _seed_menus(apps):
    DaisyUIMenu = apps.get_model("wagtail_daisIE_menus", "DaisyUIMenu")
    for name, layout in (
        ("Main navigation", "navbar"),
        ("Footer", "footer"),
    ):
        DaisyUIMenu.objects.get_or_create(name=name, defaults={"layout": layout})


def _seed_error_pages(apps):
    ErrorPage = apps.get_model("wagtail_daisIE_errors", "ErrorPage")
    for status_code, title in ERROR_PAGES.items():
        ErrorPage.objects.get_or_create(
            status_code=status_code,
            defaults={"title": title, "is_active": True},
        )


def forwards(apps, schema_editor):
    """Seed theme, menus and error pages only.

    Page seeding moved to ``0026_seed_pages``: it needs the runtime page models
    and therefore a current schema, which does not exist at this position.
    """
    _seed_theme(apps)
    _seed_menus(apps)
    _seed_error_pages(apps)


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0002_initial"),
        ("wagtail_daisIE", "0001_initial"),
        ("wagtail_daisIE_menus", "0001_initial"),
        ("wagtail_daisIE_errors", "0001_initial"),
        # Saving pages triggers the search backend, which needs its index table.
        ("wagtailsearch", "0010_add_text_fields"),
    ]
    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
