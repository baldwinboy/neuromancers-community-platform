from types import SimpleNamespace

import pytest
from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory
from django.utils import timezone
from django.utils.module_loading import import_string

from neuromancers_network.core import audience
from neuromancers_network.meetings.tests.factories import create_meeting
from neuromancers_network.peers.models import PeerApplication
from neuromancers_network.peers.models import PeerApplicationStatus
from neuromancers_network.peers.tests.factories import make_peer
from neuromancers_network.users.models import StaffState
from neuromancers_network.users.tests.factories import PeerProfileFactory
from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def rf() -> RequestFactory:
    return RequestFactory()


def make_request(rf, user, params=None):
    request = rf.get("/")
    request.user = user
    if params:
        request.daisie_path_params = params
    return request


class TestBasicPredicates:
    def test_anonymous(self, rf):
        request = rf.get("/")
        request.user = AnonymousUser()

        assert audience.is_not_logged_in(request) is True
        assert audience.is_authenticated(request) is False
        assert audience.is_peer(request) is False
        assert audience.is_moderator(request) is False

    def test_authenticated(self, rf, user):
        request = make_request(rf, user)

        assert audience.is_not_logged_in(request) is False
        assert audience.is_authenticated(request) is True

    def test_moderator(self, rf):
        staff = UserFactory(staff_state=StaffState.ACTIVE)

        assert audience.is_moderator(make_request(rf, staff)) is True
        assert audience.is_moderator(make_request(rf, UserFactory())) is False


class TestPeerOwner:
    def test_anonymous(self, rf):
        request = rf.get("/")
        request.user = AnonymousUser()

        assert audience.is_peer_owner(request) is False

    def test_non_peer_viewing_own_profile(self, rf):
        user = UserFactory()
        request = make_request(rf, user, {"username": user.username})

        assert audience.is_peer_owner(request) is False

    def test_peer_viewing_own_profile(self, rf):
        peer = make_peer()
        request = make_request(rf, peer, {"username": peer.username})

        assert audience.is_peer_owner(request) is True

    def test_peer_viewing_other_profile(self, rf):
        peer = make_peer()
        other = UserFactory()
        request = make_request(rf, peer, {"username": other.username})

        assert audience.is_peer_owner(request) is False

    def test_moderator_viewing_other_profile(self, rf):
        staff = UserFactory(staff_state=StaffState.ACTIVE)
        other = UserFactory()
        request = make_request(rf, staff, {"username": other.username})

        assert audience.is_peer_owner(request) is False


class TestOwnProfile:
    def test_own_profile(self, rf, user):
        request = make_request(rf, user, {"username": user.username})

        assert audience.is_own_profile(request) is True
        assert audience.is_own_profile_or_moderator(request) is True

    def test_other_profile(self, rf, user):
        other = UserFactory()
        request = make_request(rf, user, {"username": other.username})

        assert audience.is_own_profile(request) is False

    def test_moderator_sees_any_profile(self, rf):
        staff = UserFactory(staff_state=StaffState.ACTIVE)
        other = UserFactory()
        request = make_request(rf, staff, {"username": other.username})

        assert audience.is_own_profile(request) is False
        assert audience.is_own_profile_or_moderator(request) is True


class TestMeetingPredicates:
    def test_host(self, rf):
        peer = make_peer()
        meeting = create_meeting(peer=peer)
        request = make_request(rf, peer, {"meeting_pk": meeting.pk})

        assert audience.is_meeting_host(request) is True
        assert audience.is_meeting_participant(request) is True

    def test_non_host(self, rf):
        peer = make_peer()
        meeting = create_meeting(peer=peer)
        request = make_request(rf, UserFactory(), {"meeting_pk": meeting.pk})

        assert audience.is_meeting_host(request) is False


