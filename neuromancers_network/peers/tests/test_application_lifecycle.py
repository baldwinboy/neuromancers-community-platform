"""Peer application storage, approval lock and audit behaviour."""

from __future__ import annotations

import pytest
from django.test import RequestFactory

from neuromancers_network.core.models import AccountAuditLog
from neuromancers_network.inbox.models import Notification
from neuromancers_network.inbox.models import NotificationEventType
from neuromancers_network.peers.models import PeerApplication
from neuromancers_network.peers.models import PeerApplicationStatus
from neuromancers_network.peers.models import PeerApplicationSubmission
from neuromancers_network.peers.models import PeersPeerApplicationAudit
from neuromancers_network.peers.models import SubmissionKind
from neuromancers_network.peers.submissions import answer_items
from neuromancers_network.peers.submissions import build_schema
from neuromancers_network.peers.submissions import record_submission
from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def _application():
    return PeerApplication.objects.create(user=UserFactory())


def _record(application, answers=None):
    return record_submission(
        application,
        kind=SubmissionKind.INITIAL,
        schema=[
            {"name": "reason", "label": "Reason", "field_type": "multiline"},
        ],
        answers=answers or {"reason": "Because"},
        submitted_by=application.user,
    )


def test_submission_rows_are_the_only_answer_store():
    application = _application()
    row = _record(application)

    assert row.application == application
    assert row.answers == {"reason": "Because"}
    assert list(application.submissions.all()) == [row]


def test_positions_increment_per_application():
    application = _application()

    first = _record(application)
    second = _record(application)

    assert (first.position, second.position) == (1, 2)


def test_position_is_assigned_per_application():
    first_application = _application()
    second_application = _application()

    first = _record(first_application)
    other = _record(second_application)

    assert first.position == 1
    assert other.position == 1


def test_explicit_position_is_kept():
    application = _application()

    row = PeerApplicationSubmission.objects.create(
        application=application,
        kind=SubmissionKind.CLARIFICATION,
        position=7,
        schema=[],
        answers={},
    )

    assert row.position == 7  # noqa: PLR2004


def test_duplicate_position_is_rejected():
    from django.db import IntegrityError  # noqa: PLC0415
    from django.db import transaction  # noqa: PLC0415

    application = _application()
    _record(application)

    with pytest.raises(IntegrityError), transaction.atomic():
        PeerApplicationSubmission.objects.create(
            application=application,
            kind=SubmissionKind.CLARIFICATION,
            position=1,
            schema=[],
            answers={},
        )


def test_build_schema_preserves_field_order_and_labels():
    from types import SimpleNamespace  # noqa: PLC0415

    fields = [
        SimpleNamespace(clean_name="b", label="Second", field_type="email"),
        SimpleNamespace(clean_name="a", label="First", field_type="multiline"),
    ]

    schema = build_schema(fields)

    assert [entry["name"] for entry in schema] == ["b", "a"]
    assert [entry["label"] for entry in schema] == ["Second", "First"]


def test_answer_items_ignores_non_dict_answers():
    assert answer_items([], "legacy") == []


def test_approval_writes_an_audit_snapshot():
    application = _application()
    _record(application)
    reviewer = UserFactory()

    application.approve(reviewer)

    audit = PeersPeerApplicationAudit.objects.get(application=application)
    assert audit.user_id_snapshot == application.user_id
    assert audit.approved_by == reviewer
    assert audit.approved_at is not None
    assert audit.submitted_at is not None
    assert audit.submission[0]["kind"] == SubmissionKind.INITIAL.label
    assert audit.submission[0]["rows"] == [
        {"label": "Reason", "value": "Because", "links": []},
    ]


def test_audit_rows_are_append_only():
    application = _application()
    application.approve()
    audit = PeersPeerApplicationAudit.objects.get(application=application)

    audit.approved_at = audit.approved_at
    with pytest.raises(ValueError, match="append-only"):
        audit.save()

    with pytest.raises(ValueError, match="cannot be deleted"):
        audit.delete()


def test_approved_application_cannot_be_changed():
    application = _application()
    application.approve()

    application.status = PeerApplicationStatus.REJECTED
    with pytest.raises(ValueError, match="cannot be modified"):
        application.save()

    application.refresh_from_db()
    assert application.status == PeerApplicationStatus.APPROVED


def test_approved_application_can_be_acknowledged():
    application = _application()
    application.approve()

    assert application.acknowledge() is True
    assert application.acknowledge() is False

    application.refresh_from_db()
    assert application.acknowledged_at is not None


