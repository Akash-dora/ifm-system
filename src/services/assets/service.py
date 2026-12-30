"""Business logic for asset inventory and preventive maintenance."""

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from src.audit import record_audit
from src.exceptions import BadRequestError, ConflictError, NotFoundError
from src.models import (
    Asset,
    AssetHistory,
    Facility,
    MaintenancePlan,
    User,
    utc_now,
)
from src.services.assets.schedule import next_due_date
from src.services.assets.schemas import (
    AssetCreate,
    AssetUpdate,
    MaintenancePlanCreate,
    MaintenancePlanUpdate,
)


def _add_history(
    db: Session, asset_id: int, action: str, note: str, actor_id: int | None
) -> None:
    db.add(
        AssetHistory(
            asset_id=asset_id,
            action=action,
            note=note[:500],
            performed_by=actor_id,
        )
    )


# ---------------------------------------------------------------------------
# Assets
# ---------------------------------------------------------------------------


def _get_asset(db: Session, asset_id: int) -> Asset:
    asset = db.get(Asset, asset_id)
    if asset is None:
        raise NotFoundError("Asset not found")
    return asset


def create_asset(db: Session, actor: User, payload: AssetCreate) -> Asset:
    """Register an asset and open its history (administrator only)."""
    facility = db.get(Facility, payload.facility_id)
    if facility is None:
        raise NotFoundError("Facility not found")

    serial_number = payload.serial_number.strip()
    duplicate = db.scalar(
        select(Asset.id).where(
            Asset.asset_type == payload.asset_type,
            func.lower(Asset.serial_number) == serial_number.lower(),
        )
    )
    if duplicate is not None:
        raise ConflictError(
            "An asset with this serial number already exists for this asset type"
        )

    asset = Asset(
        name=payload.name.strip(),
        asset_type=payload.asset_type,
        serial_number=serial_number,
        facility_id=facility.id,
        location_detail=payload.location_detail.strip(),
        status="in_service",
        purchase_date=payload.purchase_date,
        warranty_expiry=payload.warranty_expiry,
    )
    db.add(asset)
    db.flush()
    _add_history(
        db,
        asset.id,
        "registered",
        f"Registered at {facility.name} ({facility.building})",
        actor.id,
    )
    record_audit(
        db,
        actor.id,
        "asset.created",
        "asset",
        asset.id,
        f"{asset.asset_code} {asset.name}",
    )
    db.commit()
    db.refresh(asset)
    return asset


def list_assets(
    db: Session,
    asset_type: str | None = None,
    status: str | None = None,
    facility_id: int | None = None,
    search: str | None = None,
) -> list[Asset]:
    """List assets with optional type, status, facility and text filters."""
    statement = select(Asset).order_by(Asset.name, Asset.id)
    if asset_type is not None:
        statement = statement.where(Asset.asset_type == asset_type)
    if status is not None:
        statement = statement.where(Asset.status == status)
    if facility_id is not None:
        statement = statement.where(Asset.facility_id == facility_id)
    if search:
        pattern = f"%{search.strip().lower()}%"
        statement = statement.where(
            or_(
                func.lower(Asset.name).like(pattern),
                func.lower(Asset.serial_number).like(pattern),
                func.lower(Asset.location_detail).like(pattern),
            )
        )
    return list(db.scalars(statement))


def get_asset(db: Session, asset_id: int) -> Asset:
    """Return a single asset or raise 404."""
    return _get_asset(db, asset_id)


def get_asset_detail(
    db: Session, asset_id: int
) -> tuple[Asset, list[AssetHistory], list[MaintenancePlan]]:
    """Return an asset together with its history and maintenance plans."""
    asset = _get_asset(db, asset_id)
    history = list(
        db.scalars(
            select(AssetHistory)
            .where(AssetHistory.asset_id == asset.id)
            .order_by(AssetHistory.id.desc())
        )
    )
    plans = list(
        db.scalars(
            select(MaintenancePlan)
            .where(MaintenancePlan.asset_id == asset.id)
            .order_by(MaintenancePlan.next_due_date, MaintenancePlan.id)
        )
    )
    return asset, history, plans


def update_asset(
    db: Session, actor: User, asset_id: int, payload: AssetUpdate
) -> Asset:
    """Update asset details, status or location, recording history entries."""
    asset = _get_asset(db, asset_id)
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise BadRequestError("No fields were provided for update")

    if "name" in changes and changes["name"] is not None:
        changes["name"] = changes["name"].strip()
    new_location = changes.get("location_detail")
    if new_location is not None:
        new_location = new_location.strip()
        changes["location_detail"] = new_location

    new_status = changes.get("status")
    if new_status is not None and new_status != asset.status:
        _add_history(
            db,
            asset.id,
            "status_changed",
            f"Status changed from {asset.status} to {new_status}",
            actor.id,
        )
    if new_location is not None and new_location != asset.location_detail:
        _add_history(
            db,
            asset.id,
            "relocated",
            f"Moved from {asset.location_detail} to {new_location}",
            actor.id,
        )

    for field, value in changes.items():
        if value is not None:
            setattr(asset, field, value)

    if new_status == "retired":
        active_plans = list(
            db.scalars(
                select(MaintenancePlan).where(
                    MaintenancePlan.asset_id == asset.id,
                    MaintenancePlan.is_active.is_(True),
                )
            )
        )
        for plan in active_plans:
            plan.is_active = False

    summary = ", ".join(f"{field}={value}" for field, value in sorted(changes.items()))
    record_audit(db, actor.id, "asset.updated", "asset", asset.id, summary)
    db.commit()
    db.refresh(asset)
    return asset


