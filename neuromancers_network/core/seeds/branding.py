"""Code-owned site identity applied during page seeding."""

from __future__ import annotations

from django.conf import settings

SITE_NAME = "Our Care Network"


def seed_brand_identity(home) -> None:
    """Reconcile the site records, the default site root and the home title.

    This seed owns the default Site identity so content migrations do not need
    to hardcode a domain. Wagtail derives ``Site.root_url`` from the hostname
    and port, so the canonical HTTPS site is stored with ``port=443``.
    """
    from django.contrib.sites.models import Site as DjangoSite  # noqa: PLC0415
    from wagtail.models import Site as WagtailSite  # noqa: PLC0415

    canonical_domain = getattr(settings, "CANONICAL_DOMAIN", None)

    django_updates = {"name": SITE_NAME}
    wagtail_updates: dict[str, object] = {
        "site_name": SITE_NAME,
        "root_page": home,
    }
    if canonical_domain:
        django_updates["domain"] = canonical_domain
        wagtail_updates["hostname"] = canonical_domain
        wagtail_updates["port"] = 443

    DjangoSite.objects.filter(pk=settings.SITE_ID).update(**django_updates)
    WagtailSite.objects.filter(is_default_site=True).update(**wagtail_updates)

    if home.title != SITE_NAME:
        home.title = SITE_NAME
        home.save(update_fields=["title"])
        home.save_revision().publish()


__all__ = ["SITE_NAME", "seed_brand_identity"]