class TestTosAcceptance:
    def test_needs_acceptance_when_not_accepted(self, rf):
        request = make_request(rf, UserFactory(accepted_tos=False))

        assert audience.needs_tos_acceptance(request) is True

    def test_no_need_when_already_accepted(self, rf):
        request = make_request(rf, UserFactory(accepted_tos=True))

        assert audience.needs_tos_acceptance(request) is False

    def test_anonymous_does_not_need(self, rf):
        request = rf.get("/")
        request.user = AnonymousUser()

        assert audience.needs_tos_acceptance(request) is False

    def test_queryset_selects_pending_members(self):
        pending = UserFactory(accepted_tos=False)
        UserFactory(accepted_tos=True)

        assert list(audience.needs_tos_acceptance_users()) == [pending]


class TestFormSubmissionPredicates:
    def test_anonymous_has_no_submission(self, rf):
        request = rf.get("/")
        request.user = AnonymousUser()

        assert audience.has_form_submission(request) is False
        assert audience.has_no_form_submission(request) is False

    def test_member_without_application(self, rf):
        request = make_request(rf, UserFactory())

        assert audience.has_form_submission(request) is False
        assert audience.has_no_form_submission(request) is True

    def test_member_with_application(self, rf):
        from neuromancers_network.peers.models import PeerApplication  # noqa: PLC0415

        user = UserFactory()
        PeerApplication.objects.create(user=user)
        request = make_request(rf, user)

        assert audience.has_form_submission(request) is True
        assert audience.has_no_form_submission(request) is False
        assert audience.no_peer_application(request) is False


class TestApplicationStatusAudiences:
    def _apply(self, user, status):
        from neuromancers_network.peers.models import PeerApplication  # noqa: PLC0415

        return PeerApplication.objects.create(user=user, status=status)

    def _pending_application(self, user):
        from neuromancers_network.peers.models import PeerApplicationStatus  # noqa: PLC0415

        return self._apply(user, PeerApplicationStatus.PENDING)

    def test_pending(self, rf):
        from neuromancers_network.peers.models import PeerApplicationStatus  # noqa: PLC0415

        user = UserFactory()
        self._apply(user, PeerApplicationStatus.PENDING)
        request = make_request(rf, user)

        self._assert_only(user, request, audience.peer_application_pending)
        assert list(audience.peer_application_pending_users()) == [user]

    def test_additional_information_needed(self, rf):
        from neuromancers_network.peers.models import PeerApplicationStatus  # noqa: PLC0415

        user = UserFactory()
        self._apply(user, PeerApplicationStatus.ADDITIONAL_INFORMATION_NEEDED)
        request = make_request(rf, user)

        self._assert_only(
            user,
            request,
            audience.peer_application_additional_information_needed,
        )
        assert list(
            audience.peer_application_additional_information_needed_users(),
        ) == [user]

    def test_rejected(self, rf):
        from neuromancers_network.peers.models import PeerApplicationStatus  # noqa: PLC0415

        user = UserFactory()
        self._apply(user, PeerApplicationStatus.REJECTED)
        request = make_request(rf, user)

        self._assert_only(user, request, audience.peer_application_rejected)
        assert list(audience.peer_application_rejected_users()) == [user]

    def test_no_application(self, rf):
        user = UserFactory()
        request = make_request(rf, user)

        assert audience.no_peer_application(request) is True
        assert list(audience.no_peer_application_users()) == [user]

    def test_anonymous_matches_no_status_audience(self, rf):
        request = rf.get("/")
        request.user = AnonymousUser()

        assert audience.peer_application_pending(request) is False
        assert audience.no_peer_application(request) is False

    def test_approved_unacknowledged(self, rf):
        user = UserFactory()
        application = self._pending_application(user)
        application.approve()
        request = make_request(rf, user)

        assert audience.peer_application_approved_unacknowledged(request) is True
        assert list(audience.peer_application_approved_unacknowledged_users()) == [user]

        application.acknowledge()
        request = make_request(rf, user)

        assert audience.peer_application_approved_unacknowledged(request) is False
        assert list(audience.peer_application_approved_unacknowledged_users()) == []

    @staticmethod
    def _assert_only(user, request, matching) -> None:

        others = [
            audience.peer_application_pending,
            audience.peer_application_additional_information_needed,
            audience.peer_application_rejected,
            audience.peer_application_approved_unacknowledged,
        ]
        assert matching(request) is True
        for other in others:
            if other is matching:
                continue
            assert other(request) is False


