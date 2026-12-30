"""HTTP routes for dashboards and analytics (administrators only)."""

from fastapi import APIRouter

from src.dependencies import AdminUser, DbSession
from src.services.analytics import service
from src.services.analytics.schemas import (
    AssetsAnalyticsOut,
    FacilitiesAnalyticsOut,
    IssuesAnalyticsOut,
    OverviewOut,
    WorkOrdersAnalyticsOut,
)

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/overview", response_model=OverviewOut)
def overview(admin: AdminUser, db: DbSession) -> OverviewOut:
    """Return headline KPIs for the administrator dashboard."""
    return service.get_overview(db)


@router.get("/issues", response_model=IssuesAnalyticsOut)
def issue_analytics(admin: AdminUser, db: DbSession) -> IssuesAnalyticsOut:
    """Return complaint breakdowns and quality metrics."""
    return service.get_issue_analytics(db)


@router.get("/work-orders", response_model=WorkOrdersAnalyticsOut)
def work_order_analytics(admin: AdminUser, db: DbSession) -> WorkOrdersAnalyticsOut:
    """Return work-order volumes, SLA breaches and escalation counts."""
    return service.get_work_order_analytics(db)


@router.get("/facilities", response_model=FacilitiesAnalyticsOut)
def facility_analytics(admin: AdminUser, db: DbSession) -> FacilitiesAnalyticsOut:
    """Return facility distribution and booking statistics."""
    return service.get_facility_analytics(db)


@router.get("/assets", response_model=AssetsAnalyticsOut)
def asset_analytics(admin: AdminUser, db: DbSession) -> AssetsAnalyticsOut:
    """Return asset distribution and maintenance backlog counts."""
    return service.get_asset_analytics(db)
