"""Response schemas for dashboard and analytics endpoints."""

from pydantic import BaseModel


class CountItem(BaseModel):
    label: str
    count: int


class OverviewOut(BaseModel):
    facilities_total: int
    facilities_available: int
    facilities_under_maintenance: int
    bookings_total: int
    bookings_pending: int
    bookings_approved: int
    issues_total: int
    issues_open: int
    issues_resolved: int
    issues_closed: int
    work_orders_total: int
    work_orders_overdue: int
    avg_response_hours: float | None
    avg_resolution_hours: float | None
    avg_feedback_rating: float | None
    assets_total: int
    assets_under_maintenance: int
    maintenance_plans_active: int
    maintenance_plans_due: int
    maintenance_plans_overdue: int
    notifications_total: int
    notifications_unread: int
    notifications_high_priority_unread: int


class IssuesAnalyticsOut(BaseModel):
    total: int
    by_status: list[CountItem]
    by_category: list[CountItem]
    by_urgency: list[CountItem]
    avg_resolution_hours: float | None
    avg_feedback_rating: float | None


class WorkOrdersAnalyticsOut(BaseModel):
    total: int
    by_status: list[CountItem]
    by_priority: list[CountItem]
    overdue: int
    escalated: int
    avg_time_spent_minutes: float | None


class FacilityBookingStat(BaseModel):
    facility_id: int
    facility_name: str
    approved_bookings: int
    approved_hours: float


class FacilitiesAnalyticsOut(BaseModel):
    by_status: list[CountItem]
    by_building: list[CountItem]
    bookings_by_status: list[CountItem]
    top_facilities: list[FacilityBookingStat]


class AssetsAnalyticsOut(BaseModel):
    total: int
    by_type: list[CountItem]
    by_status: list[CountItem]
    maintenance_due: int
    maintenance_overdue: int
