"""Code-owned site identity applied during page seeding."""

from __future__ import annotations

from django.conf import settings

SITE_NAME = "Our Care Network"
LEGACY_SITE_NAME = "NEUROMANCERS Network"


def seed_brand_identity(home) -> None:
    """Reconcile the site records and the home page title."""
    from django.contrib.sites.models import Site as DjangoSite  # noqa: PLC0415
    from wagtail.models import Site as WagtailSite  # noqa: PLC0415

    DjangoSite.objects.filter(pk=settings.SITE_ID).update(name=SITE_NAME)
    WagtailSite.objects.filter(is_default_site=True).update(site_name=SITE_NAME)

    if home.title == LEGACY_SITE_NAME:
        home.title = SITE_NAME
        home.save()
        home.save_revision().publish()


__all__ = ["LEGACY_SITE_NAME", "SITE_NAME", "seed_brand_identity"]
