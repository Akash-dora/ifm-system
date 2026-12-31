"""Business logic for complaints, work orders, SLA tracking and feedback."""

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.audit import record_audit
from src.authorization import get_issue_with_access, get_work_order_with_access
from src.config import get_settings
from src.exceptions import (
    BadRequestError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
)
from src.models import (
    Facility,
    Issue,
    IssueStatusHistory,
    User,
    WorkOrder,
    utc_now,
)
from src.services.issues.schemas import (
    FeedbackRequest,
    IssueCreate,
    ResolveRequest,
)
from src.services.notifications.service import (
    active_users_with_roles,
    notify_user,
    notify_users,
)
from src.time_utils import as_utc

ACTIVE_WORK_ORDER_STATUSES = ("assigned", "in_progress", "blocked")
CLOSED_ISSUE_STATUSES = ("resolved", "closed")

# Declarative work-order state machine: current status -> allowed next statuses.
WORK_ORDER_TRANSITIONS: dict[str, frozenset[str]] = {
    "assigned": frozenset({"in_progress"}),
    "in_progress": frozenset({"blocked", "resolved"}),
    "blocked": frozenset({"in_progress", "resolved"}),
    "resolved": frozenset({"closed"}),
    "closed": frozenset(),
}


def _truncate(text: str | None, length: int = 300) -> str | None:
    if text is None:
        return None
    return text[:length]


def _add_history(
    db: Session, issue_id: int, status: str, actor_id: int | None, note: str | None
) -> IssueStatusHistory:
    entry = IssueStatusHistory(
        issue_id=issue_id,
        status=status,
        changed_by=actor_id,
        note=_truncate(note),
    )
    db.add(entry)
    db.flush()
    return entry


def _get_issue_history(db: Session, issue_id: int) -> list[IssueStatusHistory]:
    return list(
        db.scalars(
            select(IssueStatusHistory)
            .where(IssueStatusHistory.issue_id == issue_id)
            .order_by(IssueStatusHistory.id)
        )
    )


def _get_work_order_for_issue(db: Session, issue_id: int) -> WorkOrder | None:
    return db.scalar(select(WorkOrder).where(WorkOrder.issue_id == issue_id))


def _ensure_transition(work_order: WorkOrder, target_status: str) -> None:
    """Raise a conflict when the work-order state machine forbids the move."""
    allowed = WORK_ORDER_TRANSITIONS.get(work_order.status, frozenset())
    if target_status not in allowed:
        raise ConflictError(
            f"Cannot move a work order from '{work_order.status}' "
            f"to '{target_status}'"
        )


# ---------------------------------------------------------------------------
# Issues
# ---------------------------------------------------------------------------


def get_issue(db: Session, issue_id: int) -> Issue:
    """Return an issue or raise 404."""
    issue = db.get(Issue, issue_id)
    if issue is None:
        raise NotFoundError("Issue not found")
    return issue


def create_issue(db: Session, actor: User, payload: IssueCreate) -> Issue:
    """Register a new complaint; it starts in ``open`` state."""
    if db.get(Facility, payload.facility_id) is None:
        raise NotFoundError("Facility not found")

    issue = Issue(
        reporter_id=actor.id,
        facility_id=payload.facility_id,
        category=payload.category,
        description=payload.description.strip(),
        urgency=payload.urgency,
        status="open",
    )
    db.add(issue)
    db.flush()
    _add_history(db, issue.id, "open", actor.id, "Issue reported")
    record_audit(
        db,
        actor.id,
        "issue.created",
        "issue",
        issue.id,
        f"{issue.ticket_number} category={issue.category} urgency={issue.urgency}",
    )
    notify_user(
        db,
        user_id=issue.reporter_id,
        kind="issue_created",
        title=f"Issue {issue.ticket_number} reported",
        message=(
            f"Your issue {issue.ticket_number} was reported in category "
            f"{issue.category} with {issue.urgency} urgency."
        ),
        entity_type="issue",
        entity_id=issue.id,
        event_key=f"issue_created:issue:{issue.id}",
    )
    db.commit()
    db.refresh(issue)
    return issue