def test_unapproved_application_cannot_be_acknowledged():
    application = _application()

    assert application.acknowledge() is False


def test_audit_survives_application_deletion():
    application = _application()
    _record(application)
    application.approve()
    audit = PeersPeerApplicationAudit.objects.get(application=application)

    application.delete()

    audit.refresh_from_db()
    assert audit.application_id is None
    assert audit.submission[0]["rows"]


def _approved_notification(application, *, recipient=None):
    notification, _created = Notification.objects.get_or_create(
        recipient=recipient or application.user,
        event_type=NotificationEventType.PEER_APPLICATION_APPROVED,
        event_ref=f"peerapplication.{application.pk}.approved",
    )
    return notification


def test_reading_the_approval_notification_acknowledges_the_application():
    application = _application()
    application.approve()
    notification = _approved_notification(application)

    notification.mark_read()

    application.refresh_from_db()
    assert application.acknowledged_at is not None


def test_another_members_notification_does_not_acknowledge():
    application = _application()
    application.approve()
    notification = _approved_notification(application, recipient=UserFactory())

    notification.mark_read()

    application.refresh_from_db()
    assert application.acknowledged_at is None


def test_unrelated_notifications_do_not_acknowledge():
    application = _application()
    application.approve()
    notification = Notification.objects.create(
        recipient=application.user,
        event_type=NotificationEventType.PEER_APPROVED,
        event_ref=f"peerprofile.{application.pk}.approved",
    )

    notification.mark_read()

    application.refresh_from_db()
    assert application.acknowledged_at is None


def test_mark_all_read_acknowledges():
    from neuromancers_network.inbox.actions import notifications_mark_all_read  # noqa: PLC0415

    application = _application()
    application.approve()
    _approved_notification(application)
    request = RequestFactory().post("/", HTTP_HOST="testserver")
    request.user = application.user

    notifications_mark_all_read(request, {})

    application.refresh_from_db()
    assert application.acknowledged_at is not None


def test_peer_status_transitions_are_audited():
    from neuromancers_network.peers.tests.factories import make_peer  # noqa: PLC0415

    reviewer = UserFactory()
    profile = make_peer(is_approved=False, subscription_status=None).peer_profile
    profile.is_approved = False
    profile.save(update_fields=["is_approved", "updated_at"])

    assert profile.approve(reviewer) is True
    assert profile.approve(reviewer) is False

    profile.refresh_from_db()
    assert profile.is_approved is True
    assert profile.approved_by == reviewer

    assert profile.revoke_peer_status(reviewer) is True
    profile.refresh_from_db()
    assert profile.is_approved is False

    actions = list(
        AccountAuditLog.objects.filter(user=profile.user).values_list(
            "action",
            flat=True,
        ),
    )
    assert "peer_profile.granted" in actions
    assert "peer_profile.revoked" in actions


def test_verify_is_audited():
    from neuromancers_network.peers.tests.factories import make_peer  # noqa: PLC0415

    reviewer = UserFactory()
    profile = make_peer(is_verified=False).peer_profile

    profile.verify(reviewer)
    profile.unverify(reviewer)

    actions = set(
        AccountAuditLog.objects.filter(user=profile.user).values_list(
            "action",
            flat=True,
        ),
    )
    assert {"peer_profile.verified", "peer_profile.unverified"} <= actions


def test_admin_form_rejects_direct_peer_status_edits():
    from unittest import mock  # noqa: PLC0415

    from django.core.exceptions import ValidationError  # noqa: PLC0415

    from neuromancers_network.peers.forms import PeerProfileAdminForm  # noqa: PLC0415
    from neuromancers_network.peers.models import PeerProfile  # noqa: PLC0415
    from neuromancers_network.peers.tests.factories import make_peer  # noqa: PLC0415

    class ConcretePeerProfileAdminForm(PeerProfileAdminForm):
        class Meta:
            model = PeerProfile
            fields = ["user", "is_approved"]

    profile = make_peer(is_approved=False, subscription_status=None).peer_profile
    profile.save()

    data = {"user": str(profile.user_id), "is_approved": "on"}
    form = ConcretePeerProfileAdminForm(instance=profile, data=data)
    with (
        mock.patch(
            "modelcluster.forms.ClusterForm.clean",
            return_value={"user": profile.user, "is_approved": True},
        ),
        pytest.raises(ValidationError) as excinfo,
    ):
        form.clean()

    assert "is_approved" in excinfo.value.message_dict
