"""Reusable resource-level authorization policies."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.exceptions import ForbiddenError, NotFoundError
from src.models import Booking, Issue, User, WorkOrder


def get_issue_with_access(db: Session, user: User, issue_id: int) -> Issue:
    """Allow admins, the reporter and the assigned technician to read an issue."""
    issue = db.get(Issue, issue_id)
    if issue is None:
        raise NotFoundError("Issue not found")
    if user.role == "admin" or issue.reporter_id == user.id:
        return issue
    if user.role == "technician":
        assigned = db.scalar(
            select(WorkOrder.id)
            .where(
                WorkOrder.issue_id == issue.id,
                WorkOrder.technician_id == user.id,
            )
            .limit(1)
        )
        if assigned is not None:
            return issue
    raise ForbiddenError("You do not have access to this issue")


def get_work_order_with_access(
    db: Session, user: User, work_order_id: int
) -> WorkOrder:
    """Allow admins and the assigned technician to read a work order."""
    work_order = db.get(WorkOrder, work_order_id)
    if work_order is None:
        raise NotFoundError("Work order not found")
    if user.role == "admin":
        return work_order
    if user.role == "technician" and work_order.technician_id == user.id:
        return work_order
    raise ForbiddenError("You do not have access to this work order")


def get_booking_with_access(db: Session, user: User, booking_id: int) -> Booking:
    """Allow admins and the booking owner to read a booking."""
    booking = db.get(Booking, booking_id)
    if booking is None:
        raise NotFoundError("Booking not found")
    if user.role == "admin" or booking.user_id == user.id:
        return booking
    raise ForbiddenError("You do not have access to this booking")
