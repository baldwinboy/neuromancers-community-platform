"""Apple Calendar / public ICS link adapter."""

from __future__ import annotations

import datetime as dt
import hashlib
import logging
from typing import Any
from zoneinfo import ZoneInfo
from zoneinfo import ZoneInfoNotFoundError

from dateutil.rrule import rrulestr
from icalendar import Calendar

from neuromancers_network.core.calendar_sync.constants import (
    CALENDAR_MAX_OCCURRENCES_PER_EVENT,
)
from neuromancers_network.core.calendar_sync.constants import CALENDAR_MAX_VEVENTS
from neuromancers_network.core.calendar_sync.constants import (
    PROVIDER_EVENT_ID_MAX_LENGTH,
)
from neuromancers_network.core.calendar_sync.http import fetch_calendar_bytes
from neuromancers_network.core.calendar_sync.providers.base import BusyWindow
from neuromancers_network.core.calendar_sync.providers.base import CalendarLinkError

logger = logging.getLogger(__name__)


def _timezone(name: str) -> dt.tzinfo:
    try:
        return ZoneInfo(name or "UTC")
    except ZoneInfoNotFoundError:
        return dt.UTC


def _as_datetime(value: dt.date | dt.datetime, tz: dt.tzinfo) -> dt.datetime:
    if isinstance(value, dt.datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=tz)
        return value
    return dt.datetime.combine(value, dt.time.min, tzinfo=tz)


def _to_utc(value: dt.date | dt.datetime, tz: dt.tzinfo) -> dt.datetime:
    return _as_datetime(value, tz).astimezone(dt.UTC)


def _opaque_id(component: Any) -> str:
    raw = str(component.get("uid") or "")
    if not raw:
        raw = hashlib.sha256(component.to_ical()).hexdigest()
    if len(raw) > PROVIDER_EVENT_ID_MAX_LENGTH:
        raw = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return raw


def _event_shape(component: Any) -> tuple[dt.datetime, dt.timedelta, bool] | None:
    try:
        start_value = component.decoded("dtstart")
    except KeyError, TypeError, ValueError:
        return None
    if start_value is None:
        return None
    is_all_day = isinstance(start_value, dt.date) and not isinstance(
        start_value,
        dt.datetime,
    )
    try:
        end_value = component.decoded("dtend")
    except KeyError, TypeError, ValueError:
        end_value = None
    duration = None
    if end_value is not None:
        try:
            duration = end_value - start_value
        except TypeError:
            return None
    else:
        try:
            duration = component.decoded("duration")
        except KeyError, TypeError, ValueError:
            duration = None
    if duration is None:
        duration = dt.timedelta(days=1) if is_all_day else dt.timedelta(0)
    if not isinstance(duration, dt.timedelta) or duration <= dt.timedelta(0):
        return None
    return start_value, duration, is_all_day


def _exdates(component: Any, tz: dt.tzinfo) -> set[dt.datetime]:
    result: set[dt.datetime] = set()
    raw = component.get("exdate")
    if not raw:
        return result
    groups = raw if isinstance(raw, list) else [raw]
    for group in groups:
        for item in getattr(group, "dts", []):
            result.add(_to_utc(item.dt, tz))
    return result


def _occurrences(
    component: Any,
    start_value: dt.date | dt.datetime,
    tz: dt.tzinfo,
    window_end: dt.datetime,
) -> list[dt.datetime]:
    rrule = component.get("rrule")
    if not rrule:
        return [_as_datetime(start_value, tz)]
    try:
        rule = rrulestr(
            rrule.to_ical().decode("utf-8"),
            dtstart=_as_datetime(start_value, tz),
        )
    except TypeError, ValueError:
        logger.warning("Skipping malformed RRULE in a public calendar")
        return []
    occurrences: list[dt.datetime] = []
    for occurrence in rule:
        if occurrence.astimezone(dt.UTC) > window_end:
            break
        occurrences.append(occurrence)
        if len(occurrences) >= CALENDAR_MAX_OCCURRENCES_PER_EVENT:
            break
    return occurrences


def parse_busy_blocks(  # noqa: C901
    body: bytes,
    *,
    user_timezone: str,
    window_start: dt.datetime,
    window_end: dt.datetime,
) -> list[BusyWindow]:
    """Parse VEVENTs into busy/tentative windows within the sync window."""
    try:
        calendar = Calendar.from_ical(body)
    except (TypeError, ValueError) as exc:
        message = "This does not look like a calendar link."
        raise CalendarLinkError(message) from exc

    tz = _timezone(user_timezone)
    blocks: list[BusyWindow] = []
    for index, component in enumerate(calendar.walk("VEVENT")):
        if index >= CALENDAR_MAX_VEVENTS:
            break
        status = str(component.get("status") or "").upper()
        if status == "CANCELLED":
            continue
        if str(component.get("transp") or "").upper() == "TRANSPARENT":
            continue
        availability = "tentative" if status == "TENTATIVE" else "busy"
        shape = _event_shape(component)
        if shape is None:
            continue
        start_value, duration, is_all_day = shape
        excluded = _exdates(component, tz)
        for occurrence in _occurrences(component, start_value, tz, window_end):
            start = _to_utc(occurrence, tz)
            if start in excluded:
                continue
            end = start + duration
            if end <= start:
                continue
            if end <= window_start or start >= window_end:
                continue
            blocks.append(
                BusyWindow(
                    provider_event_id=_opaque_id(component),
                    start=start,
                    end=end,
                    is_all_day=is_all_day,
                    availability=availability,
                ),
            )
    return blocks


def fetch_busy_blocks(
    connection: Any,
    *,
    window_start: dt.datetime,
    window_end: dt.datetime,
) -> list[BusyWindow]:
    body = fetch_calendar_bytes(connection.public_feed_url)
    profile = getattr(connection.user, "user_profile", None)
    timezone_name = getattr(profile, "timezone", "") or "UTC"
    return parse_busy_blocks(
        body,
        user_timezone=timezone_name,
        window_start=window_start,
        window_end=window_end,
    )
