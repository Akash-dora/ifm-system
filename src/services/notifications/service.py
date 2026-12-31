"""Business logic for the in-app notification centre and reminder sweeps."""

from collections.abc import Iterable
from datetime import timedelta

from sqlalchemy import event, func, select, update
from sqlalchemy.orm import Session

from src.audit import record_audit
from src.config import get_settings
from src.exceptions import NotFoundError
from src.models import Asset, MaintenancePlan, Notification, User, utc_now
from src.services.notifications.schemas import (
    MaintenanceRemindersOut,
    ReadAllOut,
    UnreadCountOut,
)

TITLE_MAX_LENGTH = 150
MESSAGE_MAX_LENGTH = 500
MIN_LOOKAHEAD_DAYS = 0
MAX_LOOKAHEAD_DAYS = 30

_DEDUPE_SET_KEY = "notification_dedupe_keys"
HIGH_PRIORITIES = ("high", "critical")


@event.listens_for(Session, "after_commit")
def _clear_staged_keys_after_commit(session: Session) -> None:
    session.info.pop(_DEDUPE_SET_KEY, None)


@event.listens_for(Session, "after_rollback")
def _clear_staged_keys_after_rollback(session: Session) -> None:
    session.info.pop(_DEDUPE_SET_KEY, None)


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------


def _count(db: Session, *conditions) -> int:
    statement = select(func.count()).select_from(Notification).where(*conditions)
    return db.scalar(statement) or 0


def _scoped_dedupe_key(event_key: str, user_id: int) -> str:
    return f"{event_key}:user:{user_id}"


def _staged_dedupe_keys(db: Session) -> set[str]:
    keys = db.info.get(_DEDUPE_SET_KEY)
    if keys is None:
        keys = set()
        db.info[_DEDUPE_SET_KEY] = keys
    return keys


def _dedupe_key_exists(db: Session, scoped_key: str) -> bool:
    """Check pending rows first (the session uses ``autoflush=False``) then the DB."""
    if scoped_key in _staged_dedupe_keys(db):
        return True
    statement = select(Notification.id).where(Notification.dedupe_key == scoped_key)
    return db.scalar(statement) is not None


# ---------------------------------------------------------------------------
# Internal staging helpers (not exposed as routes)
# ---------------------------------------------------------------------------


def notify_user(
    db: Session,
    *,
    user_id: int,
    kind: str,
    title: str,
    message: str,
    priority: str = "normal",
    entity_type: str | None = None,
    entity_id: int | None = None,
    event_key: str | None = None,
) -> Notification | None:
    """Stage one in-app notification on ``db`` without committing.

    Returns ``None`` when the recipient is missing or inactive, or when the
    event was already staged/recorded for that recipient.
    """
    recipient = db.get(User, user_id)
    if recipient is None or not recipient.is_active:
        return None

    scoped_key: str | None = None
    if event_key is not None:
        scoped_key = _scoped_dedupe_key(event_key, user_id)
        if _dedupe_key_exists(db, scoped_key):
            return None

    notification = Notification(
        user_id=user_id,
        kind=kind,
        title=title[:TITLE_MAX_LENGTH],
        message=message[:MESSAGE_MAX_LENGTH],
        priority=priority,
        entity_type=entity_type,
        entity_id=entity_id,
        is_read=False,
        dedupe_key=scoped_key,
    )
    db.add(notification)
    if scoped_key is not None:
        _staged_dedupe_keys(db).add(scoped_key)
    return notification


def notify_users(
    db: Session,
    recipients: Iterable[User],
    *,
    kind: str,
    title: str,
    message: str,
    priority: str = "normal",
    entity_type: str | None = None,
    entity_id: int | None = None,
    event_key: str | None = None,
) -> list[Notification]:
    """Stage the same notification for each recipient; return created rows only."""
    created: list[Notification] = []
    seen: set[int] = set()
    for recipient in recipients:
        if recipient.id in seen:
            continue
        seen.add(recipient.id)
        notification = notify_user(
            db,
            user_id=recipient.id,
            kind=kind,
            title=title,
            message=message,
            priority=priority,
            entity_type=entity_type,
            entity_id=entity_id,
            event_key=event_key,
        )
        if notification is not None:
            created.append(notification)
    return created


def active_users_with_roles(db: Session, roles: tuple[str, ...]) -> list[User]:
    """Return active users holding one of ``roles`` ordered by id."""
    statement = (
        select(User)
        .where(User.is_active.is_(True), User.role.in_(roles))
        .order_by(User.id)
    )
    return list(db.scalars(statement))


# ---------------------------------------------------------------------------
# User-scoped inbox
# ---------------------------------------------------------------------------


def list_notifications(
    db: Session,
    actor: User,
    *,
    unread_only: bool = False,
    kind: str | None = None,
    priority: str | None = None,
    limit: int = 50,
) -> list[Notification]:
    """Return the caller's notifications, newest first, at most ``limit`` rows."""
    statement = select(Notification).where(Notification.user_id == actor.id)
    if unread_only:
        statement = statement.where(Notification.is_read.is_(False))
    if kind is not None:
        statement = statement.where(Notification.kind == kind)
    if priority is not None:
        statement = statement.where(Notification.priority == priority)
    statement = statement.order_by(
        Notification.created_at.desc(), Notification.id.desc()
    ).limit(limit)
    return list(db.scalars(statement))


