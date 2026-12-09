import pytest
from django.http import Http404
from django.test import RequestFactory

from neuromancers_network.inbox.actions import notifications_delete
from neuromancers_network.inbox.actions import notifications_mark_all_read
from neuromancers_network.inbox.actions import notifications_mark_read
from neuromancers_network.inbox.models import Notification
from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def _request(user):
    request = RequestFactory().post("/notifications/")
    request.user = user
    return request


def _notification(user, **kwargs):
    return Notification.objects.create(
        recipient=user,
        event_type="review_created",
        **kwargs,
    )


class TestNotificationActions:
    def test_mark_read_only_updates_current_user(self):
        user = UserFactory()
        other = UserFactory()
        mine = _notification(user)
        theirs = _notification(other)

        notifications_mark_read(_request(user), {"target": mine.pk})

        mine.refresh_from_db()
        theirs.refresh_from_db()
        assert mine.read_at is not None
        assert theirs.read_at is None

    def test_mark_all_read_only_touches_current_user(self):
        user = UserFactory()
        other = UserFactory()
        mine = [_notification(user), _notification(user)]
        theirs = _notification(other)

        notifications_mark_all_read(_request(user), {})

        assert all(
            row.read_at is not None
            for row in Notification.objects.filter(pk__in=[row.pk for row in mine])
        )
        theirs.refresh_from_db()
        assert theirs.read_at is None

    def test_delete_soft_deletes_only_current_user(self):
        user = UserFactory()
        other = UserFactory()
        mine = _notification(user)
        theirs = _notification(other)

        notifications_delete(_request(user), {"target": mine.pk})

        mine.refresh_from_db()
        theirs.refresh_from_db()
        assert mine.deleted_at is not None
        assert theirs.deleted_at is None

    def test_cannot_act_on_another_users_notification(self):
        user = UserFactory()
        other = UserFactory()
        theirs = _notification(other)

        with pytest.raises(Http404):
            notifications_mark_read(_request(user), {"target": theirs.pk})
