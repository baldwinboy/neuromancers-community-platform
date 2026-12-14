"""Code-owned Celery Beat schedule.

The task paths must stay fully qualified: Celery resolves the periodic task
entry by its registered name, which includes the project package.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PeriodicTaskSpec:
    """One periodic task the project owns."""

    name: str
    every: int
    period: str


TASKS: tuple[PeriodicTaskSpec, ...] = (
    PeriodicTaskSpec(
        "neuromancers_network.inbox.tasks.emit_payment_reminders",
        5,
        "minutes",
    ),
    PeriodicTaskSpec(
        "neuromancers_network.inbox.tasks.emit_session_reminders",
        5,
        "minutes",
    ),
    PeriodicTaskSpec(
        "neuromancers_network.inbox.tasks.emit_upcoming_meetings",
        5,
        "minutes",
    ),
    PeriodicTaskSpec(
        "neuromancers_network.meetings.tasks.populate_pending_meeting_links",
        5,
        "minutes",
    ),
    PeriodicTaskSpec(
        "neuromancers_network.meetings.tasks.populate_pending_group_meeting_links",
        5,
        "minutes",
    ),
    PeriodicTaskSpec(
        "neuromancers_network.meetings.tasks.generate_recurring_group_meetings",
        5,
        "minutes",
    ),
    PeriodicTaskSpec(
        "neuromancers_network.meetings.tasks.mark_completed_sessions",
        5,
        "minutes",
    ),
    PeriodicTaskSpec(
        "neuromancers_network.moderation.tasks.purge_due_account_deletions",
        1,
        "days",
    ),
    PeriodicTaskSpec(
        "neuromancers_network.moderation.tasks.sweep_data_exports",
        1,
        "hours",
    ),
    PeriodicTaskSpec(
        "neuromancers_network.moderation.tasks.sweep_expired_deleted_identities",
        1,
        "days",
    ),
    PeriodicTaskSpec(
        "neuromancers_network.moderation.tasks.purge_expired_moderation_records",
        1,
        "days",
    ),
    PeriodicTaskSpec(
        "neuromancers_network.core.tasks.sync_calendar_connections",
        5,
        "minutes",
    ),
    PeriodicTaskSpec(
        "neuromancers_network.core.tasks.prune_calendar_data",
        1,
        "days",
    ),
    PeriodicTaskSpec(
        "neuromancers_network.core.tasks.update_search_index",
        7,
        "days",
    ),
    PeriodicTaskSpec(
        "neuromancers_network.analytics.tasks.sync_analytics_ledgers_task",
        1,
        "days",
    ),
)


def seed_periodic_tasks() -> None:
    """Create or update every code-owned Celery Beat task."""
    from django_celery_beat.models import IntervalSchedule  # noqa: PLC0415
    from django_celery_beat.models import PeriodicTask  # noqa: PLC0415

    names = [spec.name for spec in TASKS]
    PeriodicTask.objects.filter(name__startswith="neuromancers_network.").exclude(
        name__in=names,
    ).delete()
    for spec in TASKS:
        interval, _created = IntervalSchedule.objects.get_or_create(
            every=spec.every,
            period=spec.period,
        )
        PeriodicTask.objects.update_or_create(
            name=spec.name,
            defaults={
                "interval": interval,
                "task": spec.name,
                "enabled": True,
            },
        )


__all__ = ["TASKS", "PeriodicTaskSpec", "seed_periodic_tasks"]
