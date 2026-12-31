"""HTTP routes for the in-app notification centre."""

from typing import Annotated

from fastapi import APIRouter, Query

from src.dependencies import AdminUser, CurrentUser, DbSession
from src.services.notifications import service
from src.services.notifications.schemas import (
    MaintenanceRemindersOut,
    NotificationKind,
    NotificationOut,
    NotificationPriority,
    ReadAllOut,
    UnreadCountOut,
)

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("", response_model=list[NotificationOut])
def list_notifications(
    current_user: CurrentUser,
    db: DbSession,
    unread_only: bool = False,
    kind: NotificationKind | None = None,
    priority: NotificationPriority | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[NotificationOut]:
    """List the caller's notifications, newest first."""
    notifications = service.list_notifications(
        db,
        current_user,
        unread_only=unread_only,
        kind=kind,
        priority=priority,
        limit=limit,
    )
    return [NotificationOut.model_validate(item) for item in notifications]


@router.get("/unread-count", response_model=UnreadCountOut)
def get_unread_count(current_user: CurrentUser, db: DbSession) -> UnreadCountOut:
    """Return unread, high-priority unread and total counts for the caller."""
    return service.get_unread_count(db, current_user)


@router.post("/read-all", response_model=ReadAllOut)
def mark_all_notifications_read(current_user: CurrentUser, db: DbSession) -> ReadAllOut:
    """Mark every unread notification owned by the caller as read."""
    return service.mark_all_notifications_read(db, current_user)


@router.post("/maintenance-reminders", response_model=MaintenanceRemindersOut)
def run_maintenance_reminders(
    admin: AdminUser,
    db: DbSession,
    within_days: Annotated[int | None, Query(ge=0, le=30)] = None,
) -> MaintenanceRemindersOut:
    """Run the maintenance reminder sweep (administrators only)."""
    return service.send_maintenance_reminders(db, admin, within_days=within_days)


@router.post("/{notification_id}/read", response_model=NotificationOut)
def mark_notification_read(
    notification_id: int, current_user: CurrentUser, db: DbSession
) -> NotificationOut:
    """Mark one of the caller's notifications as read."""
    return NotificationOut.model_validate(
        service.mark_notification_read(db, current_user, notification_id)
    )
