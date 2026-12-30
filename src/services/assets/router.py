"""HTTP routes for assets and preventive-maintenance plans."""

from fastapi import APIRouter, status

from src.dependencies import AdminOrTechnician, AdminUser, DbSession
from src.models import Asset, AssetHistory, MaintenancePlan
from src.services.assets import service
from src.services.assets.schemas import (
    AssetCreate,
    AssetDetailOut,
    AssetHistoryOut,
    AssetOut,
    AssetStatus,
    AssetType,
    AssetUpdate,
    MaintenancePlanCreate,
    MaintenancePlanOut,
    MaintenancePlanUpdate,
)

assets_router = APIRouter(prefix="/assets", tags=["assets"])
plans_router = APIRouter(prefix="/maintenance-plans", tags=["maintenance"])


def _asset_detail_out(
    asset: Asset,
    history: list[AssetHistory],
    plans: list[MaintenancePlan],
) -> AssetDetailOut:
    base = AssetOut.model_validate(asset)
    return AssetDetailOut(
        **base.model_dump(),
        history=[AssetHistoryOut.model_validate(entry) for entry in history],
        maintenance_plans=[MaintenancePlanOut.model_validate(plan) for plan in plans],
    )


@assets_router.post("", response_model=AssetOut, status_code=status.HTTP_201_CREATED)
def create_asset(payload: AssetCreate, admin: AdminUser, db: DbSession) -> AssetOut:
    """Register an asset in the inventory."""
    return AssetOut.model_validate(service.create_asset(db, admin, payload))


@assets_router.get("", response_model=list[AssetOut])
def list_assets(
    current_user: AdminOrTechnician,
    db: DbSession,
    asset_type: AssetType | None = None,
    asset_status: AssetStatus | None = None,
    facility_id: int | None = None,
    search: str | None = None,
) -> list[AssetOut]:
    """List assets (administrators and technicians)."""
    assets = service.list_assets(
        db,
        asset_type=asset_type,
        status=asset_status,
        facility_id=facility_id,
        search=search,
    )
    return [AssetOut.model_validate(asset) for asset in assets]


@assets_router.get("/{asset_id}", response_model=AssetDetailOut)
def get_asset(
    asset_id: int, current_user: AdminOrTechnician, db: DbSession
) -> AssetDetailOut:
    """Return an asset with its history and maintenance plans."""
    asset, history, plans = service.get_asset_detail(db, asset_id)
    return _asset_detail_out(asset, history, plans)


@assets_router.patch("/{asset_id}", response_model=AssetOut)
def update_asset(
    asset_id: int, payload: AssetUpdate, admin: AdminUser, db: DbSession
) -> AssetOut:
    """Update asset details, location or operational status."""
    return AssetOut.model_validate(service.update_asset(db, admin, asset_id, payload))


@assets_router.post(
    "/{asset_id}/maintenance-plans",
    response_model=MaintenancePlanOut,
    status_code=status.HTTP_201_CREATED,
)
def create_plan(
    asset_id: int,
    payload: MaintenancePlanCreate,
    admin: AdminUser,
    db: DbSession,
) -> MaintenancePlanOut:
    """Create a preventive-maintenance plan for an asset."""
    plan = service.create_plan(db, admin, asset_id, payload)
    return MaintenancePlanOut.model_validate(plan)


@plans_router.get("", response_model=list[MaintenancePlanOut])
def list_plans(
    current_user: AdminOrTechnician,
    db: DbSession,
    asset_id: int | None = None,
    due_only: bool = False,
    overdue_only: bool = False,
    include_inactive: bool = False,
) -> list[MaintenancePlanOut]:
    """List maintenance plans, optionally filtered to due or overdue tasks."""
    plans = service.list_plans(
        db,
        asset_id=asset_id,
        due_only=due_only,
        overdue_only=overdue_only,
        include_inactive=include_inactive,
    )
    return [MaintenancePlanOut.model_validate(plan) for plan in plans]


@plans_router.get("/{plan_id}", response_model=MaintenancePlanOut)
def get_plan(
    plan_id: int, current_user: AdminOrTechnician, db: DbSession
) -> MaintenancePlanOut:
    """Return a single maintenance plan."""
    return MaintenancePlanOut.model_validate(service.get_plan(db, plan_id))


@plans_router.patch("/{plan_id}", response_model=MaintenancePlanOut)
def update_plan(
    plan_id: int,
    payload: MaintenancePlanUpdate,
    admin: AdminUser,
    db: DbSession,
) -> MaintenancePlanOut:
    """Rename, reschedule, pause or resume a maintenance plan."""
    return MaintenancePlanOut.model_validate(
        service.update_plan(db, admin, plan_id, payload)
    )


@plans_router.post("/{plan_id}/complete", response_model=MaintenancePlanOut)
def complete_plan(plan_id: int, admin: AdminUser, db: DbSession) -> MaintenancePlanOut:
    """Mark a maintenance task as completed and roll the schedule forward."""
    return MaintenancePlanOut.model_validate(service.complete_plan(db, admin, plan_id))
