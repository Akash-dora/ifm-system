"""Unit tests for schedule and time helpers."""

from datetime import UTC, date, datetime, timedelta, timezone

import pytest

from src.services.assets.schedule import add_months, next_due_date
from src.time_utils import as_utc, hours_between


def test_add_months_clamps_to_last_valid_day():
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert add_months(date(2028, 1, 31), 1) == date(2028, 2, 29)
    assert add_months(date(2026, 11, 15), 3) == date(2027, 2, 15)
    assert add_months(date(2025, 2, 28), 12) == date(2026, 2, 28)
    assert add_months(date(2026, 3, 31), -1) == date(2026, 2, 28)


@pytest.mark.parametrize(
    "frequency,expected",
    [
        ("daily", date(2026, 3, 1)),
        ("weekly", date(2026, 3, 7)),
        ("monthly", date(2026, 3, 28)),
        ("quarterly", date(2026, 5, 28)),
        ("semi_annual", date(2026, 8, 28)),
        ("annual", date(2027, 2, 28)),
    ],
)
def test_next_due_date_for_each_frequency(frequency, expected):
    assert next_due_date(date(2026, 2, 28), frequency) == expected


def test_next_due_date_rejects_unknown_frequency():
    with pytest.raises(ValueError):
        next_due_date(date(2026, 1, 1), "hourly")


def test_as_utc_treats_naive_values_as_utc_and_converts_aware_values():
    naive = datetime(2026, 5, 1, 10, 0)
    assert as_utc(naive) == datetime(2026, 5, 1, 10, 0, tzinfo=UTC)

    offset = datetime(2026, 5, 1, 15, 30, tzinfo=UTC).astimezone(
        timezone(timedelta(hours=5, minutes=30))
    )
    assert as_utc(offset) == datetime(2026, 5, 1, 15, 30, tzinfo=UTC)


def test_hours_between_rounds_to_two_decimals():
    start = datetime(2026, 5, 1, 10, 0, tzinfo=UTC)
    end = datetime(2026, 5, 1, 12, 30, tzinfo=UTC)
    assert hours_between(start, end) == 2.5
    assert hours_between(start, start) == 0.0
