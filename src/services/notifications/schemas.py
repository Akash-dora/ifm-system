"""Response schemas and filter enums for the in-app notification centre."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

NotificationKind = Literal[
    "issue_created",
    "issue_status_changed",
    "work_order_assigned",
    "work_order_escalated",
    "booking_decided",
    "maintenance_due",
]
NotificationPriority = Literal["normal", "high", "critical"]


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: NotificationKind
    title: str
    message: str
    priority: NotificationPriority
    entity_type: str | None
    entity_id: int | None
    is_read: bool
    read_at: datetime | None
    created_at: datetime


class UnreadCountOut(BaseModel):
    unread: int
    high_priority_unread: int
    total: int


class ReadAllOut(BaseModel):
    marked_read: int
    unread: int


class MaintenanceRemindersOut(BaseModel):
    within_days: int
    window_end: date
    plans_scanned: int
    notifications_created: int
    duplicates_skipped: int
    overdue_plans: int