def get_unread_count(db: Session, actor: User) -> UnreadCountOut:
    """Return unread, high-priority unread and total counts for the caller."""
    owner = Notification.user_id == actor.id
    unread = Notification.is_read.is_(False)
    return UnreadCountOut(
        unread=_count(db, owner, unread),
        high_priority_unread=_count(
            db, owner, unread, Notification.priority.in_(HIGH_PRIORITIES)
        ),
        total=_count(db, owner),
    )


def mark_notification_read(
    db: Session, actor: User, notification_id: int
) -> Notification:
    """Mark one notification owned by the caller as read (idempotent)."""
    notification = db.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.user_id == actor.id,
        )
    )
    if notification is None:
        raise NotFoundError("Notification not found")
    if not notification.is_read:
        notification.is_read = True
        notification.read_at = utc_now()
        db.commit()
        db.refresh(notification)
    return notification


def mark_all_notifications_read(db: Session, actor: User) -> ReadAllOut:
    """Mark every unread notification owned by the caller as read."""
    result = db.execute(
        update(Notification)
        .where(
            Notification.user_id == actor.id,
            Notification.is_read.is_(False),
        )
        .values(is_read=True, read_at=utc_now())
    )
    marked_read = result.rowcount or 0
    db.commit()
    remaining_unread = get_unread_count(db, actor).unread
    return ReadAllOut(marked_read=marked_read, unread=remaining_unread)


# ---------------------------------------------------------------------------
# Maintenance reminder sweep
# ---------------------------------------------------------------------------


def _resolve_within_days(within_days: int | None) -> int:
    if within_days is not None:
        return within_days
    configured = get_settings().reminder_lookahead_days
    return min(MAX_LOOKAHEAD_DAYS, max(MIN_LOOKAHEAD_DAYS, configured))


def _reminder_message(asset: Asset | None, plan: MaintenancePlan, overdue: bool) -> str:
    asset_name = asset.name if asset is not None else "Unknown asset"
    asset_code = asset.asset_code if asset is not None else f"AST-{plan.asset_id:06d}"
    due_date = plan.next_due_date.isoformat()
    if overdue:
        return (
            f"Maintenance task '{plan.task_name}' for {asset_name} ({asset_code}) "
            f"was due on {due_date} and is overdue."
        )
    return (
        f"Maintenance task '{plan.task_name}' for {asset_name} ({asset_code}) "
        f"is due on {due_date}."
    )


def send_maintenance_reminders(
    db: Session, actor: User, within_days: int | None = None
) -> MaintenanceRemindersOut:
    """Notify active admins and technicians about due or overdue plans.

    One call is one transaction: notifications and the audit row commit together.
    The dedupe key includes the plan's next due date so repeated sweeps for the
    same date are skipped while a completed/rescheduled plan triggers fresh rows.
    """
    effective_days = _resolve_within_days(within_days)
    today = utc_now().date()
    window_end = today + timedelta(days=effective_days)
    plan_rows = db.execute(
        select(MaintenancePlan, Asset)
        .join(Asset, MaintenancePlan.asset_id == Asset.id)
        .where(
            MaintenancePlan.is_active.is_(True),
            Asset.status != "retired",
            MaintenancePlan.next_due_date <= window_end,
        )
        .order_by(MaintenancePlan.next_due_date, MaintenancePlan.id)
    ).all()
    recipients = active_users_with_roles(db, ("admin", "technician"))

    notifications_created = 0
    duplicates_skipped = 0
    overdue_plans = 0
    for plan, asset in plan_rows:
        overdue = plan.next_due_date < today
        if overdue:
            overdue_plans += 1
        created = notify_users(
            db,
            recipients,
            kind="maintenance_due",
            title=(
                f"Overdue maintenance: {plan.task_name}"
                if overdue
                else f"Upcoming maintenance: {plan.task_name}"
            ),
            message=_reminder_message(asset, plan, overdue),
            priority="high" if overdue else "normal",
            entity_type="maintenance_plan",
            entity_id=plan.id,
            event_key=(
                f"maintenance_due:maintenance_plan:{plan.id}:"
                f"next_due:{plan.next_due_date.isoformat()}"
            ),
        )
        notifications_created += len(created)
        duplicates_skipped += len(recipients) - len(created)

    record_audit(
        db,
        actor.id,
        "notifications.maintenance_reminders",
        "notification",
        None,
        (
            f"within_days={effective_days} plans={len(plan_rows)} "
            f"created={notifications_created} duplicates={duplicates_skipped}"
        ),
    )
    db.commit()
    return MaintenanceRemindersOut(
        within_days=effective_days,
        window_end=window_end,
        plans_scanned=len(plan_rows),
        notifications_created=notifications_created,
        duplicates_skipped=duplicates_skipped,
        overdue_plans=overdue_plans,
    )
