import pytest
from django.contrib.messages import get_messages
from django.contrib.messages.middleware import MessageMiddleware
from django.contrib.sessions.middleware import SessionMiddleware
from django.test import RequestFactory

from neuromancers_network.core.actions import calendar_revoke_token
from neuromancers_network.core.actions import calendar_rotate_token
from neuromancers_network.core.models import AccountAuditLog
from neuromancers_network.core.models import CalendarFeedToken
from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

EXPECTED_REVOKE_AUDIT_ROWS = 2


def _request(user):
    request = RequestFactory().post("/")
    SessionMiddleware(lambda r: None).process_request(request)
    MessageMiddleware(lambda r: None).process_request(request)
    request.user = user
    return request


class TestCalendarTokenActions:
    def test_revoke_deactivates(self):
        user = UserFactory()
        token = CalendarFeedToken.objects.create(user=user)

        calendar_revoke_token(_request(user), {})

        token.refresh_from_db()
        assert token.is_active is False

    def test_revoke_is_idempotent_and_audited(self):
        user = UserFactory()
        token = CalendarFeedToken.objects.create(user=user, is_active=False)

        calendar_revoke_token(_request(user), {})
        calendar_revoke_token(_request(user), {})

        token.refresh_from_db()
        assert token.is_active is False
        assert (
            AccountAuditLog.objects.filter(
                action="calendar.feed.revoke",
                user=user,
            ).count()
            == EXPECTED_REVOKE_AUDIT_ROWS
        )

    def test_revoke_without_token_does_not_raise(self):
        user = UserFactory()

        calendar_revoke_token(_request(user), {})

        assert AccountAuditLog.objects.filter(
            action="calendar.feed.revoke",
            user=user,
        ).exists()

    def test_rotate_replaces_token_and_audits(self):
        user = UserFactory()
        token = CalendarFeedToken.objects.create(user=user)
        previous = token.token
        request = _request(user)

        calendar_rotate_token(request, {})

        token.refresh_from_db()
        assert token.token != previous
        assert token.is_active is True
        assert AccountAuditLog.objects.filter(
            action="calendar.feed.rotate",
            user=user,
        ).exists()
        assert any("rotated" in str(message) for message in get_messages(request))

    def test_rotate_creates_token_when_missing(self):
        user = UserFactory()

        calendar_rotate_token(_request(user), {})

        token = CalendarFeedToken.objects.get(user=user)
        assert token.is_active is True

    def test_audit_rows_do_not_contain_token_value(self):
        user = UserFactory()
        token = CalendarFeedToken.objects.create(user=user)
        value = str(token.token)

        calendar_rotate_token(_request(user), {})

        rows = AccountAuditLog.objects.filter(action="calendar.feed.rotate")
        assert rows.exists()
        assert all(value not in str(row.changes) for row in rows)
