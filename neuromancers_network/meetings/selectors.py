"""Query helpers for daisIE context models and feeds."""

from __future__ import annotations

from django.db.models import Q

from neuromancers_network.meetings.models import Booking
from neuromancers_network.meetings.models import BookingStatus
from neuromancers_network.meetings.models import Meeting
from neuromancers_network.meetings.models import MeetingRequest
from neuromancers_network.meetings.models import MeetingRequestStatus
from neuromancers_network.meetings.models import MeetingStatus
from neuromancers_network.meetings.models import RefundRequest
from neuromancers_network.meetings.models import Review
from neuromancers_network.meetings.models import ReviewStatus
from neuromancers_network.meetings.search import search_meetings
from neuromancers_network.moderation.visibility import exclude_hidden
from neuromancers_network.moderation.visibility import hidden_user_ids
from neuromancers_network.peers.services import eligible_peer_q


def editable_meetings(request=None, page=None):
    """Meetings the signed-in member may edit through the edit form."""
    user = getattr(request, "user", None)
    if user is None or not getattr(user, "is_authenticated", False):
        return Meeting.objects.none()
    queryset = Meeting.objects.all()
    if not (getattr(user, "is_moderator", False) or getattr(user, "is_staff", False)):
        queryset = queryset.filter(peer=user)
    return queryset.select_related("peer").prefetch_related(  # type: ignore[misc]
        "languages",
        "countries",
        "tags",
    )


def _page_peer_user(page):
    """Return the peer user when *page* is a care-provider detail page."""
    if page is None or getattr(page, "detail_key", "") != "peer_profile":
        return None
    source = getattr(page, "source", None)
    return getattr(source, "user", None) or getattr(source, "user_id", None)


def published_meetings(request=None, page=None):
    """Published meetings from eligible peers, scoped to a peer detail page."""
    queryset = search_meetings().filter(eligible_peer_q(prefix="peer__"))
    queryset = queryset.select_related("peer").prefetch_related(  # type: ignore[misc]
        "languages",
        "countries",
        "tags",
    )
    peer_user = _page_peer_user(page)
    if peer_user is not None:
        queryset = queryset.filter(peer=peer_user)
    return exclude_hidden(queryset, getattr(request, "user", None), owner_field="peer")


def my_meetings(request=None, page=None):
    """The signed-in peer's own meetings (any status)."""
    from neuromancers_network.meetings.models import Meeting  # noqa: PLC0415

    user = getattr(request, "user", None)
    if user is None or not getattr(user, "is_authenticated", False):
        return Meeting.objects.none()
    return (
        Meeting.objects.filter(peer=user)
        .select_related("peer")
        .prefetch_related("languages", "countries", "tags")  # type: ignore[misc]
    )


def bookmarked_meetings(request=None, page=None):
    """Meetings bookmarked by the authenticated user."""
    user = _viewer(request)
    if user is None:
        return Meeting.objects.none()
    queryset = (
        Meeting.objects.filter(
            bookmarks__user=user,
            status=MeetingStatus.PUBLISHED,
        )
        .select_related("peer")
        .prefetch_related("languages", "countries", "tags")  # type: ignore[misc]
        .filter(eligible_peer_q(prefix="peer__"))
        .distinct()
    )
    return exclude_hidden(queryset, user, owner_field="peer")


def published_reviews(request=None, page=None):
    """Published reviews from eligible peers, minus block-hidden parties."""
    queryset = (
        Review.objects.filter(status=ReviewStatus.PUBLISHED)
        .filter(eligible_peer_q(prefix="peer__"))
        .select_related("peer", "reviewer")
    )
    peer_user = _page_peer_user(page)
    if peer_user is not None:
        queryset = queryset.filter(peer=peer_user)
    viewer = getattr(request, "user", None)
    hidden = hidden_user_ids(viewer)
    if hidden:
        queryset = queryset.exclude(peer__in=hidden).exclude(reviewer__in=hidden)
    return queryset


def _viewer(request):
    user = getattr(request, "user", None)
    if user is None or not getattr(user, "is_authenticated", False):
        return None
    return user


def _apply_common_filters(
    queryset,
    *,
    status=None,
    created_after=None,
    created_before=None,
):
    if status is not None:
        queryset = queryset.filter(status=status)
    if created_after is not None:
        queryset = queryset.filter(created_at__gte=created_after)
    if created_before is not None:
        queryset = queryset.filter(created_at__lte=created_before)
    return queryset