# ---------------------------------------------------------------------------
# Preventive maintenance plans
# ---------------------------------------------------------------------------


def _get_plan(db: Session, plan_id: int) -> MaintenancePlan:
    plan = db.get(MaintenancePlan, plan_id)
    if plan is None:
        raise NotFoundError("Maintenance plan not found")
    return plan


def create_plan(
    db: Session, actor: User, asset_id: int, payload: MaintenancePlanCreate
) -> MaintenancePlan:
    """Define a preventive-maintenance schedule for an asset."""
    asset = _get_asset(db, asset_id)
    if asset.status == "retired":
        raise ConflictError("Cannot schedule maintenance for a retired asset")

    plan = MaintenancePlan(
        asset_id=asset.id,
        task_name=payload.task_name.strip(),
        frequency=payload.frequency,
        start_date=payload.start_date,
        next_due_date=payload.start_date,
        is_active=True,
    )
    db.add(plan)
    db.flush()
    _add_history(
        db,
        asset.id,
        "maintenance_plan_created",
        f"{plan.task_name} every {plan.frequency}",
        actor.id,
    )
    record_audit(
        db,
        actor.id,
        "maintenance_plan.created",
        "maintenance_plan",
        plan.id,
        f"asset={asset.id} frequency={plan.frequency} first_due={plan.next_due_date}",
    )
    db.commit()
    db.refresh(plan)
    return plan


def list_plans(
    db: Session,
    asset_id: int | None = None,
    due_only: bool = False,
    overdue_only: bool = False,
    include_inactive: bool = False,
) -> list[MaintenancePlan]:
    """List maintenance plans, optionally only due or overdue ones."""
    today = utc_now().date()
    statement = select(MaintenancePlan).order_by(
        MaintenancePlan.next_due_date, MaintenancePlan.id
    )
    if not include_inactive:
        statement = statement.where(MaintenancePlan.is_active.is_(True))
    if asset_id is not None:
        statement = statement.where(MaintenancePlan.asset_id == asset_id)
    if due_only:
        statement = statement.where(
            MaintenancePlan.is_active.is_(True),
            MaintenancePlan.next_due_date <= today,
        )
    if overdue_only:
        statement = statement.where(
            MaintenancePlan.is_active.is_(True),
            MaintenancePlan.next_due_date < today,
        )
    return list(db.scalars(statement))


def get_plan(db: Session, plan_id: int) -> MaintenancePlan:
    """Return a single maintenance plan or raise 404."""
    return _get_plan(db, plan_id)


def update_plan(
    db: Session, actor: User, plan_id: int, payload: MaintenancePlanUpdate
) -> MaintenancePlan:
    """Rename, reschedule, pause or resume a maintenance plan."""
    plan = _get_plan(db, plan_id)
    changes = payload.model_dump(exclude_unset=True, exclude_none=True)
    if not changes:
        raise BadRequestError("No fields were provided for update")

    if "task_name" in changes:
        changes["task_name"] = changes["task_name"].strip()

    new_frequency = changes.get("frequency")
    if new_frequency is not None and new_frequency != plan.frequency:
        if plan.last_completed_at is not None:
            base_date = plan.last_completed_at.date()
        else:
            base_date = plan.start_date
        changes["next_due_date"] = next_due_date(base_date, new_frequency)

    for field, value in changes.items():
        setattr(plan, field, value)

    summary = ", ".join(f"{field}={value}" for field, value in sorted(changes.items()))
    record_audit(
        db, actor.id, "maintenance_plan.updated", "maintenance_plan", plan.id, summary
    )
    db.commit()
    db.refresh(plan)
    return plan


def complete_plan(db: Session, actor: User, plan_id: int) -> MaintenancePlan:
    """Record completion and roll the next due date forward by one frequency.

    An overdue plan rolls forward from today; a plan completed early keeps its
    schedule and rolls forward from the scheduled due date.
    """
    plan = _get_plan(db, plan_id)
    if not plan.is_active:
        raise ConflictError("Inactive maintenance plans cannot be completed")

    now = utc_now()
    today = now.date()
    base_date = max(plan.next_due_date, today)
    plan.last_completed_at = now
    plan.next_due_date = next_due_date(base_date, plan.frequency)
    _add_history(
        db,
        plan.asset_id,
        "maintenance_completed",
        f"{plan.task_name}; next due {plan.next_due_date.isoformat()}",
        actor.id,
    )
    record_audit(
        db,
        actor.id,
        "maintenance_plan.completed",
        "maintenance_plan",
        plan.id,
        f"next_due={plan.next_due_date.isoformat()}",
    )
    db.commit()
    db.refresh(plan)
    return plan
