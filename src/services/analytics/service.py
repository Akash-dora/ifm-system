"""Aggregation queries that power dashboards and operational reports."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.models import (
    Asset,
    Booking,
    Facility,
    Issue,
    MaintenancePlan,
    Notification,
    WorkOrder,
    utc_now,
)
from src.services.analytics.schemas import (
    AssetsAnalyticsOut,
    CountItem,
    FacilitiesAnalyticsOut,
    FacilityBookingStat,
    IssuesAnalyticsOut,
    OverviewOut,
    WorkOrdersAnalyticsOut,
)
from src.time_utils import hours_between

ISSUE_STATUSES = ("open", "assigned", "in_progress", "blocked", "resolved", "closed")
ISSUE_CATEGORIES = (
    "electrical",
    "plumbing",
    "civil",
    "hvac",
    "mechanical",
    "lift",
    "fire_safety",
    "other",
)
URGENCIES = ("low", "medium", "high")
WORK_ORDER_STATUSES = ("assigned", "in_progress", "blocked", "resolved", "closed")
PRIORITIES = ("low", "medium", "high", "critical")
FACILITY_STATUSES = ("available", "under_maintenance", "closed")
BOOKING_STATUSES = ("pending", "approved", "rejected", "cancelled")
ASSET_TYPES = (
    "electrical",
    "plumbing",
    "civil",
    "hvac",
    "mechanical",
    "lift",
    "fire_safety",
    "furniture",
    "it_equipment",
    "other",
)
ASSET_STATUSES = ("in_service", "under_maintenance", "retired")
ACTIVE_WORK_ORDER_STATUSES = ("assigned", "in_progress", "blocked")


# ---------------------------------------------------------------------------
# Low-level counting helpers
# ---------------------------------------------------------------------------


def _count(db: Session, model, *conditions) -> int:
    statement = select(func.count()).select_from(model).where(*conditions)
    return db.scalar(statement) or 0


def _grouped_counts(
    db: Session, model, column, labels: tuple[str, ...], *conditions
) -> list[CountItem]:
    rows = db.execute(
        select(column, func.count())
        .select_from(model)
        .where(*conditions)
        .group_by(column)
    ).all()
    raw = {label: count for label, count in rows}
    return [CountItem(label=label, count=raw.get(label, 0)) for label in labels]


def _grouped_text_counts(db: Session, model, column, *conditions) -> list[CountItem]:
    rows = db.execute(
        select(column, func.count())
        .select_from(model)
        .where(*conditions)
        .group_by(column)
        .order_by(func.count().desc(), column)
    ).all()
    return [CountItem(label=label, count=count) for label, count in rows]


def _average(values: list[float]) -> float | None:
    if not values:
        return None
    return round(sum(values) / len(values), 2)


def _pending_maintenance_counts(db: Session) -> tuple[int, int]:
    today = utc_now().date()
    active = MaintenancePlan.is_active.is_(True)
    due = _count(db, MaintenancePlan, active, MaintenancePlan.next_due_date <= today)
    overdue = _count(db, MaintenancePlan, active, MaintenancePlan.next_due_date < today)
    return due, overdue


def _overdue_work_order_filters(now) -> tuple:
    """Conditions shared by every 'overdue work order' count."""
    return (
        WorkOrder.status.in_(ACTIVE_WORK_ORDER_STATUSES),
        WorkOrder.sla_due_at < now,
    )


def _average_resolution_hours(db: Session) -> float | None:
    rows = db.execute(
        select(Issue.created_at, Issue.resolved_at).where(
            Issue.resolved_at.is_not(None)
        )
    ).all()
    return _average([hours_between(created, resolved) for created, resolved in rows])


def _average_response_hours(db: Session) -> float | None:
    rows = db.execute(
        select(Issue.created_at, WorkOrder.assigned_at).join(
            WorkOrder, WorkOrder.issue_id == Issue.id
        )
    ).all()
    return _average([hours_between(created, assigned) for created, assigned in rows])


def _average_feedback_rating(db: Session) -> float | None:
    value = db.scalar(
        select(func.avg(Issue.feedback_rating)).where(
            Issue.feedback_rating.is_not(None)
        )
    )
    return round(float(value), 2) if value is not None else None


# ---------------------------------------------------------------------------
# Public reporting functions
# ---------------------------------------------------------------------------


def get_overview(db: Session) -> OverviewOut:
    """Headline KPIs across facilities, bookings, issues, work orders and assets.

    Also includes system-wide notification load for the administrator dashboard.
    """
    now = utc_now()
    issues_total = _count(db, Issue)
    issues_resolved = _count(db, Issue, Issue.status == "resolved")
    issues_closed = _count(db, Issue, Issue.status == "closed")
    plans_active = _count(db, MaintenancePlan, MaintenancePlan.is_active.is_(True))
    plans_due, plans_overdue = _pending_maintenance_counts(db)

    return OverviewOut(
        facilities_total=_count(db, Facility),
        facilities_available=_count(db, Facility, Facility.status == "available"),
        facilities_under_maintenance=_count(
            db, Facility, Facility.status == "under_maintenance"
        ),
        bookings_total=_count(db, Booking),
        bookings_pending=_count(db, Booking, Booking.status == "pending"),
        bookings_approved=_count(db, Booking, Booking.status == "approved"),
        issues_total=issues_total,
        issues_open=issues_total - issues_resolved - issues_closed,
        issues_resolved=issues_resolved,
        issues_closed=issues_closed,
        work_orders_total=_count(db, WorkOrder),
        work_orders_overdue=_count(db, WorkOrder, *_overdue_work_order_filters(now)),
        avg_response_hours=_average_response_hours(db),
        avg_resolution_hours=_average_resolution_hours(db),
        avg_feedback_rating=_average_feedback_rating(db),
        assets_total=_count(db, Asset),
        assets_under_maintenance=_count(db, Asset, Asset.status == "under_maintenance"),
        maintenance_plans_active=plans_active,
        maintenance_plans_due=plans_due,
        maintenance_plans_overdue=plans_overdue,
        notifications_total=_count(db, Notification),
        notifications_unread=_count(db, Notification, Notification.is_read.is_(False)),
        notifications_high_priority_unread=_count(
            db,
            Notification,
            Notification.is_read.is_(False),
            Notification.priority.in_(("high", "critical")),
        ),
    )


def get_issue_analytics(db: Session) -> IssuesAnalyticsOut:
    """Complaint volumes by status, category and urgency plus quality metrics."""
    return IssuesAnalyticsOut(
        total=_count(db, Issue),
        by_status=_grouped_counts(db, Issue, Issue.status, ISSUE_STATUSES),
        by_category=_grouped_counts(db, Issue, Issue.category, ISSUE_CATEGORIES),
        by_urgency=_grouped_counts(db, Issue, Issue.urgency, URGENCIES),
        avg_resolution_hours=_average_resolution_hours(db),
        avg_feedback_rating=_average_feedback_rating(db),
    )


def get_work_order_analytics(db: Session) -> WorkOrdersAnalyticsOut:
    """Work-order volumes, SLA breaches and escalation counts."""
    now = utc_now()
    avg_minutes = db.scalar(
        select(func.avg(WorkOrder.time_spent_minutes)).where(
            WorkOrder.time_spent_minutes.is_not(None)
        )
    )
    return WorkOrdersAnalyticsOut(
        total=_count(db, WorkOrder),
        by_status=_grouped_counts(db, WorkOrder, WorkOrder.status, WORK_ORDER_STATUSES),
        by_priority=_grouped_counts(db, WorkOrder, WorkOrder.priority, PRIORITIES),
        overdue=_count(db, WorkOrder, *_overdue_work_order_filters(now)),
        escalated=_count(db, WorkOrder, WorkOrder.escalation_level > 0),
        avg_time_spent_minutes=(
            round(float(avg_minutes), 2) if avg_minutes is not None else None
        ),
    )


def get_facility_analytics(db: Session) -> FacilitiesAnalyticsOut:
    """Facility distribution, booking outcomes and most-booked facilities."""
    rows = db.execute(
        select(
            Facility.id,
            Facility.name,
            Booking.start_time,
            Booking.end_time,
        )
        .join(Booking, Booking.facility_id == Facility.id)
        .where(Booking.status == "approved")
    ).all()

    stats: dict[int, FacilityBookingStat] = {}
    for facility_id, facility_name, start_time, end_time in rows:
        stat = stats.get(facility_id)
        if stat is None:
            stat = FacilityBookingStat(
                facility_id=facility_id,
                facility_name=facility_name,
                approved_bookings=0,
                approved_hours=0.0,
            )
            stats[facility_id] = stat
        stat.approved_bookings += 1
        stat.approved_hours += hours_between(start_time, end_time)
    for stat in stats.values():
        stat.approved_hours = round(stat.approved_hours, 2)

    top_facilities = sorted(
        stats.values(),
        key=lambda item: (
            -item.approved_bookings,
            -item.approved_hours,
            item.facility_name,
        ),
    )[:5]

    return FacilitiesAnalyticsOut(
        by_status=_grouped_counts(db, Facility, Facility.status, FACILITY_STATUSES),
        by_building=_grouped_text_counts(db, Facility, Facility.building),
        bookings_by_status=_grouped_counts(
            db, Booking, Booking.status, BOOKING_STATUSES
        ),
        top_facilities=top_facilities,
    )


def get_asset_analytics(db: Session) -> AssetsAnalyticsOut:
    """Asset distribution by type/status and preventive-maintenance backlog."""
    plans_due, plans_overdue = _pending_maintenance_counts(db)
    return AssetsAnalyticsOut(
        total=_count(db, Asset),
        by_type=_grouped_counts(db, Asset, Asset.asset_type, ASSET_TYPES),
        by_status=_grouped_counts(db, Asset, Asset.status, ASSET_STATUSES),
        maintenance_due=plans_due,
        maintenance_overdue=plans_overdue,
    )
