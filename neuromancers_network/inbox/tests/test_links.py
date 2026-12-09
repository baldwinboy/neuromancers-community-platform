from unittest.mock import patch

import pytest
from wagtail_daisIE.detail_pages.exceptions import DetailPageConfigurationError

from neuromancers_network.inbox.links import DASHBOARD_PATH
from neuromancers_network.inbox.links import MY_BOOKINGS_PATH
from neuromancers_network.inbox.links import MY_REVIEWS_PATH
from neuromancers_network.inbox.links import NOTIFICATIONS_PAGE_PATH
from neuromancers_network.inbox.links import PROVIDER_BOOKINGS_PATH
from neuromancers_network.inbox.links import PROVIDER_REVIEWS_PATH
from neuromancers_network.inbox.links import notification_link
from neuromancers_network.inbox.models import Notification
from neuromancers_network.inbox.tests.factories import make_meeting
from neuromancers_network.inbox.tests.factories import make_peer
from neuromancers_network.inbox.tests.factories import make_request
from neuromancers_network.meetings.models import Meeting
from neuromancers_network.meetings.models import Review
from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

MEETING_URL = "/sessions/test-meeting/"
REVIEW_URL = "/reviews/test-review/"


def _meeting_payload(meeting):
    return {
        "object_type": "meeting",
        "object_id": meeting.pk,
        "meta": {"meeting_id": meeting.pk},
    }


def _review_payload(review):
    return {
        "object_type": "review",
        "object_id": review.pk,
        "meta": {
            "review_id": review.pk,
            "peer_user_id": review.peer_id,
            "reviewer_user_id": review.reviewer_id,
        },
    }


def _review():
    peer = make_peer()
    seeker = UserFactory()
    meeting = make_meeting(peer)
    request = make_request(meeting, seeker)
    return Review.objects.create(
        meeting_request=request,
        reviewer=seeker,
        peer=peer,
        rating=5,
    )


class TestMeetingLinks:
    def test_uses_meeting_absolute_url(self):
        user = UserFactory()
        meeting = make_meeting(make_peer())

        with patch.object(
            Meeting,
            "get_absolute_url",
            return_value=MEETING_URL,
        ):
            url = notification_link(user, "meeting_upcoming", _meeting_payload(meeting))

        assert url == MEETING_URL

    def test_missing_meeting_falls_back(self):
        user = UserFactory()

        assert (
            notification_link(
                user,
                "meeting_upcoming",
                {"object_type": "meeting", "object_id": 999999, "meta": {}},
            )
            == NOTIFICATIONS_PAGE_PATH
        )

    def test_unusable_meeting_url_falls_back(self):
        user = UserFactory()
        meeting = make_meeting(make_peer())

        with patch.object(Meeting, "get_absolute_url", return_value="/"):
            url = notification_link(user, "meeting_upcoming", _meeting_payload(meeting))

        assert url == NOTIFICATIONS_PAGE_PATH

    def test_bulk_meeting_event_falls_back(self):
        user = UserFactory()

        url = notification_link(
            user,
            "meetings_unpublished",
            {"object_type": "meeting", "object_id": None, "meta": {"meeting_ids": [1]}},
        )

        assert url == NOTIFICATIONS_PAGE_PATH


class TestReviewLinks:
    def test_uses_review_absolute_url(self):
        user = UserFactory()
        review = _review()

        with patch.object(Review, "get_absolute_url", return_value=REVIEW_URL):
            url = notification_link(user, "review_created", _review_payload(review))

        assert url == REVIEW_URL

    def test_peer_fallback_uses_provider_reviews(self):
        review = _review()

        with patch.object(Review, "get_absolute_url", return_value="/"):
            url = notification_link(
                review.peer,
                "review_created",
                _review_payload(review),
            )

        assert url == PROVIDER_REVIEWS_PATH

    def test_reviewer_fallback_uses_my_reviews(self):
        review = _review()

        with patch.object(Review, "get_absolute_url", return_value="/"):
            url = notification_link(
                review.reviewer,
                "review_created",
                _review_payload(review),
            )

        assert url == MY_REVIEWS_PATH

    def test_missing_review_uses_member_reviews(self):
        user = UserFactory()

        url = notification_link(
            user,
            "review_created",
            {
                "object_type": "review",
                "object_id": 999999,
                "meta": {"reviewer_user_id": user.pk},
            },
        )

        assert url == MY_REVIEWS_PATH

    def test_detail_page_configuration_error_falls_back(self):
        user = UserFactory()
        review = _review()

        with patch.object(
            Review,
            "get_absolute_url",
            side_effect=DetailPageConfigurationError("bad"),
        ):
            url = notification_link(user, "review_created", _review_payload(review))

        assert url == NOTIFICATIONS_PAGE_PATH


class TestBookingLinks:
    def test_provider_booking_uses_provider_bookings(self):
        user = UserFactory()

        url = notification_link(
            user,
            "booking_approved",
            {
                "object_type": "meetingrequest",
                "object_id": 1,
                "meta": {"peer_user_id": user.pk},
            },
        )

        assert url == PROVIDER_BOOKINGS_PATH

    def test_seeker_booking_uses_my_bookings(self):
        user = UserFactory()
        other = UserFactory()

        url = notification_link(
            user,
            "booking_approved",
            {
                "object_type": "meetingrequest",
                "object_id": 1,
                "meta": {"peer_user_id": other.pk},
            },
        )

        assert url == MY_BOOKINGS_PATH

    def test_refund_uses_provider_bookings_for_provider(self):
        user = UserFactory()

        url = notification_link(
            user,
            "refund_requested",
            {
                "object_type": "refundrequest",
                "object_id": 1,
                "meta": {"peer_user_id": user.pk},
            },
        )

        assert url == PROVIDER_BOOKINGS_PATH


class TestFallbackLinks:
    def test_account_event_uses_dashboard(self):
        user = UserFactory()

        assert (
            notification_link(user, "account_deleted", {"meta": {}}) == DASHBOARD_PATH
        )

    def test_unknown_event_uses_notifications_page(self):
        user = UserFactory()

        assert (
            notification_link(user, "peer_approved", {"meta": {}})
            == NOTIFICATIONS_PAGE_PATH
        )


class TestNotificationUrl:
    def test_stored_link_wins(self):
        notification = Notification(
            recipient=UserFactory(),
            event_type="review_created",
            link_url=MY_BOOKINGS_PATH,
        )

        assert notification.url == MY_BOOKINGS_PATH

    def test_empty_link_uses_notifications_page(self):
        notification = Notification(
            recipient=UserFactory(),
            event_type="review_created",
        )

        assert notification.url == NOTIFICATIONS_PAGE_PATH
