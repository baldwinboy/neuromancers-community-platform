from __future__ import annotations

import pytest
from allauth.account.models import EmailAddress
from django.contrib.auth import get_user_model
from django.test import override_settings

from neuromancers_network.core.demo_data import DEMO_TITLE_PREFIX
from neuromancers_network.core.demo_data import DemoDataError
from neuromancers_network.core.demo_data import cleanup_demo_data
from neuromancers_network.core.demo_data import demo_data_status
from neuromancers_network.core.demo_data import seed_demo_data
from neuromancers_network.core.demo_data import validate_test_stripe_keys
from neuromancers_network.core.models import HomePage
from neuromancers_network.core.models import StandardPage
from neuromancers_network.core.models import StripeSettings
from neuromancers_network.core.models.pages import MeetingGeneratedPagesIndexPage
from neuromancers_network.core.models.pages import MeetingIndexPage
from neuromancers_network.meetings.models import Booking
from neuromancers_network.meetings.models import Meeting
from neuromancers_network.peers.models import PeerSubscription
from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

User = get_user_model()
DEMO_PASSWORD = "demo-pass-123"  # noqa: S105


def _configure_test_stripe():
    config = StripeSettings.load()
    config.publishable_key = "pk_test_demo"
    config.secret_key = "sk_test_demo"  # noqa: S105
    config.save()


def _home():
    home = HomePage.objects.first()
    assert home is not None
    return home


def test_validate_test_stripe_keys_rejects_live_keys():
    _configure_test_stripe()
    config = StripeSettings.load()
    config.secret_key = "sk_live_nope"  # noqa: S105
    config.save()

    with pytest.raises(DemoDataError, match="live"):
        validate_test_stripe_keys()


def test_seed_and_cleanup_demo_data():
    user_count = 4
    peer_count = 2
    meeting_count = 3
    review_count = 1

    _configure_test_stripe()
    real_user = UserFactory(username="real-user", email="real@example.com")

    result = seed_demo_data(
        email_base="example@mail.com",
        password=DEMO_PASSWORD,
        include_paused_peer=True,
    )

    assert result["users"] == user_count
    assert result["peers"] == peer_count
    assert result["seekers"] == peer_count
    assert result["meetings"] == meeting_count
    assert result["bookings"] == meeting_count
    assert result["reviews"] == review_count
    assert result["refunds"] == review_count

    peer = User.objects.get(username="demo-peer-01")
    assert peer.email == "example+demo-peer-01@mail.com"
    assert peer.check_password("demo-pass-123")
    address = EmailAddress.objects.get(user=peer)
    assert address.verified is True
    assert address.primary is True

    status = demo_data_status(email_base="example@mail.com")
    assert status["users"] == user_count
    assert "example@mail.com" in status["email_bases"]

    cleanup_demo_data(email_base="example@mail.com")

    assert not User.objects.filter(username__startswith="demo-").exists()
    assert User.objects.filter(pk=real_user.pk).exists()
    assert demo_data_status()["users"] == 0


def test_seed_refuses_a_different_base_while_demo_users_exist():
    _configure_test_stripe()
    _home()
    seed_demo_data(
        email_base="example@mail.com",
        password=DEMO_PASSWORD,
    )

    with pytest.raises(DemoDataError, match="different base"):
        seed_demo_data(
            email_base="other@mail.com",
            password=DEMO_PASSWORD,
        )


def test_seed_tolerates_an_existing_meetings_page():
    user_count = 4

    _configure_test_stripe()
    home = _home()
    MeetingIndexPage.objects.all().delete()
    home.add_child(instance=StandardPage(title="Meetings", slug="meetings"))

    result = seed_demo_data(
        email_base="example@mail.com",
        password=DEMO_PASSWORD,
    )

    assert result["users"] == user_count
    assert StandardPage.objects.filter(slug="meetings").exists()
    assert MeetingIndexPage.objects.child_of(home).exists()
    assert MeetingGeneratedPagesIndexPage.objects.child_of(
        MeetingIndexPage.objects.get(),
    ).exists()


@override_settings(DEMO_DATA_ENABLED=False)
def test_disabled_flag_blocks_seed():
    _configure_test_stripe()

    with pytest.raises(DemoDataError, match="disabled"):
        seed_demo_data(
            email_base="example@mail.com",
            password=DEMO_PASSWORD,
        )