def list_issues(
    db: Session,
    actor: User,
    status: str | None = None,
    facility_id: int | None = None,
    category: str | None = None,
    urgency: str | None = None,
) -> list[Issue]:
    """Scope issues by role: admins see all, members see own, technicians assigned."""
    statement = select(Issue).order_by(Issue.created_at.desc(), Issue.id.desc())
    if actor.role == "technician":
        statement = statement.join(WorkOrder, WorkOrder.issue_id == Issue.id).where(
            WorkOrder.technician_id == actor.id
        )
    elif actor.role != "admin":
        statement = statement.where(Issue.reporter_id == actor.id)

    if status is not None:
        statement = statement.where(Issue.status == status)
    if facility_id is not None:
        statement = statement.where(Issue.facility_id == facility_id)
    if category is not None:
        statement = statement.where(Issue.category == category)
    if urgency is not None:
        statement = statement.where(Issue.urgency == urgency)
    return list(db.scalars(statement))


def get_issue_detail(
    db: Session, actor: User, issue_id: int
) -> tuple[Issue, WorkOrder | None, list[IssueStatusHistory]]:
    """Return an issue with its work order and status history if readable."""
    issue = get_issue_with_access(db, actor, issue_id)
    return (
        issue,
        _get_work_order_for_issue(db, issue.id),
        _get_issue_history(db, issue.id),
    )


def list_issue_history(
    db: Session, actor: User, issue_id: int
) -> list[IssueStatusHistory]:
    """Return the status history of an issue the actor may read."""
    issue = get_issue_with_access(db, actor, issue_id)
    return _get_issue_history(db, issue.id)


def add_feedback(
    db: Session, actor: User, issue_id: int, payload: FeedbackRequest
) -> Issue:
    """Record the complainant's one-time rating for a resolved or closed issue."""
    issue = get_issue(db, issue_id)
    if issue.reporter_id != actor.id:
        raise ForbiddenError("Only the complainant can give feedback for this issue")
    if issue.status not in CLOSED_ISSUE_STATUSES:
        raise ConflictError("Feedback can only be given for resolved or closed issues")
    if issue.feedback_rating is not None:
        raise ConflictError("Feedback has already been submitted for this issue")

    issue.feedback_rating = payload.rating
    issue.feedback_comment = payload.comment.strip() if payload.comment else None
    issue.feedback_at = utc_now()
    record_audit(
        db,
        actor.id,
        "issue.feedback_submitted",
        "issue",
        issue.id,
        f"rating={payload.rating}",
    )
    db.commit()
    db.refresh(issue)
    return issue


# ---------------------------------------------------------------------------
# Work orders
# ---------------------------------------------------------------------------


def _get_work_order(db: Session, work_order_id: int) -> WorkOrder:
    work_order = db.get(WorkOrder, work_order_id)
    if work_order is None:
        raise NotFoundError("Work order not found")
    return work_order


def assign_work_order(
    db: Session,
    actor: User,
    issue_id: int,
    technician_id: int,
    priority: str | None,
    note: str | None,
) -> WorkOrder:
    """Convert an issue into a work order assigned to an active technician.

    The SLA due time is derived from the configured SLA for the chosen priority.
    """
    issue = get_issue(db, issue_id)
    if issue.status in CLOSED_ISSUE_STATUSES:
        raise ConflictError("Resolved or closed issues cannot be assigned")
    if _get_work_order_for_issue(db, issue.id) is not None:
        raise ConflictError("A work order already exists for this issue")

    technician = db.get(User, technician_id)
    if technician is None or technician.role != "technician":
        raise BadRequestError("Selected user is not a technician")
    if not technician.is_active:
        raise BadRequestError("Selected technician is inactive")

    effective_priority = priority or issue.urgency
    settings = get_settings()
    now = utc_now()
    due_at = now + timedelta(hours=settings.sla_hours[effective_priority])

    work_order = WorkOrder(
        issue_id=issue.id,
        technician_id=technician.id,
        priority=effective_priority,
        status="assigned",
        assigned_at=now,
        sla_due_at=due_at,
    )
    db.add(work_order)
    db.flush()
    issue.status = "assigned"
    default_note = (
        f"Assigned to technician #{technician.id} with {effective_priority} priority"
    )
    _sync_issue_status(db, issue, "assigned", actor, note or default_note)
    audit_details = (
        f"Issue #{issue.id} -> technician #{technician.id}, "
        f"priority={effective_priority}, due={due_at.isoformat()}"
    )
    record_audit(
        db,
        actor.id,
        "work_order.assigned",
        "work_order",
        work_order.id,
        audit_details,
    )
    notify_user(
        db,
        user_id=technician.id,
        kind="work_order_assigned",
        title=f"Work order {work_order.work_order_number} assigned",
        message=(
            f"You were assigned work order {work_order.work_order_number} for "
            f"issue {issue.ticket_number} with {effective_priority} priority; "
            f"SLA due {as_utc(due_at).isoformat()}."
        ),
        entity_type="work_order",
        entity_id=work_order.id,
        event_key=f"work_order_assigned:work_order:{work_order.id}",
    )
    db.commit()
    db.refresh(work_order)
    return work_order