def viewable_bookings(  # noqa: PLR0913
    request=None,
    page=None,
    *,
    status=None,
    created_after=None,
    created_before=None,
    session_after=None,
    session_before=None,
):
    """Bookings where the authenticated user is the seeker or the host."""
    user = _viewer(request)
    if user is None:
        return Booking.objects.none()
    queryset = (
        Booking.objects.filter(
            Q(support_seeker=user) | Q(meeting__peer=user),
        )
        .select_related("meeting", "meeting__peer", "support_seeker")
        .order_by("-created_at")
    )
    queryset = _apply_common_filters(
        queryset,
        status=status,
        created_after=created_after,
        created_before=created_before,
    )
    if session_after is not None:
        queryset = queryset.filter(
            sessions__requested_start_time__gte=session_after,
        )
    if session_before is not None:
        queryset = queryset.filter(
            sessions__requested_start_time__lte=session_before,
        )
    return queryset.distinct()


def host_bookings(
    request=None,
    page=None,
    *,
    status=None,
    created_after=None,
    created_before=None,
):
    """Bookings purchased against the signed-in peer's meetings."""
    user = _viewer(request)
    if user is None:
        return Booking.objects.none()
    queryset = (
        Booking.objects.filter(meeting__peer=user)
        .select_related("meeting", "meeting__peer", "support_seeker")
        .order_by("-created_at")
    )
    return _apply_common_filters(
        queryset,
        status=status,
        created_after=created_after,
        created_before=created_before,
    )


def booking_for_viewer(request, pk):
    """Return *pk*'s booking when the viewer is a participant, else ``None``."""
    if pk in (None, ""):
        return None
    return viewable_bookings(request).filter(pk=pk).first()


def viewable_refunds(  # noqa: PLR0913
    request=None,
    page=None,
    *,
    status=None,
    created_after=None,
    created_before=None,
    session_after=None,
    session_before=None,
):
    """Refund requests where the authenticated user is the seeker or the host."""
    user = _viewer(request)
    if user is None:
        return RefundRequest.objects.none()
    queryset = (
        RefundRequest.objects.filter(
            Q(meeting_request__support_seeker=user)
            | Q(meeting_request__meeting__peer=user),
        )
        .select_related(
            "meeting_request__meeting",
            "meeting_request__support_seeker",
        )
        .order_by("-created_at")
    )
    queryset = _apply_common_filters(
        queryset,
        status=status,
        created_after=created_after,
        created_before=created_before,
    )
    if session_after is not None:
        queryset = queryset.filter(
            meeting_request__requested_start_time__gte=session_after,
        )
    if session_before is not None:
        queryset = queryset.filter(
            meeting_request__requested_start_time__lte=session_before,
        )
    return queryset.distinct()


def refund_for_viewer(request, pk):
    """Return *pk*'s refund request when the viewer participates, else ``None``."""
    if pk in (None, ""):
        return None
    return viewable_refunds(request).filter(pk=pk).first()


def user_requests(request=None, page=None, *, status=None, **filters):
    """Meeting requests raised by the signed-in seeker."""
    user = _viewer(request)
    if user is None:
        return MeetingRequest.objects.none()
    queryset = (
        MeetingRequest.objects.filter(support_seeker=user)
        .select_related("meeting", "meeting__peer")
        .order_by("-created_at")
    )
    return _apply_common_filters(queryset, status=status, **filters)


def user_refunds(request=None, page=None, *, status=None, **filters):
    """Refund requests raised by the signed-in seeker."""
    user = _viewer(request)
    if user is None:
        return RefundRequest.objects.none()
    queryset = (
        RefundRequest.objects.filter(meeting_request__support_seeker=user)
        .select_related("meeting_request__meeting")
        .order_by("-created_at")
    )
    return _apply_common_filters(queryset, status=status, **filters)


def bookings_for_context(request=None, page=None):
    """Booking context binding (participant-scoped)."""
    return viewable_bookings(request=request, page=page)


def refunds_for_context(request=None, page=None):
    """Refund-request context binding (participant-scoped)."""
    return viewable_refunds(request=request, page=page)


def meeting_requests_for_context(request=None, page=None):
    """Meeting-request context binding (seeker or host)."""
    user = _viewer(request)
    if user is None:
        return MeetingRequest.objects.none()
    return (
        MeetingRequest.objects.filter(
            Q(support_seeker=user) | Q(meeting__peer=user),
        )
        .select_related("meeting", "meeting__peer", "support_seeker")
        .order_by("-created_at")
    )


def user_bookings(request=None, page=None):
    """Bookings belonging to the authenticated user."""
    user = _viewer(request)
    if user is None:
        return Booking.objects.none()
    return (
        Booking.objects.filter(support_seeker=user)
        .select_related("meeting", "meeting__peer")
        .order_by("-created_at")
    )


def unpaid_booking_queryset(user):
    """Return the pending bookings owned by *user*, or an empty queryset."""
    if user is None or not getattr(user, "is_authenticated", False):
        return Booking.objects.none()
    return (
        Booking.objects.filter(
            support_seeker=user,
            status=BookingStatus.PENDING,
        )
        .filter(
            Q(sessions__isnull=True)
            | Q(
                sessions__status__in=[
                    MeetingRequestStatus.APPROVED,
                    MeetingRequestStatus.PENDING_PAYMENT,
                ],
            ),
        )
        .select_related("meeting", "meeting__peer")
        .distinct()
    )