def test_seed_uses_custom_counts():
    expected_users = 4
    expected_peers = 3
    expected_seekers = 1
    expected_meetings = 15
    expected_bookings = 15
    expected_requests = 15
    expected_reviews = 3
    expected_refunds = 3

    _configure_test_stripe()

    result = seed_demo_data(
        email_base="example@mail.com",
        password=DEMO_PASSWORD,
        include_paused_peer=False,
        peer_count=3,
        seeker_count=1,
        meetings_per_peer=5,
    )

    assert result["users"] == expected_users
    assert result["peers"] == expected_peers
    assert result["seekers"] == expected_seekers
    assert result["meetings"] == expected_meetings
    assert result["bookings"] == expected_bookings
    assert result["requests"] == expected_requests
    assert result["reviews"] == expected_reviews
    assert result["refunds"] == expected_refunds
    assert Booking.objects.filter(
        stripe_checkout_session_id="cs_demo_extra_demo-peer-01_1",
    ).exists()
    assert Booking.objects.filter(
        stripe_checkout_session_id="cs_demo_extra_demo-peer-01_2",
    ).exists()


@pytest.mark.parametrize(
    (
        "meetings_per_peer",
        "expected_meetings",
        "expected_bookings",
        "expected_requests",
        "expects_approval",
    ),
    [
        (0, 0, 0, 0, False),
        (1, 1, 1, 1, False),
        (2, 2, 1, 1, False),
    ],
)
def test_seed_with_meeting_tiers(
    meetings_per_peer,
    expected_meetings,
    expected_bookings,
    expected_requests,
    expects_approval,
):
    expected_users = 3

    _configure_test_stripe()

    result = seed_demo_data(
        email_base="example@mail.com",
        password=DEMO_PASSWORD,
        include_paused_peer=False,
        peer_count=1,
        seeker_count=2,
        meetings_per_peer=meetings_per_peer,
    )

    assert result["users"] == expected_users
    assert result["meetings"] == expected_meetings
    assert result["bookings"] == expected_bookings
    assert result["requests"] == expected_requests
    assert result["refunds"] == 0
    approval_exists = Meeting.objects.filter(
        peer__username="demo-peer-01",
        title__startswith=f"{DEMO_TITLE_PREFIX}Approval",
    ).exists()
    assert approval_exists is expects_approval


def test_seed_with_zero_seekers_creates_meetings_only():
    expected_users = 1
    expected_meetings = 5

    _configure_test_stripe()

    result = seed_demo_data(
        email_base="example@mail.com",
        password=DEMO_PASSWORD,
        include_paused_peer=False,
        peer_count=1,
        seeker_count=0,
        meetings_per_peer=5,
    )

    assert result["users"] == expected_users
    assert result["peers"] == 1
    assert result["seekers"] == 0
    assert result["meetings"] == expected_meetings
    assert result["bookings"] == 0
    assert result["requests"] == 0
    assert result["reviews"] == 0
    assert result["refunds"] == 0


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("peer_count", -1),
        ("peer_count", 1000),
        ("seeker_count", -1),
        ("seeker_count", 1000),
        ("meetings_per_peer", -1),
        ("meetings_per_peer", 1000),
    ],
)
def test_seed_rejects_out_of_range_counts(field, value):
    with pytest.raises(DemoDataError, match=field):
        seed_demo_data(
            email_base="example@mail.com",
            password=DEMO_PASSWORD,
            **{field: value},
        )


def test_seed_with_one_peer_pauses_that_peer():
    expected_users = 3
    expected_seekers = 2

    _configure_test_stripe()

    result = seed_demo_data(
        email_base="example@mail.com",
        password=DEMO_PASSWORD,
        include_paused_peer=True,
        peer_count=1,
        seeker_count=expected_seekers,
        meetings_per_peer=3,
    )

    assert result["users"] == expected_users
    assert result["peers"] == 1
    assert result["seekers"] == expected_seekers
    assert result["meetings"] == 0
    subscription = PeerSubscription.objects.get(
        payment_profile__user__username="demo-peer-01",
    )
    assert subscription.paused_at is not None


def test_seed_is_idempotent_with_extras():
    keys = (
        "users",
        "peers",
        "seekers",
        "meetings",
        "bookings",
        "requests",
        "reviews",
        "refunds",
    )
    kwargs = {
        "email_base": "example@mail.com",
        "password": DEMO_PASSWORD,
        "include_paused_peer": False,
        "peer_count": 1,
        "seeker_count": 1,
        "meetings_per_peer": 4,
    }

    _configure_test_stripe()

    first = seed_demo_data(**kwargs)
    second = seed_demo_data(**kwargs)

    assert {key: second[key] for key in keys} == {key: first[key] for key in keys}
    extra_booking_count = Booking.objects.filter(
        stripe_checkout_session_id="cs_demo_extra_demo-peer-01_1",
    ).count()
    assert extra_booking_count == 1