def list_work_orders(
    db: Session,
    actor: User,
    status: str | None = None,
    priority: str | None = None,
    overdue_only: bool = False,
    technician_id: int | None = None,
) -> list[WorkOrder]:
    """Admins see every work order; technicians only see their assignments."""
    statement = select(WorkOrder).order_by(WorkOrder.sla_due_at, WorkOrder.id)
    if actor.role == "technician":
        statement = statement.where(WorkOrder.technician_id == actor.id)
    elif technician_id is not None:
        statement = statement.where(WorkOrder.technician_id == technician_id)
    if status is not None:
        statement = statement.where(WorkOrder.status == status)
    if priority is not None:
        statement = statement.where(WorkOrder.priority == priority)
    if overdue_only:
        statement = statement.where(
            WorkOrder.status.in_(ACTIVE_WORK_ORDER_STATUSES),
            WorkOrder.sla_due_at < utc_now(),
        )
    return list(db.scalars(statement))


def get_work_order(db: Session, actor: User, work_order_id: int) -> WorkOrder:
    """Return a work order the actor administers or is assigned to."""
    return get_work_order_with_access(db, actor, work_order_id)


def _sync_issue_status(
    db: Session, issue: Issue, status: str, actor: User, note: str | None
) -> IssueStatusHistory:
    """Mirror a work-order status on its issue, add history and notify the reporter."""
    issue.status = status
    entry = _add_history(db, issue.id, status, actor.id, note)
    note_text = note.strip() if note else None
    message = f"Your issue {issue.ticket_number} is now {status}."
    if note_text:
        message = f"{message} Note: {note_text}"
    notify_user(
        db,
        user_id=issue.reporter_id,
        kind="issue_status_changed",
        title=f"Issue {issue.ticket_number} status: {status}",
        message=message,
        entity_type="issue",
        entity_id=issue.id,
        event_key=f"issue_status_changed:issue:{issue.id}:history:{entry.id}",
    )
    return entry


def start_work_order(
    db: Session, actor: User, work_order_id: int, note: str | None
) -> WorkOrder:
    """Move a work order to ``in_progress`` (assigned or blocked -> in progress)."""
    work_order = get_work_order_with_access(db, actor, work_order_id)
    _ensure_transition(work_order, "in_progress")
    work_order.status = "in_progress"
    if work_order.started_at is None:
        work_order.started_at = utc_now()
    issue = get_issue(db, work_order.issue_id)
    _sync_issue_status(db, issue, "in_progress", actor, note or "Work started")
    record_audit(db, actor.id, "work_order.started", "work_order", work_order.id, note)
    db.commit()
    db.refresh(work_order)
    return work_order


def block_work_order(
    db: Session, actor: User, work_order_id: int, note: str | None
) -> WorkOrder:
    """Move an in-progress work order to ``blocked``; a reason is mandatory."""
    work_order = get_work_order_with_access(db, actor, work_order_id)
    _ensure_transition(work_order, "blocked")
    reason = (note or "").strip()
    if not reason:
        raise BadRequestError("A reason is required when blocking a work order")
    work_order.status = "blocked"
    issue = get_issue(db, work_order.issue_id)
    _sync_issue_status(db, issue, "blocked", actor, reason)
    record_audit(
        db, actor.id, "work_order.blocked", "work_order", work_order.id, reason
    )
    db.commit()
    db.refresh(work_order)
    return work_order


