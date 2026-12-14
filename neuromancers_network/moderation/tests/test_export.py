"""Data export: ZIP contents, cooldown, download auth and sweep."""

from __future__ import annotations

import io
import zipfile
from datetime import timedelta
from http import HTTPStatus

import pytest
from django.core.files.storage import FileSystemStorage
from django.urls import reverse
from django.utils import timezone

from neuromancers_network.core.models import CalendarConflict
from neuromancers_network.core.tests.calendar_factories import make_block
from neuromancers_network.core.tests.calendar_factories import make_connection
from neuromancers_network.core.tests.calendar_factories import make_session_for
from neuromancers_network.inbox.models import NotificationEventLog
from neuromancers_network.meetings.models import Booking
from neuromancers_network.meetings.models import BookingStatus
from neuromancers_network.meetings.models import MeetingRequest
from neuromancers_network.meetings.models import MeetingRequestStatus
from neuromancers_network.meetings.models import Review
from neuromancers_network.meetings.tests.factories import create_meeting
from neuromancers_network.moderation.export import MAX_EXPORT_ATTEMPTS
from neuromancers_network.moderation.export import build_export_file
from neuromancers_network.moderation.export import export_download_token
from neuromancers_network.moderation.export import request_data_export
from neuromancers_network.moderation.export import sweep_data_exports
from neuromancers_network.moderation.models import DataExportRequest
from neuromancers_network.moderation.models import ExportStatus
from neuromancers_network.peers.tests.factories import make_peer
from neuromancers_network.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

CALENDAR_SECRET = "calendar-secret-token"  # noqa: S105


@pytest.fixture
def export_storage(tmp_path):
    """Point the export field's storage at a temp dir (it is fixed at import)."""
    field = DataExportRequest._meta.get_field("file")  # noqa: SLF001
    original = field.storage
    field.storage = FileSystemStorage(location=str(tmp_path))
    yield tmp_path
    field.storage = original


@pytest.fixture
def _no_celery(monkeypatch):
    class _Dummy:
        def delay(self, pk):
            return None

    monkeypatch.setattr(
        "neuromancers_network.moderation.tasks.build_data_export",
        _Dummy(),
    )


class TestBuildExport:
    def test_writes_zip_of_csvs_and_marks_ready(self, export_storage):
        user = UserFactory()
        export = DataExportRequest.objects.create(user=user)

        build_export_file(export)

        export.refresh_from_db()
        assert export.status == ExportStatus.READY
        assert export.file.name.endswith(".zip")
        assert export.expires_at is not None
        with zipfile.ZipFile(io.BytesIO(export.file.read())) as archive:
            names = set(archive.namelist())
        assert {"account.csv", "meetings.csv", "notifications.csv"} <= names

    def test_export_includes_calendar_metadata_and_redacts_secrets(
        self,
        export_storage,
    ):
        user = UserFactory()
        secret = CALENDAR_SECRET
        connection = make_connection(
            user,
            provider="google",
            access_token=secret,
            refresh_token=secret,
        )
        session = make_session_for(user)
        start = session.requested_start_time
        block = make_block(
            connection,
            start=start,
            end=start + timedelta(hours=1),
        )
        CalendarConflict.objects.create(
            user=user,
            meeting_request=session,
            connection=connection,
            busy_block=block,
            overlap_start=block.start,
            overlap_end=block.end,
        )
        export = DataExportRequest.objects.create(user=user)

        build_export_file(export)

        export.refresh_from_db()
        with zipfile.ZipFile(io.BytesIO(export.file.read())) as archive:
            names = set(archive.namelist())
            contents = {
                name: archive.read(name).decode("utf-8")
                for name in names
                if name.endswith(".csv")
            }
        assert {"calendar_connections.csv", "calendar_conflicts.csv"} <= names
        assert "google" in contents["calendar_connections.csv"]
        assert "open" in contents["calendar_conflicts.csv"]
        combined = " ".join(contents.values())
        assert secret not in combined

    def test_provider_side_rows_are_included(self, export_storage):

        provider = make_peer()
        seeker = UserFactory()
        meeting = create_meeting(provider)
        request_row = MeetingRequest.objects.create(
            meeting=meeting,
            support_seeker=seeker,
            status=MeetingRequestStatus.PAID,
            price_paid="25.00",
        )
        booking = Booking.objects.create(
            meeting=meeting,
            support_seeker=seeker,
            status=BookingStatus.PAID,
            total_amount="25.00",
        )
        Review.objects.create(
            meeting_request=request_row,
            reviewer=seeker,
            peer=provider,
            rating=5,
            comment="Received review",
        )
        export = DataExportRequest.objects.create(user=provider)

        build_export_file(export)

        export.refresh_from_db()
        with zipfile.ZipFile(io.BytesIO(export.file.read())) as archive:
            contents = {
                name: archive.read(name).decode("utf-8")
                for name in archive.namelist()
                if name.endswith(".csv")
            }
        assert str(request_row.pk) in contents["meeting_requests.csv"]
        assert str(booking.pk) in contents["bookings.csv"]
        assert "Received review" in contents["reviews_received.csv"]
        assert "Received review" not in contents["reviews.csv"]
        assert str(meeting.pk) in contents["meetings.csv"]

    def test_ready_payload_has_absolute_download_url(self, export_storage):
        user = UserFactory()
        export = DataExportRequest.objects.create(user=user)

        build_export_file(export)

        event = NotificationEventLog.objects.get(
            event_type="data_export_ready",
            event_ref=f"dataexport.{export.pk}.ready",
        )
        download_url = event.payload["meta"]["download_url"]
        assert download_url.startswith("http")


