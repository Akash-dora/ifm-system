"""Request and response schemas for facilities and bookings."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

FacilityStatus = Literal["available", "under_maintenance", "closed"]
BookingStatus = Literal["pending", "approved", "rejected", "cancelled"]


class FacilityCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    building: str = Field(min_length=1, max_length=80)
    facility_type: str = Field(min_length=2, max_length=40)
    capacity: int = Field(gt=0, le=100_000)
    description: str | None = Field(default=None, max_length=500)


class FacilityUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    building: str | None = Field(default=None, min_length=1, max_length=80)
    facility_type: str | None = Field(default=None, min_length=2, max_length=40)
    capacity: int | None = Field(default=None, gt=0, le=100_000)
    description: str | None = Field(default=None, max_length=500)
    status: FacilityStatus | None = None


class FacilityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    building: str
    facility_type: str
    capacity: int
    description: str | None
    status: FacilityStatus
    created_at: datetime
    updated_at: datetime


class BookingCreate(BaseModel):
    facility_id: int = Field(gt=0)
    purpose: str = Field(min_length=3, max_length=300)
    start_time: datetime
    end_time: datetime


class BookingDecision(BaseModel):
    reason: str | None = Field(default=None, max_length=300)


class BookingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    reference: str
    facility_id: int
    user_id: int
    purpose: str
    start_time: datetime
    end_time: datetime
    status: BookingStatus
    decision_reason: str | None
    decided_by: int | None
    decided_at: datetime | None
    created_at: datetime
