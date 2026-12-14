"""Integration tests for seeded email templates and reusable components."""

from __future__ import annotations

from copy import deepcopy

import pytest
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from wagtail_daisIE.allauth_emails.catalogue import get_allauth_emails
from wagtail_daisIE.models import DaisyUITheme
from wagtail_daisIE.notifications.context import build_context
from wagtail_daisIE.notifications.models import EmailReusableBlock
from wagtail_daisIE.notifications.models import EmailTemplate

from neuromancers_network.core.seeds.email.components import FOOTER_NAME
from neuromancers_network.core.seeds.email.components import HEADER_NAME
from neuromancers_network.core.seeds.email.components import TRANSACTIONAL_FOOTER_NAME
from neuromancers_network.core.seeds.email.loader import _load_data
from neuromancers_network.core.seeds.email.loader import _validate_content
from neuromancers_network.core.seeds.email.loader import seed_email_templates
from neuromancers_network.core.seeds.themes import seed_themes
from neuromancers_network.inbox.models import DaisieBridgeSubscriber
from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

SAMPLE_PAYLOAD = {
    "dashboard_url": "https://example.com/dashboard/",
    "activate_url": "https://example.com/activate/",
    "password_reset_url": "https://example.com/reset/",
    "signup_url": "https://example.com/signup/",
    "code": "123456",
    "email": "member@example.com",
    "from_email": "old@example.com",
    "to_email": "new@example.com",
    "deleted_email": "old@example.com",
    "provider": "Example",
    "username": "member",
    "meta": {
        "name": "Member",
        "meeting_title": "A supportive session",
        "reason": "A reason",
        "count": 2,
        "deletion_cancel_url": "https://example.com/cancel/",
        "download_url": "https://example.com/export/",
    },
}


@pytest.fixture
def seeded():
    seed_themes()
    seed_email_templates(force=True)


def _expected_keys() -> set[str]:
    allauth = {f"allauth:{email.prefix}" for email in get_allauth_emails()}
    return allauth | set(settings.WAGTAIL_DAISIE_NOTIFICATION_BRIDGES)


def _render_context(user):
    context = build_context(payload=SAMPLE_PAYLOAD, recipient=user)
    context["unsubscribe_url"] = "https://example.com/unsubscribe/"
    return context


def test_seeding_removes_stale_keyed_templates(seeded):
    stale = EmailTemplate.objects.create(name="Retired", template_key="retired_event")
    admin_owned = EmailTemplate.objects.create(name="Admin copy", template_key="")
    admin_unkeyed = EmailTemplate.objects.create(name="Admin unkeyed")

    seed_email_templates(force=True)

    assert not EmailTemplate.objects.filter(pk=stale.pk).exists()
    assert EmailTemplate.objects.filter(pk=admin_owned.pk).exists()
    assert EmailTemplate.objects.filter(pk=admin_unkeyed.pk).exists()


def test_every_seeded_template_uses_reusables_and_renders(seeded):
    theme = DaisyUITheme.objects.get(name="neuromancers")
    templates = EmailTemplate.objects.filter(template_key__in=_expected_keys())
    context = _render_context(UserFactory(email="member@example.com"))

    assert templates.count() == len(_expected_keys())
    assert not templates.exclude(email_theme=theme).exists()
    assert EmailReusableBlock.objects.filter(
        name__in=[HEADER_NAME, FOOTER_NAME, TRANSACTIONAL_FOOTER_NAME],
    ).count() == len({HEADER_NAME, FOOTER_NAME, TRANSACTIONAL_FOOTER_NAME})

    for template in templates:
        types = [block.block_type for block in template.content]
        assert types == ["reusable", "section", "reusable"], template.template_key
        header = template.content[0].value["reusable"]
        footer = template.content[-1].value["reusable"]
        assert header is not None
        assert header.name == HEADER_NAME
        assert footer is not None
        assert footer.name in {
            FOOTER_NAME,
            TRANSACTIONAL_FOOTER_NAME,
        }
        assert "<mjml" in template.get_mjml(context=context)


def test_seeding_is_idempotent(seeded):
    template_state = list(
        EmailTemplate.objects.filter(template_key__in=_expected_keys())
        .order_by("pk")
        .values_list("pk", "template_key"),
    )
    reusable_state = list(
        EmailReusableBlock.objects.filter(
            name__in=[HEADER_NAME, FOOTER_NAME, TRANSACTIONAL_FOOTER_NAME],
        )
        .order_by("pk")
        .values_list("pk", "name"),
    )

    result = seed_email_templates(force=True)

    assert result == {
        "allauth": len(get_allauth_emails()),
        "events": len(settings.WAGTAIL_DAISIE_NOTIFICATION_BRIDGES),
        "reusables": len({HEADER_NAME, FOOTER_NAME, TRANSACTIONAL_FOOTER_NAME}),
    }
    assert (
        list(
            EmailTemplate.objects.filter(template_key__in=_expected_keys())
            .order_by("pk")
            .values_list("pk", "template_key"),
        )
        == template_state
    )
    assert (
        list(
            EmailReusableBlock.objects.filter(
                name__in=[HEADER_NAME, FOOTER_NAME, TRANSACTIONAL_FOOTER_NAME],
            )
            .order_by("pk")
            .values_list("pk", "name"),
        )
        == reusable_state
    )


def test_force_false_preserves_admin_content_and_force_restores(seeded):
    template = EmailTemplate.objects.get(template_key="booking_requested")
    template.content = [
        ("section", {"content": [("text", {"text": "Admin edit"})]}),
    ]
    template.save()

    seed_email_templates(force=False)
    template.refresh_from_db()
    assert [block.block_type for block in template.content] == ["section"]
    assert template.content[0].value["content"][0].value["text"] == "Admin edit"

    seed_email_templates(force=True)
    template.refresh_from_db()
    assert [block.block_type for block in template.content] == [
        "reusable",
        "section",
        "reusable",
    ]


def test_missing_copy_fails_loudly():
    data = deepcopy(_load_data())
    data["events"].pop("booking_requested")

    with pytest.raises(ImproperlyConfigured, match="booking_requested"):
        _validate_content(data)


def test_dynamic_footer_unsubscribe_link_renders(seeded):
    template = EmailTemplate.objects.get(template_key="booking_requested")
    user = UserFactory(email="member@example.com")

    rendered = template.render(
        payload=SAMPLE_PAYLOAD,
        recipient=user,
        extra_context={"unsubscribe_url": "https://example.com/unsubscribe/"},
    )

    assert "Unsubscribe from these emails" in rendered.html
    assert "https://example.com/unsubscribe/" in rendered.html


def test_bridge_subscribers_are_seeded(seeded):
    events = set(settings.WAGTAIL_DAISIE_NOTIFICATION_BRIDGES)

    assert DaisieBridgeSubscriber.objects.filter(
        event_type__in=events,
        is_active=True,
    ).count() == len(events)
