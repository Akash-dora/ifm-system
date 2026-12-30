"""Request and response schemas for assets and maintenance plans."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

AssetType = Literal[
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
]
AssetStatus = Literal["in_service", "under_maintenance", "retired"]
Frequency = Literal["daily", "weekly", "monthly", "quarterly", "semi_annual", "annual"]


class AssetCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    asset_type: AssetType
    serial_number: str = Field(min_length=1, max_length=80)
    facility_id: int = Field(gt=0)
    location_detail: str = Field(min_length=1, max_length=120)
    purchase_date: date | None = None
    warranty_expiry: date | None = None


class AssetUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    location_detail: str | None = Field(default=None, min_length=1, max_length=120)
    status: AssetStatus | None = None
    purchase_date: date | None = None
    warranty_expiry: date | None = None


class AssetHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    action: str
    note: str | None
    performed_by: int | None
    created_at: datetime


class MaintenancePlanCreate(BaseModel):
    task_name: str = Field(min_length=3, max_length=150)
    frequency: Frequency
    start_date: date


class MaintenancePlanUpdate(BaseModel):
    task_name: str | None = Field(default=None, min_length=3, max_length=150)
    frequency: Frequency | None = None
    is_active: bool | None = None


class MaintenancePlanOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    asset_id: int
    task_name: str
    frequency: Frequency
    start_date: date
    next_due_date: date
    is_active: bool
    last_completed_at: datetime | None
    is_due: bool
    is_overdue: bool
    created_at: datetime
    updated_at: datetime


class AssetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    asset_code: str
    name: str
    asset_type: AssetType
    serial_number: str
    facility_id: int
    location_detail: str
    status: AssetStatus
    purchase_date: date | None
    warranty_expiry: date | None
    created_at: datetime
    updated_at: datetime


class AssetDetailOut(AssetOut):
    history: list[AssetHistoryOut] = Field(default_factory=list)
    maintenance_plans: list[MaintenancePlanOut] = Field(default_factory=list)
