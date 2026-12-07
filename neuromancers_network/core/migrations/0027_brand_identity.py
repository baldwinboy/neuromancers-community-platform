"""Rename user-facing site records from the legacy brand."""

from __future__ import annotations

from django.db import migrations


LEGACY_NAME = "NEUROMANCERS Network"
NEW_NAME = "Our Care Network"


def forwards(apps, schema_editor):
    DjangoSite = apps.get_model("sites", "Site")
    WagtailSite = apps.get_model("wagtailcore", "Site")
    Page = apps.get_model("wagtailcore", "Page")

    DjangoSite.objects.filter(name=LEGACY_NAME).update(name=NEW_NAME)
    WagtailSite.objects.filter(site_name=LEGACY_NAME).update(site_name=NEW_NAME)
    WagtailSite.objects.filter(is_default_site=True, site_name="").update(
        site_name=NEW_NAME,
    )
    Page.objects.filter(title=LEGACY_NAME).update(title=NEW_NAME)


def backwards(apps, schema_editor):
    DjangoSite = apps.get_model("sites", "Site")
    WagtailSite = apps.get_model("wagtailcore", "Site")
    Page = apps.get_model("wagtailcore", "Page")

    DjangoSite.objects.filter(name=NEW_NAME).update(name=LEGACY_NAME)
    WagtailSite.objects.filter(site_name=NEW_NAME).update(site_name=LEGACY_NAME)
    Page.objects.filter(title=NEW_NAME).update(title=LEGACY_NAME)


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0026_seed_pages"),
        ("sites", "0004_alter_options_ordering_domain"),
        ("wagtailcore", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
