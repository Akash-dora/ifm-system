"""Date arithmetic for preventive-maintenance frequencies."""

import calendar
from datetime import date, timedelta

FREQUENCY_MONTHS: dict[str, int] = {
    "monthly": 1,
    "quarterly": 3,
    "semi_annual": 6,
    "annual": 12,
}


def add_months(day: date, months: int) -> date:
    """Add calendar months, clamping to the last valid day of the target month."""
    month_index = day.month - 1 + months
    year = day.year + month_index // 12
    month = month_index % 12 + 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(day.day, last_day))


def next_due_date(current: date, frequency: str) -> date:
    """Return the next due date after ``current`` for a maintenance frequency."""
    if frequency == "daily":
        return current + timedelta(days=1)
    if frequency == "weekly":
        return current + timedelta(days=7)
    if frequency in FREQUENCY_MONTHS:
        return add_months(current, FREQUENCY_MONTHS[frequency])
    raise ValueError(f"Unsupported maintenance frequency: {frequency}")
