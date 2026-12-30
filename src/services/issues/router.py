"""HTTP routes for issues (complaints) and work orders."""

from typing import Annotated

from fastapi import APIRouter, Query, status

from src.dependencies import AdminOrTechnician, AdminUser, CurrentUser, DbSession
from src.models import Issue, IssueStatusHistory, WorkOrder
from src.services.issues import service
from src.services.issues.schemas import (
    AssignRequest,
    FeedbackRequest,
    IssueCategory,
    IssueCreate,
    IssueDetailOut,
    IssueHistoryOut,
    IssueOut,
    IssueStatus,
    Priority,
    ResolveRequest,
    Urgency,
    WorkOrderNoteRequest,
    WorkOrderOut,
    WorkOrderStatus,
)

issues_router = APIRouter(prefix="/issues", tags=["issues"])
work_orders_router = APIRouter(prefix="/work-orders", tags=["work-orders"])


def _detail_response(
    issue: Issue,
    work_order: WorkOrder | None,
    history: list[IssueStatusHistory],
) -> IssueDetailOut:
    base = IssueOut.model_validate(issue)
    return IssueDetailOut(
        **base.model_dump(),
        work_order=WorkOrderOut.model_validate(work_order) if work_order else None,
        history=[IssueHistoryOut.model_validate(entry) for entry in history],
    )


@issues_router.post("", response_model=IssueOut, status_code=status.HTTP_201_CREATED)
def create_issue(
    payload: IssueCreate, current_user: CurrentUser, db: DbSession
) -> IssueOut:
    """Register a maintenance complaint."""
    return IssueOut.model_validate(service.create_issue(db, current_user, payload))


@issues_router.get("", response_model=list[IssueOut])
def list_issues(
    current_user: CurrentUser,
    db: DbSession,
    issue_status: Annotated[IssueStatus | None, Query(alias="status")] = None,
    facility_id: Annotated[int | None, Query(ge=1)] = None,
    category: IssueCategory | None = None,
    urgency: Urgency | None = None,
) -> list[IssueOut]:
    """List issues visible to the caller."""
    issues = service.list_issues(
        db,
        current_user,
        status=issue_status,
        facility_id=facility_id,
        category=category,
        urgency=urgency,
    )
    return [IssueOut.model_validate(issue) for issue in issues]


@issues_router.get("/{issue_id}", response_model=IssueDetailOut)
def get_issue(
    issue_id: int, current_user: CurrentUser, db: DbSession
) -> IssueDetailOut:
    """Return an issue with its work order and status history."""
    issue, work_order, history = service.get_issue_detail(db, current_user, issue_id)
    return _detail_response(issue, work_order, history)


@issues_router.get("/{issue_id}/history", response_model=list[IssueHistoryOut])
def get_issue_history(
    issue_id: int, current_user: CurrentUser, db: DbSession
) -> list[IssueHistoryOut]:
    """Return the status-change history of an issue."""
    history = service.list_issue_history(db, current_user, issue_id)
    return [IssueHistoryOut.model_validate(entry) for entry in history]


@issues_router.post(
    "/{issue_id}/assign",
    response_model=WorkOrderOut,
    status_code=status.HTTP_201_CREATED,
)
def assign_issue(
    issue_id: int,
    payload: AssignRequest,
    admin: AdminUser,
    db: DbSession,
) -> WorkOrderOut:
    """Convert an issue into a work order assigned to a technician."""
    work_order = service.assign_work_order(
        db,
        admin,
        issue_id,
        technician_id=payload.technician_id,
        priority=payload.priority,
        note=payload.note,
    )
    return WorkOrderOut.model_validate(work_order)


@issues_router.post("/{issue_id}/feedback", response_model=IssueOut)
def submit_feedback(
    issue_id: int,
    payload: FeedbackRequest,
    current_user: CurrentUser,
    db: DbSession,
) -> IssueOut:
    """Submit the complainant's one-time rating for a resolved issue."""
    issue = service.add_feedback(db, current_user, issue_id, payload)
    return IssueOut.model_validate(issue)


@work_orders_router.get("", response_model=list[WorkOrderOut])
def list_work_orders(
    current_user: AdminOrTechnician,
    db: DbSession,
    work_order_status: Annotated[WorkOrderStatus | None, Query(alias="status")] = None,
    priority: Priority | None = None,
    overdue_only: bool = False,
    technician_id: Annotated[int | None, Query(ge=1)] = None,
) -> list[WorkOrderOut]:
    """List work orders (all for admins, own assignments for technicians)."""
    work_orders = service.list_work_orders(
        db,
        current_user,
        status=work_order_status,
        priority=priority,
        overdue_only=overdue_only,
        technician_id=technician_id,
    )
    return [WorkOrderOut.model_validate(work_order) for work_order in work_orders]


@work_orders_router.post("/escalate-overdue", response_model=list[WorkOrderOut])
def escalate_overdue(admin: AdminUser, db: DbSession) -> list[WorkOrderOut]:
    """Escalate all active work orders whose SLA due time has passed."""
    work_orders = service.escalate_overdue_work_orders(db, admin)
    return [WorkOrderOut.model_validate(work_order) for work_order in work_orders]


@work_orders_router.get("/{work_order_id}", response_model=WorkOrderOut)
def get_work_order(
    work_order_id: int, current_user: AdminOrTechnician, db: DbSession
) -> WorkOrderOut:
    """Return a single work order."""
    work_order = service.get_work_order(db, current_user, work_order_id)
    return WorkOrderOut.model_validate(work_order)


@work_orders_router.post("/{work_order_id}/start", response_model=WorkOrderOut)
def start_work_order(
    work_order_id: int,
    current_user: AdminOrTechnician,
    db: DbSession,
    payload: WorkOrderNoteRequest | None = None,
) -> WorkOrderOut:
    """Start work on an assigned or blocked work order."""
    work_order = service.start_work_order(
        db, current_user, work_order_id, payload.note if payload else None
    )
    return WorkOrderOut.model_validate(work_order)


@work_orders_router.post("/{work_order_id}/block", response_model=WorkOrderOut)
def block_work_order(
    work_order_id: int,
    payload: WorkOrderNoteRequest,
    current_user: AdminOrTechnician,
    db: DbSession,
) -> WorkOrderOut:
    """Block an in-progress work order with a mandatory reason."""
    work_order = service.block_work_order(db, current_user, work_order_id, payload.note)
    return WorkOrderOut.model_validate(work_order)


@work_orders_router.post("/{work_order_id}/resolve", response_model=WorkOrderOut)
def resolve_work_order(
    work_order_id: int,
    payload: ResolveRequest,
    current_user: AdminOrTechnician,
    db: DbSession,
) -> WorkOrderOut:
    """Resolve a work order with completion notes."""
    work_order = service.resolve_work_order(db, current_user, work_order_id, payload)
    return WorkOrderOut.model_validate(work_order)


@work_orders_router.post("/{work_order_id}/close", response_model=WorkOrderOut)
def close_work_order(
    work_order_id: int,
    admin: AdminUser,
    db: DbSession,
    payload: WorkOrderNoteRequest | None = None,
) -> WorkOrderOut:
    """Close a resolved work order after verification."""
    work_order = service.close_work_order(
        db, admin, work_order_id, payload.note if payload else None
    )
    return WorkOrderOut.model_validate(work_order)