def unpaid_bookings(request=None, page=None):
    """The authenticated user's unpaid bookings (the cart feed)."""
    return unpaid_booking_queryset(getattr(request, "user", None))


def unpaid_booking_currency_choices(request=None, page=None):
    """Return the currencies present in the member's unpaid bookings."""
    user = getattr(request, "user", None)
    currencies = (
        unpaid_booking_queryset(user)
        .values_list("meeting__currency", flat=True)
        .distinct()
        .order_by("meeting__currency")
    )
    return [(currency, currency) for currency in currencies if currency]


def host_requests(request=None, page=None):
    """Booking requests made against the signed-in peer's meetings."""
    from neuromancers_network.meetings.models import MeetingRequest  # noqa: PLC0415

    user = getattr(request, "user", None)
    if user is None or not getattr(user, "is_authenticated", False):
        return MeetingRequest.objects.none()
    return (
        MeetingRequest.objects.filter(meeting__peer=user)
        .select_related("meeting", "support_seeker")
        .order_by("-created_at")
    )


def host_refunds(request=None, page=None):
    """Refund requests raised against the signed-in peer's meetings."""
    from neuromancers_network.meetings.models import RefundRequest  # noqa: PLC0415

    user = getattr(request, "user", None)
    if user is None or not getattr(user, "is_authenticated", False):
        return RefundRequest.objects.none()
    return (
        RefundRequest.objects.filter(meeting_request__meeting__peer=user)
        .select_related("meeting_request__meeting", "meeting_request__support_seeker")
        .order_by("-created_at")
    )


def peer_reviews(request=None, page=None, *, status=None):
    """Reviews received by the signed-in peer, newest first."""
    user = _viewer(request)
    if user is None:
        return Review.objects.none()
    queryset = (
        Review.objects.filter(peer=user)
        .select_related("reviewer", "meeting_request__meeting")
        .order_by("-created_at")
    )
    if status is not None:
        queryset = queryset.filter(status=status)
    return queryset


def my_reviews(request=None, page=None):
    return peer_reviews(request=request, page=page)


def my_authored_reviews(request=None, page=None, *, status=None):
    """Reviews written by the authenticated user."""
    user = _viewer(request)
    if user is None:
        return Review.objects.none()
    queryset = (
        Review.objects.filter(reviewer=user)
        .select_related("peer", "meeting_request__meeting")
        .order_by("-created_at")
    )
    if status is not None:
        queryset = queryset.filter(status=status)
    return queryset


def my_pending_reviews(request=None, page=None):
    return peer_reviews(
        request=request,
        page=page,
        status=ReviewStatus.PENDING_APPROVAL,
    )


def my_published_reviews(request=None, page=None):
    return peer_reviews(request=request, page=page, status=ReviewStatus.PUBLISHED)


def my_hidden_reviews(request=None, page=None):
    return peer_reviews(request=request, page=page, status=ReviewStatus.HIDDEN)


def review_stats(peer_user, *, viewer=None):
    """Public review/session aggregates for *peer_user*, honouring preferences."""
    from django.core.cache import cache  # noqa: PLC0415

    viewer_id = getattr(viewer, "pk", None)
    peer_pk = getattr(peer_user, "pk", peer_user)
    cache_key = f"meetings.review_stats:{peer_pk}:{viewer_id or 'anon'}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    from django.db.models import Avg  # noqa: PLC0415
    from django.db.models import Count  # noqa: PLC0415

    from neuromancers_network.peers.models import PeerProfile  # noqa: PLC0415

    reviews = Review.objects.filter(
        peer=peer_user,
        status=ReviewStatus.PUBLISHED,
    )
    reviews = exclude_hidden(reviews, viewer, owner_field="reviewer")
    aggregate = reviews.aggregate(rating=Avg("rating"), count=Count("id"))
    profile = PeerProfile.objects.filter(user=peer_user).first()

    rating = aggregate["rating"]
    if profile is not None and not profile.show_review_rating:
        rating = None
    rating_count = aggregate["count"]
    if profile is not None and not profile.show_rating_count:
        rating_count = None
    sessions = MeetingRequest.objects.filter(
        meeting__peer=peer_user,
        status=MeetingRequestStatus.COMPLETED,
    ).count()

    stats = {
        "rating": rating,
        "rating_count": rating_count,
        "review_count": aggregate["count"],
    }

    if profile is not None and not profile.show_sessions_count:
        result = {
            **stats,
            "sessions": None,
        }
    else:
        result = {
            **stats,
            "sessions": sessions,
        }

    cache.set(cache_key, result, 60)
    return result
