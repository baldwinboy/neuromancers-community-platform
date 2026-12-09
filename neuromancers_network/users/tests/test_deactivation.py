from datetime import timedelta

import pytest
from allauth.usersessions.models import UserSession
from django.contrib.auth import SESSION_KEY
from django.contrib.sessions.backends.db import SessionStore as DBSessionStore
from django.contrib.sessions.models import Session
from django.core.exceptions import PermissionDenied
from django.test import RequestFactory
from django.utils import timezone
from djstripe.enums import SubscriptionStatus

from neuromancers_network.core.models import AccountAuditLog
from neuromancers_network.core.models import CalendarConnection
from neuromancers_network.core.models import CalendarFeedToken
from neuromancers_network.inbox.models import NotificationEventLog
from neuromancers_network.meetings.models import MeetingStatus
from neuromancers_network.meetings.tests.factories import create_meeting
from neuromancers_network.moderation.models import DeletionStatus
from neuromancers_network.moderation.services import purge_due_accounts
from neuromancers_network.moderation.services import request_account_deletion
from neuromancers_network.peers.services import is_eligible_peer
from neuromancers_network.users.actions import account_deactivate
from neuromancers_network.users.actions import account_reactivate
from neuromancers_network.users.services import deactivate_account
from neuromancers_network.users.services import reactivate_account
from neuromancers_network.users.tests.factories import PaymentProfileFactory
from neuromancers_network.users.tests.factories import PeerProfileFactory
from neuromancers_network.users.tests.factories import PeerSubscriptionFactory
from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def make_eligible_peer():
    user = UserFactory()
    PeerProfileFactory(user=user, is_approved=True)
    profile = PaymentProfileFactory(user=user, kyc_completed=True)
    PeerSubscriptionFactory(
        payment_profile=profile,
        subscription__status=SubscriptionStatus.active,
    )
    return user


def _request(user, session_key=None):
    request = RequestFactory().post("/")
    request.session = DBSessionStore(session_key)
    request.user = user
    return request


def _make_session(user) -> str:
    store = DBSessionStore()
    store[SESSION_KEY] = str(user.pk)
    store.create()
    return store.session_key


def _make_tracked_session(user) -> str:
    key = _make_session(user)
    UserSession.objects.create(
        user=user,
        session_key=key,
        ip="127.0.0.1",
        user_agent="pytest",
    )
    return key


class TestDeactivateAccount:
    def test_sets_flags_and_withdraws_content(self):
        peer = make_eligible_peer()
        meeting = create_meeting(peer, status=MeetingStatus.PUBLISHED)
        CalendarFeedToken.objects.create(user=peer)

        deactivate_account(peer, reason="taking a break")

        peer.refresh_from_db()
        meeting.refresh_from_db()
        assert peer.is_active is False
        assert peer.deactivated_at is not None
        assert peer.deactivation_reason == "taking a break"
        assert meeting.status == MeetingStatus.DRAFT
        assert peer.calendar_feed_token.is_active is False

    def test_deactivation_deletes_calendar_connections(self):
        peer = make_eligible_peer()
        CalendarConnection.objects.create(user=peer, provider="google")

        deactivate_account(peer)

        assert not CalendarConnection.objects.filter(user=peer).exists()

    def test_emits_event_and_audit(self):
        peer = make_eligible_peer()

        deactivate_account(peer)

        assert NotificationEventLog.objects.filter(
            event_type="account_deactivated",
        ).exists()
        assert AccountAuditLog.objects.filter(action="account.deactivate").exists()

    def test_is_idempotent(self):
        peer = make_eligible_peer()

        deactivate_account(peer)
        stamp = peer.deactivated_at
        deactivate_account(peer)

        peer.refresh_from_db()
        assert peer.deactivated_at == stamp

    def test_deactivated_peer_is_not_eligible(self):
        peer = make_eligible_peer()
        assert is_eligible_peer(peer) is True

        deactivate_account(peer)
        peer.refresh_from_db()

        assert is_eligible_peer(peer) is False


