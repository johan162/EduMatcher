"""Showing and reading times in the school's time zone (design §11).

Times are stored as UTC. The admin pages show them, and read the dates an
admin types (a statistics range, a window), in the zone set in *Admin →
Settings*. The server's own zone is never used: inside the container it is
UTC, and a teacher's "9 a.m." would be an hour or two off.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from miquiz import settings
from miquiz.db import Connection, from_db_time

DISPLAY_FORMAT = "%Y-%m-%d %H:%M"
EMPTY = "–"


def zone_from_name(name: str) -> ZoneInfo:
    """The zone called ``name``. Raises ValueError for an unknown or unsafe name."""
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
        raise ValueError(f"unknown time zone: {name!r}") from exc


def get_zone(conn: Connection) -> ZoneInfo:
    """The configured zone; UTC if the setting is missing or no longer valid."""
    try:
        return zone_from_name(str(settings.get(conn, "time_zone")))
    except ValueError:
        return ZoneInfo("UTC")


def fmt(value: datetime | str | None, zone: ZoneInfo) -> str:
    """``2026-12-10 14:05`` in ``zone``; a dash for nothing. Accepts stored text."""
    if value is None:
        return EMPTY
    moment = from_db_time(value) if isinstance(value, str) else value
    return moment.astimezone(zone).strftime(DISPLAY_FORMAT)


def _midnight(day: date, zone: ZoneInfo) -> datetime:
    return datetime.combine(day, time.min, tzinfo=zone).astimezone(UTC)


def start_of_day(now: datetime, zone: ZoneInfo) -> datetime:
    """The UTC instant at which ``now``'s local day began."""
    return _midnight(now.astimezone(zone).date(), zone)


def parse_local(text: str, zone: ZoneInfo, *, end_of_day: bool = False) -> datetime:
    """Read ``YYYY-MM-DD`` as a local day and return it as a UTC instant.

    By default the start of that day. With ``end_of_day`` the start of the
    *next* day, an exclusive end, so a range "from 12-01 to 12-10" includes
    all of 12-10 whatever the length of that day (summer-time changes).
    """
    try:
        day = datetime.strptime(text.strip(), "%Y-%m-%d").date()
    except ValueError:
        raise ValueError(f"not a date (use YYYY-MM-DD): {text!r}") from None
    return _midnight(day + timedelta(days=1) if end_of_day else day, zone)


# The value format of <input type="datetime-local">, minutes only.
LOCAL_INPUT_FORMAT = "%Y-%m-%dT%H:%M"


def parse_local_datetime(text: str, zone: ZoneInfo) -> datetime:
    """Read ``YYYY-MM-DDTHH:MM`` (a ``datetime-local`` field) as a wall-clock
    time in ``zone`` and return the UTC instant (design §11: exam windows).

    zoneinfo settles the two odd cases of a summer-time change: a time that
    happens twice (autumn) is the first of the two, and a time that never
    happens (spring) is read with the offset from before the change.
    """
    try:
        naive = datetime.strptime(text.strip(), LOCAL_INPUT_FORMAT)
    except ValueError:
        raise ValueError(f"not a date and time (YYYY-MM-DD HH:MM): {text!r}") from None
    return naive.replace(tzinfo=zone).astimezone(UTC)


def local_input_value(moment: datetime, zone: ZoneInfo) -> str:
    """The ``datetime-local`` value that shows ``moment`` in ``zone``."""
    return moment.astimezone(zone).strftime(LOCAL_INPUT_FORMAT)
