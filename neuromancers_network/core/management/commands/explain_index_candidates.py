"""Print EXPLAIN plans for the OPT-11 index candidates.

The command is read-only: it runs SELECT statements only. Run it before and
after applying a candidate migration on the same database and compare the
plans. Do not add an index unless the plan or measured cost changes.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC
from datetime import datetime
from datetime import timedelta
from typing import Any

from django.core.management.base import BaseCommand
from django.core.management.base import CommandError
from django.db import connection
from django.utils import timezone


@dataclass(frozen=True)
class ExplainQuery:
    label: str
    sql: str
    params: tuple[Any, ...]


@dataclass(frozen=True)
class Candidate:
    name: str
    description: str
    queries: tuple[ExplainQuery, ...]
    index_sql: str


def _now() -> datetime:
    return timezone.now().astimezone(UTC)


CANDIDATES: dict[str, Candidate] = {
    "provider_rooms": Candidate(
        name="provider_rooms",
        description=(
            "Provider webhook room lookup on meetings_meetingrequest and "
            "meetings_meeting. Candidate index: (provider, provider_room_id)."
        ),
        queries=(
            ExplainQuery(
                label="meeting request by provider room",
                sql=(
                    "SELECT id FROM meetings_meetingrequest "
                    "WHERE provider = %s AND provider_room_id = %s LIMIT 1"
                ),
                params=("whereby", "candidate-room"),
            ),
            ExplainQuery(
                label="meeting by provider room",
                sql=(
                    "SELECT id FROM meetings_meeting "
                    "WHERE provider = %s AND provider_room_id = %s LIMIT 1"
                ),
                params=("whereby", "candidate-room"),
            ),
        ),
        index_sql=(
            "CREATE INDEX candidate_provider_room_idx "
            "ON meetings_meeting (provider, provider_room_id)"
        ),
    ),
    "booking_lists": Candidate(
        name="booking_lists",
        description=(
            "Seeker booking lists ordered by created_at. Candidate index: "
            "(support_seeker_id, status, created_at)."
        ),
        queries=(
            ExplainQuery(
                label="seeker bookings by status",
                sql=(
                    "SELECT id FROM meetings_booking "
                    "WHERE support_seeker_id = %s AND status = %s "
                    "ORDER BY created_at DESC LIMIT 21"
                ),
                params=(1, "pending"),
            ),
        ),
        index_sql=(
            "CREATE INDEX candidate_booking_seeker_status_idx "
            "ON meetings_booking (support_seeker_id, status, created_at)"
        ),
    ),
    "request_lists": Candidate(
        name="request_lists",
        description=(
            "Seeker request lists ordered by created_at. Candidate index: "
            "(support_seeker_id, status, created_at)."
        ),
        queries=(
            ExplainQuery(
                label="seeker requests by status",
                sql=(
                    "SELECT id FROM meetings_meetingrequest "
                    "WHERE support_seeker_id = %s AND status = %s "
                    "ORDER BY created_at DESC LIMIT 21"
                ),
                params=(1, "pending_approval"),
            ),
        ),
        index_sql=(
            "CREATE INDEX candidate_request_seeker_status_idx "
            "ON meetings_meetingrequest (support_seeker_id, status, created_at)"
        ),
    ),
    "review_aggregates": Candidate(
        name="review_aggregates",
        description=("Peer review aggregates. Candidate index: (peer_id, status)."),
        queries=(
            ExplainQuery(
                label="review aggregate by peer",
                sql=(
                    "SELECT AVG(rating), COUNT(id) FROM meetings_review "
                    "WHERE peer_id = %s AND status = %s"
                ),
                params=(1, "published"),
            ),
        ),
        index_sql=(
            "CREATE INDEX candidate_review_peer_status_idx "
            "ON meetings_review (peer_id, status)"
        ),
    ),
    "session_counts": Candidate(
        name="session_counts",
        description=(
            "Completed session count per meeting. Candidate index: "
            "(meeting_id, status)."
        ),
        queries=(
            ExplainQuery(
                label="completed requests per meeting",
                sql=(
                    "SELECT COUNT(*) FROM meetings_meetingrequest "
                    "WHERE meeting_id = %s AND status = %s"
                ),
                params=(1, "completed"),
            ),
        ),
        index_sql=(
            "CREATE INDEX candidate_request_meeting_status_idx "
            "ON meetings_meetingrequest (meeting_id, status)"
        ),
    ),
    "meeting_feed": Candidate(
        name="meeting_feed",
        description=("Published meeting feed. Existing index: (status, scheduled_at)."),
        queries=(
            ExplainQuery(
                label="published meeting feed",
                sql=(
                    "SELECT id FROM meetings_meeting "
                    "WHERE status = %s AND scheduled_at >= %s "
                    "ORDER BY scheduled_at DESC LIMIT 21"
                ),
                params=("published", _now() - timedelta(days=30)),
            ),
        ),
        index_sql=(
            "CREATE INDEX candidate_meeting_feed_idx "
            "ON meetings_meeting (status, scheduled_at)"
        ),
    ),
}


class Command(BaseCommand):
    help = (
        "Print EXPLAIN plans for the OPT-11 index candidates. Read-only; run "
        "before and after a candidate migration and compare the plans."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--candidate",
            action="append",
            choices=sorted(CANDIDATES),
            default=[],
            help="Candidate to explain (repeatable; default: all).",
        )
        parser.add_argument(
            "--analyze",
            action="store_true",
            help="Use EXPLAIN (ANALYZE, BUFFERS); executes the SELECTs.",
        )

    def handle(self, *args, **options):
        if connection.vendor != "postgresql":
            message = "This command requires PostgreSQL."
            raise CommandError(message)

        selected = options["candidate"] or sorted(CANDIDATES)
        analyze = bool(options["analyze"])
        prefix = "EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT) "
        if not analyze:
            prefix = "EXPLAIN (FORMAT TEXT) "

        for name in selected:
            candidate = CANDIDATES[name]
            self.stdout.write("")
            self.stdout.write(self.style.MIGRATE_HEADING(f"== {name} =="))
            self.stdout.write(candidate.description)
            self.stdout.write(f"Candidate index SQL: {candidate.index_sql}")
            for query in candidate.queries:
                self.stdout.write("")
                self.stdout.write(f"-- {query.label}")
                self.stdout.write(f"SQL: {query.sql}")
                with connection.cursor() as cursor:
                    cursor.execute(prefix + query.sql, query.params)
                    for row in cursor.fetchall():
                        self.stdout.write(str(row[0]))