class TestDeactivateAccountRevokesSessions:
    def test_ends_tracked_and_untracked_target_sessions(self):
        peer = UserFactory()
        tracked = _make_tracked_session(peer)
        untracked = _make_session(peer)

        deactivate_account(peer)

        assert not UserSession.objects.filter(user=peer).exists()
        assert not Session.objects.filter(
            session_key__in=[tracked, untracked],
        ).exists()

    def test_self_deactivation_logs_out_current_request(self):
        user = UserFactory()
        current = _make_tracked_session(user)
        other = _make_session(user)
        request = _request(user, current)

        deactivate_account(user, actor=user, request=request)

        assert not request.user.is_authenticated
        assert not UserSession.objects.filter(user=user).exists()
        assert not Session.objects.filter(
            session_key__in=[current, other],
        ).exists()

    def test_moderator_deactivation_preserves_actor_session(self):
        moderator = UserFactory(is_superuser=True)
        member = UserFactory()
        member_tracked = _make_tracked_session(member)
        member_untracked = _make_session(member)
        moderator_key = _make_tracked_session(moderator)
        request = _request(moderator, moderator_key)

        deactivate_account(member, actor=moderator, request=request)

        assert not UserSession.objects.filter(user=member).exists()
        assert not Session.objects.filter(
            session_key__in=[member_tracked, member_untracked],
        ).exists()
        assert UserSession.objects.filter(session_key=moderator_key).exists()
        assert Session.objects.filter(session_key=moderator_key).exists()
        assert request.user.is_authenticated
        assert request.user.pk == moderator.pk

    def test_request_account_deletion_revokes_sessions(self):
        user = UserFactory()
        tracked = _make_tracked_session(user)
        untracked = _make_session(user)

        request_account_deletion(user)

        assert not UserSession.objects.filter(user=user).exists()
        assert not Session.objects.filter(
            session_key__in=[tracked, untracked],
        ).exists()

    def test_repeat_deactivation_repairs_lingering_sessions(self):
        user = UserFactory()
        deactivate_account(user)
        lingering = _make_session(user)

        deactivate_account(user)

        assert not Session.objects.filter(session_key=lingering).exists()


class TestReactivateAccount:
    def test_restores_access_and_token(self):
        peer = make_eligible_peer()
        token = CalendarFeedToken.objects.create(user=peer)
        deactivate_account(peer, reason="break")

        reactivate_account(peer)

        peer.refresh_from_db()
        token.refresh_from_db()
        assert peer.is_active is True
        assert peer.deactivated_at is None
        assert peer.deactivation_reason == ""
        assert token.is_active is True
        assert NotificationEventLog.objects.filter(
            event_type="account_reactivated",
        ).exists()

    def test_does_not_republish_meetings(self):
        peer = make_eligible_peer()
        meeting = create_meeting(peer, status=MeetingStatus.PUBLISHED)
        deactivate_account(peer)

        reactivate_account(peer)

        meeting.refresh_from_db()
        assert meeting.status == MeetingStatus.DRAFT


class TestLifecycleActions:
    def test_self_deactivation(self):
        user = UserFactory()

        account_deactivate(_request(user), {"reason": "done"})

        user.refresh_from_db()
        assert user.is_active is False

    def test_non_moderator_cannot_target_other(self):
        actor = UserFactory()
        other = UserFactory()

        with pytest.raises(PermissionDenied):
            account_deactivate(_request(actor), {"user": other.pk})

        other.refresh_from_db()
        assert other.is_active is True

    def test_moderator_can_target_other_and_reactivate(self):
        actor = UserFactory(is_superuser=True)
        other = UserFactory()

        account_deactivate(_request(actor), {"user": other.pk})
        other.refresh_from_db()
        assert other.is_active is False

        account_reactivate(_request(actor), {"user": other.pk})
        other.refresh_from_db()
        assert other.is_active is True


class TestReactivationPreventsPurge:
    def test_reactivate_cancels_pending_deletion(self):
        user = UserFactory()
        request_account_deletion(user)

        reactivate_account(user)

        user.refresh_from_db()
        assert user.is_active is True
        assert user.deletion_request.status == DeletionStatus.CANCELLED

    def test_purge_due_skips_reactivated_account(self):
        user = UserFactory()
        request_account_deletion(user)
        reactivate_account(user)

        purged = purge_due_accounts(now=timezone.now() + timedelta(days=365))

        user.refresh_from_db()
        assert purged == 0
        assert not user.username.startswith("deleted-")

    def test_purge_due_cancels_stale_active_request(self):
        user = UserFactory()
        deletion = request_account_deletion(user)
        user.is_active = True
        user.save(update_fields=["is_active"])

        purged = purge_due_accounts(now=timezone.now() + timedelta(days=365))

        deletion.refresh_from_db()
        assert purged == 0
        assert deletion.status == DeletionStatus.CANCELLED
