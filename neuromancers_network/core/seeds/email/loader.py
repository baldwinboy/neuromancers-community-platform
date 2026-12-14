"""Seed allauth and inbox notification email templates."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING

import yaml
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.db.models import ProtectedError

from neuromancers_network.core.seeds.email.builders import build_allauth_spec
from neuromancers_network.core.seeds.email.builders import build_body
from neuromancers_network.core.seeds.email.builders import build_event_spec
from neuromancers_network.core.seeds.email.components import ensure_components
from neuromancers_network.core.utils import absolute_url

if TYPE_CHECKING:
    from neuromancers_network.core.seeds.email.builders import EmailSpec
    from neuromancers_network.core.seeds.email.components import EmailComponents

DATA_PATH = Path(__file__).with_name("content.yaml")

logger = logging.getLogger(__name__)


def _load_data() -> dict:
    if not DATA_PATH.exists():
        return {}
    with DATA_PATH.open("r", encoding="utf-8") as handle:
        return yaml.safe_load(handle) or {}


def _theme():
    from wagtail_daisIE.models import DaisyUITheme  # noqa: PLC0415

    return DaisyUITheme.objects.filter(name="neuromancers").first()


def _validate_content(data: dict) -> None:
    from wagtail_daisIE.allauth_emails.catalogue import get_allauth_emails  # noqa: PLC0415

    expected_allauth = {email.prefix for email in get_allauth_emails()}
    expected_events = set(
        getattr(settings, "WAGTAIL_DAISIE_NOTIFICATION_BRIDGES", {}),
    )
    provided_allauth = set(data.get("allauth") or {})
    provided_events = set(data.get("events") or {})

    missing = [
        *(
            f"allauth:{prefix}"
            for prefix in sorted(expected_allauth - provided_allauth)
        ),
        *sorted(expected_events - provided_events),
    ]
    if missing:
        raise ImproperlyConfigured(
            "Missing email template copy for: " + ", ".join(missing),
        )


def _ensure_template(  # noqa: PLR0913
    spec: EmailSpec,
    body: list[tuple],
    *,
    template_key: str,
    force: bool,
    theme,
    template=None,
):
    from wagtail_daisIE.notifications.models import EmailTemplate  # noqa: PLC0415

    if template is None:
        template = EmailTemplate.objects.filter(template_key=template_key).first()
    if template is None:
        template = EmailTemplate(name=spec.name, template_key=template_key)
    template.name = spec.name
    template.template_key = template_key
    template.subject = spec.subject
    template.preheader = spec.preheader
    template.email_theme = theme
    if force or not template.content:
        template.content = body
    template.save()
    return template


def seed_allauth_templates(
    data: dict,
    *,
    force: bool,
    theme,
    components: EmailComponents,
) -> int:
    from wagtail_daisIE.allauth_emails.catalogue import get_allauth_emails  # noqa: PLC0415
    from wagtail_daisIE.allauth_emails.models import AllauthEmailOverride  # noqa: PLC0415

    count = 0
    for email in get_allauth_emails():
        spec = build_allauth_spec(
            email.prefix,
            email.label,
            data["allauth"][email.prefix],
        )
        template = _ensure_template(
            spec,
            build_body(spec, components, transactional=True),
            template_key=f"allauth:{email.prefix}",
            force=force,
            theme=theme,
        )
        AllauthEmailOverride.objects.update_or_create(
            template_prefix=email.prefix,
            defaults={"email_template": template, "is_active": True},
        )
        count += 1
    return count


def seed_event_templates(
    data: dict,
    *,
    force: bool,
    theme,
    components: EmailComponents,
    dashboard_url: str,
) -> int:
    from wagtail_daisIE.notifications.models import EmailTemplate  # noqa: PLC0415

    from neuromancers_network.inbox.models import DaisieBridgeSubscriber  # noqa: PLC0415
    from neuromancers_network.inbox.services import TRANSACTIONAL_EVENT_TYPES  # noqa: PLC0415

    bridges = getattr(settings, "WAGTAIL_DAISIE_NOTIFICATION_BRIDGES", {})
    count = 0
    for key, config in bridges.items():
        label = str(config.get("label") or key.replace("_", " ").title())
        spec = build_event_spec(
            key,
            label,
            data["events"][key],
            dashboard_url=dashboard_url,
        )

        template = None
        if key == "account_created":
            # Adopt the captured Welcome Email rather than creating a duplicate.
            template = EmailTemplate.objects.filter(
                name__iexact="Welcome Email",
            ).first()
        if template is None:
            template = EmailTemplate.objects.filter(template_key=key).first()
        _ensure_template(
            spec,
            build_body(
                spec,
                components,
                transactional=key in TRANSACTIONAL_EVENT_TYPES,
            ),
            template_key=key,
            force=force,
            theme=theme,
            template=template,
        )

        subscribers = DaisieBridgeSubscriber.objects.filter(event_type=key).order_by(
            "pk",
        )
        subscriber = subscribers.first()
        if subscriber is None:
            DaisieBridgeSubscriber.objects.create(
                event_type=key,
                label=label,
                is_active=True,
            )
        else:
            subscriber.label = label
            subscriber.is_active = True
            subscriber.save(update_fields=["label", "is_active", "updated_at"])
            subscribers.exclude(pk=subscriber.pk).update(is_active=False)
        count += 1
    return count


def _delete_stale_templates() -> None:
    """Remove keyed templates that this seeder no longer owns.

    Templates with a blank ``template_key`` are admin-authored and are kept.
    A template referenced by a campaign is protected; log it and leave it for
    the campaign owner to reconcile instead of failing every startup.
    """
    from django.db.models import Q  # noqa: PLC0415
    from wagtail_daisIE.allauth_emails.catalogue import get_allauth_emails  # noqa: PLC0415
    from wagtail_daisIE.notifications.models import EmailTemplate  # noqa: PLC0415

    expected = {f"allauth:{email.prefix}" for email in get_allauth_emails()}
    expected.update(getattr(settings, "WAGTAIL_DAISIE_NOTIFICATION_BRIDGES", {}))
    stale = EmailTemplate.objects.exclude(
        Q(template_key="") | Q(template_key__isnull=True),
    ).exclude(template_key__in=expected)
    try:
        stale.delete()
    except ProtectedError:
        logger.warning(
            "Leaving stale email templates that are referenced by a campaign: %s",
            sorted(stale.values_list("template_key", flat=True)),
        )


def seed_email_templates(*, force: bool = False) -> dict:
    data = _load_data()
    _validate_content(data)
    theme = _theme()
    dashboard_url = absolute_url("/dashboard/")

    with transaction.atomic():
        components = ensure_components(data.get("components") or {}, force=force)
        allauth = seed_allauth_templates(
            data,
            force=force,
            theme=theme,
            components=components,
        )
        events = seed_event_templates(
            data,
            force=force,
            theme=theme,
            components=components,
            dashboard_url=dashboard_url,
        )
        _delete_stale_templates()

    return {
        "allauth": allauth,
        "events": events,
        "reusables": len(
            (
                components.header,
                components.footer,
                components.transactional_footer,
            ),
        ),
    }


__all__ = [
    "seed_allauth_templates",
    "seed_email_templates",
    "seed_event_templates",
]
