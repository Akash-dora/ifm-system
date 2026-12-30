"""Request and response schemas for issues and work orders."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

IssueCategory = Literal[
    "electrical",
    "plumbing",
    "civil",
    "hvac",
    "mechanical",
    "lift",
    "fire_safety",
    "other",
]
Urgency = Literal["low", "medium", "high"]
Priority = Literal["low", "medium", "high", "critical"]
IssueStatus = Literal[
    "open", "assigned", "in_progress", "blocked", "resolved", "closed"
]
WorkOrderStatus = Literal["assigned", "in_progress", "blocked", "resolved", "closed"]


class IssueCreate(BaseModel):
    facility_id: int = Field(gt=0)
    category: IssueCategory
    description: str = Field(min_length=5, max_length=2000)
    urgency: Urgency = "medium"


class IssueOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    ticket_number: str
    reporter_id: int
    facility_id: int
    category: IssueCategory
    description: str
    urgency: Urgency
    status: IssueStatus
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None
    feedback_rating: int | None
    feedback_comment: str | None
    feedback_at: datetime | None


class WorkOrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    work_order_number: str
    issue_id: int
    technician_id: int
    priority: Priority
    status: WorkOrderStatus
    assigned_at: datetime
    sla_due_at: datetime
    started_at: datetime | None
    resolved_at: datetime | None
    closed_at: datetime | None
    resolution_notes: str | None
    time_spent_minutes: int | None
    parts_used: str | None
    escalated_at: datetime | None
    escalation_level: int
    sla_breached: bool
    created_at: datetime
    updated_at: datetime


class IssueHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    status: IssueStatus
    changed_by: int | None
    note: str | None
    changed_at: datetime


class IssueDetailOut(IssueOut):
    work_order: WorkOrderOut | None = None
    history: list[IssueHistoryOut] = Field(default_factory=list)


class AssignRequest(BaseModel):
    technician_id: int = Field(gt=0)
    priority: Priority | None = None
    note: str | None = Field(default=None, max_length=300)


class WorkOrderNoteRequest(BaseModel):
    note: str | None = Field(default=None, max_length=300)


class ResolveRequest(BaseModel):
    resolution_notes: str = Field(min_length=3, max_length=1000)
    time_spent_minutes: int | None = Field(default=None, ge=0, le=100_000)
    parts_used: str | None = Field(default=None, max_length=500)


class FeedbackRequest(BaseModel):
    rating: int = Field(ge=1, le=5)
    comment: str | None = Field(default=None, max_length=500)
