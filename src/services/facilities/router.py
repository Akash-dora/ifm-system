"""HTTP routes for facilities and bookings."""

from typing import Annotated

from fastapi import APIRouter, Query, status

from src.dependencies import AdminUser, CurrentUser, DbSession
from src.services.facilities import service
from src.services.facilities.schemas import (
    BookingCreate,
    BookingDecision,
    BookingOut,
    BookingStatus,
    FacilityCreate,
    FacilityOut,
    FacilityStatus,
    FacilityUpdate,
)

facilities_router = APIRouter(prefix="/facilities", tags=["facilities"])
bookings_router = APIRouter(prefix="/bookings", tags=["bookings"])


@facilities_router.post(
    "", response_model=FacilityOut, status_code=status.HTTP_201_CREATED
)
def create_facility(
    payload: FacilityCreate, admin: AdminUser, db: DbSession
) -> FacilityOut:
    """Register a new facility."""
    facility = service.create_facility(db, admin, payload)
    return FacilityOut.model_validate(facility)


@facilities_router.get("", response_model=list[FacilityOut])
def list_facilities(
    current_user: CurrentUser,
    db: DbSession,
    building: str | None = None,
    facility_type: str | None = None,
    facility_status: Annotated[FacilityStatus | None, Query(alias="status")] = None,
    min_capacity: Annotated[int | None, Query(ge=1)] = None,
    search: str | None = None,
) -> list[FacilityOut]:
    """Search facilities by building, type, status, capacity or free text."""
    facilities = service.list_facilities(
        db,
        building=building,
        facility_type=facility_type,
        status=facility_status,
        min_capacity=min_capacity,
        search=search,
    )
    return [FacilityOut.model_validate(facility) for facility in facilities]


@facilities_router.get("/{facility_id}", response_model=FacilityOut)
def get_facility(
    facility_id: int, current_user: CurrentUser, db: DbSession
) -> FacilityOut:
    """Return details of a single facility."""
    return FacilityOut.model_validate(service.get_facility(db, facility_id))


@facilities_router.patch("/{facility_id}", response_model=FacilityOut)
def update_facility(
    facility_id: int,
    payload: FacilityUpdate,
    admin: AdminUser,
    db: DbSession,
) -> FacilityOut:
    """Update facility details or status."""
    facility = service.update_facility(db, admin, facility_id, payload)
    return FacilityOut.model_validate(facility)


@bookings_router.post(
    "", response_model=BookingOut, status_code=status.HTTP_201_CREATED
)
def create_booking(
    payload: BookingCreate, current_user: CurrentUser, db: DbSession
) -> BookingOut:
    """Submit a booking request for a facility."""
    booking = service.create_booking(db, current_user, payload)
    return BookingOut.model_validate(booking)


@bookings_router.get("", response_model=list[BookingOut])
def list_bookings(
    current_user: CurrentUser,
    db: DbSession,
    booking_status: Annotated[BookingStatus | None, Query(alias="status")] = None,
    facility_id: Annotated[int | None, Query(ge=1)] = None,
) -> list[BookingOut]:
    """List bookings (own bookings for members and technicians, all for admins)."""
    bookings = service.list_bookings(
        db, current_user, status=booking_status, facility_id=facility_id
    )
    return [BookingOut.model_validate(booking) for booking in bookings]


@bookings_router.get("/{booking_id}", response_model=BookingOut)
def get_booking(
    booking_id: int, current_user: CurrentUser, db: DbSession
) -> BookingOut:
    """Return a booking if the caller owns it or is an administrator."""
    booking = service.get_booking(db, current_user, booking_id)
    return BookingOut.model_validate(booking)


@bookings_router.post("/{booking_id}/approve", response_model=BookingOut)
def approve_booking(
    booking_id: int,
    payload: BookingDecision,
    admin: AdminUser,
    db: DbSession,
) -> BookingOut:
    """Approve a pending booking request."""
    booking = service.approve_booking(db, admin, booking_id, payload)
    return BookingOut.model_validate(booking)


@bookings_router.post("/{booking_id}/reject", response_model=BookingOut)
def reject_booking(
    booking_id: int,
    payload: BookingDecision,
    admin: AdminUser,
    db: DbSession,
) -> BookingOut:
    """Reject a pending booking request with a mandatory reason."""
    booking = service.reject_booking(db, admin, booking_id, payload)
    return BookingOut.model_validate(booking)


@bookings_router.post("/{booking_id}/cancel", response_model=BookingOut)
def cancel_booking(
    booking_id: int, current_user: CurrentUser, db: DbSession
) -> BookingOut:
    """Cancel a pending or approved booking."""
    booking = service.cancel_booking(db, current_user, booking_id)
    return BookingOut.model_validate(booking)