@pytest.mark.usefixtures("_no_celery")
class TestRequestExport:
    def test_blocks_when_in_progress(self):
        user = UserFactory()
        DataExportRequest.objects.create(user=user, status=ExportStatus.PENDING)

        with pytest.raises(ValueError, match="in progress"):
            request_data_export(user)

    def test_blocks_within_cooldown(self):
        user = UserFactory()
        DataExportRequest.objects.create(
            user=user,
            status=ExportStatus.READY,
            completed_at=timezone.now(),
        )

        with pytest.raises(ValueError, match="later"):
            request_data_export(user)

    def test_creates_and_queues(self):
        user = UserFactory()

        export = request_data_export(user)

        assert export.status == ExportStatus.PENDING


class TestSweep:
    def _stale_export(self, *, attempts):
        export = DataExportRequest.objects.create(
            user=UserFactory(),
            status=ExportStatus.PROCESSING,
            attempts=attempts,
        )
        DataExportRequest.objects.filter(pk=export.pk).update(
            updated_at=timezone.now() - timedelta(hours=2),
        )
        return export

    def test_retries_increment_attempts(self, monkeypatch):
        export = self._stale_export(attempts=0)
        retried = []
        monkeypatch.setattr(
            "neuromancers_network.moderation.export.build_export_file",
            lambda export_request: retried.append(export_request.pk),
        )

        sweep_data_exports()

        export.refresh_from_db()
        assert export.attempts == 1
        assert retried == [export.pk]

    def test_stops_after_max_attempts(self, monkeypatch):
        export = self._stale_export(attempts=MAX_EXPORT_ATTEMPTS)
        monkeypatch.setattr(
            "neuromancers_network.moderation.export.build_export_file",
            lambda export_request: pytest.fail("should not retry"),
        )

        sweep_data_exports()

        export.refresh_from_db()
        assert export.status == ExportStatus.FAILED
        assert export.error == "Exceeded retry limit"

    def test_purges_expired(self, export_storage):
        user = UserFactory()
        export = DataExportRequest.objects.create(
            user=user,
            status=ExportStatus.READY,
            expires_at=timezone.now() - timedelta(hours=1),
        )

        purged = sweep_data_exports()

        assert purged == 1
        assert not DataExportRequest.objects.filter(pk=export.pk).exists()


class TestDownload:
    def _ready_export(self, owner):
        export = DataExportRequest.objects.create(user=owner)
        build_export_file(export)
        return export

    def test_bad_token_is_404(self, client, export_storage):
        owner = UserFactory()
        export = self._ready_export(owner)

        response = client.get(
            reverse("data_export_download", args=[export.pk, "bogus"]),
        )

        assert response.status_code == HTTPStatus.NOT_FOUND

    def test_anonymous_is_forbidden(self, client, export_storage):
        owner = UserFactory()
        export = self._ready_export(owner)
        token = export_download_token(export)

        response = client.get(reverse("data_export_download", args=[export.pk, token]))

        assert response.status_code == HTTPStatus.FORBIDDEN

    def test_non_owner_is_forbidden(self, client, export_storage):
        owner = UserFactory()
        export = self._ready_export(owner)
        token = export_download_token(export)
        client.force_login(UserFactory())

        response = client.get(reverse("data_export_download", args=[export.pk, token]))

        assert response.status_code == HTTPStatus.FORBIDDEN

    def test_owner_can_download(self, client, export_storage):
        owner = UserFactory()
        export = self._ready_export(owner)
        token = export_download_token(export)
        client.force_login(owner)

        response = client.get(reverse("data_export_download", args=[export.pk, token]))

        assert response.status_code == HTTPStatus.OK
        assert response["Content-Disposition"].endswith('.zip"')