def resolve_work_order(
    db: Session, actor: User, work_order_id: int, payload: ResolveRequest
) -> WorkOrder:
    """Record completion details and move the work order and issue to ``resolved``."""
    work_order = get_work_order_with_access(db, actor, work_order_id)
    _ensure_transition(work_order, "resolved")
    now = utc_now()
    notes = payload.resolution_notes.strip()
    work_order.status = "resolved"
    work_order.resolved_at = now
    work_order.resolution_notes = notes
    work_order.time_spent_minutes = payload.time_spent_minutes
    work_order.parts_used = payload.parts_used.strip() if payload.parts_used else None
    issue = get_issue(db, work_order.issue_id)
    issue.resolved_at = now
    _sync_issue_status(db, issue, "resolved", actor, f"Resolved: {notes}")
    record_audit(
        db,
        actor.id,
        "work_order.resolved",
        "work_order",
        work_order.id,
        f"time_spent_minutes={payload.time_spent_minutes}",
    )
    db.commit()
    db.refresh(work_order)
    return work_order


def close_work_order(
    db: Session, actor: User, work_order_id: int, note: str | None
) -> WorkOrder:
    """Close a resolved work order after verification by the administrator."""
    work_order = get_work_order_with_access(db, actor, work_order_id)
    _ensure_transition(work_order, "closed")
    work_order.status = "closed"
    work_order.closed_at = utc_now()
    issue = get_issue(db, work_order.issue_id)
    _sync_issue_status(db, issue, "closed", actor, note or "Closed after verification")
    record_audit(db, actor.id, "work_order.closed", "work_order", work_order.id, note)
    db.commit()
    db.refresh(work_order)
    return work_order


def escalate_overdue_work_orders(db: Session, actor: User) -> list[WorkOrder]:
    """Escalate active work orders whose SLA due time has passed.

    Only work orders that have not been escalated before are returned, so the
    operation is idempotent when called repeatedly.
    """
    now = utc_now()
    overdue = list(
        db.scalars(
            select(WorkOrder)
            .where(
                WorkOrder.status.in_(ACTIVE_WORK_ORDER_STATUSES),
                WorkOrder.sla_due_at < now,
                WorkOrder.escalated_at.is_(None),
            )
            .order_by(WorkOrder.sla_due_at)
        )
    )
    admins = active_users_with_roles(db, ("admin",))
    for work_order in overdue:
        work_order.escalated_at = now
        work_order.escalation_level += 1
        due_text = as_utc(work_order.sla_due_at).isoformat()
        record_audit(
            db,
            actor.id,
            "work_order.escalated",
            "work_order",
            work_order.id,
            f"level={work_order.escalation_level} due={due_text}",
        )
        issue = db.get(Issue, work_order.issue_id)
        ticket_number = (
            issue.ticket_number
            if issue is not None
            else f"IFM-{work_order.issue_id:06d}"
        )
        recipients = list(admins)
        technician = db.get(User, work_order.technician_id)
        if technician is not None and technician.is_active:
            recipients.append(technician)
        notify_users(
            db,
            recipients,
            kind="work_order_escalated",
            title=(
                f"Work order {work_order.work_order_number} escalated "
                f"(level {work_order.escalation_level})"
            ),
            message=(
                f"Work order {work_order.work_order_number} for issue "
                f"{ticket_number} ({work_order.priority} priority) is overdue; "
                f"SLA due {due_text}. Escalated to level "
                f"{work_order.escalation_level}."
            ),
            priority="high",
            entity_type="work_order",
            entity_id=work_order.id,
            event_key=(
                f"work_order_escalated:work_order:{work_order.id}:"
                f"level:{work_order.escalation_level}"
            ),
        )
    if overdue:
        db.commit()
        for work_order in overdue:
            db.refresh(work_order)
    return overdue