class TestAudienceDeniedUrl:
    page = SimpleNamespace(slug="care-provider-application")
    other_page = SimpleNamespace(slug="manage-sessions")

    def test_ignores_other_pages(self, rf):
        request = make_request(rf, UserFactory())

        assert audience.audience_denied_url(request, self.other_page) == ""

    def test_anonymous_keeps_the_static_destination(self, rf):
        request = rf.get("/")
        request.user = AnonymousUser()

        assert audience.audience_denied_url(request, self.page) == ""

    def test_non_peer_keeps_the_static_destination(self, rf):
        request = make_request(rf, UserFactory())

        assert audience.audience_denied_url(request, self.page) == ""

    def test_peer_goes_to_the_dashboard(self, rf):
        request = make_request(rf, make_peer())

        assert audience.audience_denied_url(request, self.page) == "/dashboard/"

    def test_revoked_peer_profile_still_goes_to_the_dashboard(self, rf):
        profile = PeerProfileFactory(is_approved=False)
        request = make_request(rf, profile.user)

        assert audience.audience_denied_url(request, self.page) == "/dashboard/"

    def test_approved_application_without_profile_goes_to_the_dashboard(self, rf):
        user = UserFactory()
        PeerApplication.objects.create(
            user=user,
            status=PeerApplicationStatus.APPROVED,
        )
        request = make_request(rf, user)

        assert audience.audience_denied_url(request, self.page) == "/dashboard/"

    def test_setting_resolves_to_the_hook(self):
        hook_path = settings.WAGTAIL_DAISIE_AUDIENCE_DENIED_HOOK

        assert import_string(hook_path) is audience.audience_denied_url


class TestAccountStatePredicates:
    def test_pending_deletion_rules(self, rf):
        from neuromancers_network.moderation.services import request_account_deletion  # noqa: PLC0415

        user = UserFactory()
        request = make_request(rf, user)
        assert audience.is_deleting_account(request) is False
        assert audience.can_delete_account(request) is True

        request_account_deletion(user)
        user.refresh_from_db()
        request = make_request(rf, user)

        assert audience.is_deleting_account(request) is True
        assert audience.can_delete_account(request) is False
        assert audience.can_cancel_account_deletion(request) is True


class TestProviderStatePredicates:
    def test_non_provider_can_apply_but_has_no_provider_profile(self, rf):
        request = make_request(rf, UserFactory())

        assert audience.can_apply_as_peer(request) is True
        assert audience.has_peer_profile(request) is False
        assert audience.is_not_peer(request) is True
        assert audience.can_connect_stripe(request) is False

    def test_approved_provider_without_agreement_can_accept(self, rf):
        peer = make_peer()
        profile = peer.peer_profile
        profile.provider_agreement_accepted_at = None
        profile.save(update_fields=["provider_agreement_accepted_at"])
        request = make_request(rf, peer)

        assert audience.has_peer_profile(request) is True
        assert audience.is_not_peer(request) is False
        assert audience.has_accepted_provider_agreement(request) is False
        assert audience.can_accept_provider_agreement(request) is True
        assert audience.can_start_plan(request) is False

    def test_active_plan_state(self, rf):
        peer = make_peer()
        peer.peer_profile.provider_agreement_accepted_at = timezone.now()
        peer.peer_profile.save(update_fields=["provider_agreement_accepted_at"])
        request = make_request(rf, peer)

        assert audience.has_plan(request) is True
        assert audience.has_active_plan(request) is True
        assert audience.can_start_plan(request) is False
