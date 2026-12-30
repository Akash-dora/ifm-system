"""Timezone helpers used by services and analytics."""

from datetime import UTC, datetime


def as_utc(value: datetime) -> datetime:
    """Return a timezone-aware UTC datetime, treating naive input as UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def hours_between(start: datetime, end: datetime) -> float:
    """Return the elapsed hours between two datetimes (rounded to 2 places)."""
    delta = as_utc(end) - as_utc(start)
    return round(delta.total_seconds() / 3600, 2)
