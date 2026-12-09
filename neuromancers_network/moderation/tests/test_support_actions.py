import pytest

from neuromancers_network.inbox.models import NotificationEventLog
from neuromancers_network.moderation.models import SupportMessage
from neuromancers_network.moderation.models import SupportStatus
from neuromancers_network.moderation.models import SupportTicket
from neuromancers_network.moderation.wagtail_hooks import RejectSupportTicketsBulkAction
from neuromancers_network.moderation.wagtail_hooks import (
    ResolveSupportTicketsBulkAction,
)
from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


class TestRejectSupportTickets:
    def test_emits_report_rejected_not_resolved(self):
        reporter = UserFactory()
        ticket = SupportTicket.objects.create(reporter=reporter, message="spam")

        RejectSupportTicketsBulkAction.execute_action([ticket], actor=reporter)

        ticket.refresh_from_db()
        assert ticket.status == "rejected"
        assert NotificationEventLog.objects.filter(
            event_type="report_rejected",
            event_ref=f"supportticket.{ticket.pk}.rejected",
        ).exists()
        assert not NotificationEventLog.objects.filter(
            event_type="report_resolved",
            event_ref=f"supportticket.{ticket.pk}.rejected",
        ).exists()
        log = NotificationEventLog.objects.get(event_type="report_rejected")
        assert "spam" not in str(log.payload)


class TestResolveSupportTickets:
    def test_sets_status_and_stores_reply_without_leaking_body(self):
        reporter = UserFactory()
        staff = UserFactory(is_staff=True)
        ticket = SupportTicket.objects.create(reporter=reporter, message="opening")

        ResolveSupportTicketsBulkAction.execute_action(
            [ticket],
            actor=staff,
            response="SECRET-STAFF-REPLY",
        )

        ticket.refresh_from_db()
        assert ticket.status == SupportStatus.RESOLVED
        assert ticket.resolved_at is not None
        assert ticket.assigned_to == staff

        message = SupportMessage.objects.get(ticket=ticket)
        assert message.body == "SECRET-STAFF-REPLY"
        assert message.is_staff is True

        log = NotificationEventLog.objects.get(event_type="report_resolved")
        assert "SECRET-STAFF-REPLY" not in str(log.payload)
