"""Business logic for facilities and booking requests."""

from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from src.audit import record_audit
from src.authorization import get_booking_with_access
from src.exceptions import BadRequestError, ConflictError, NotFoundError
from src.models import Booking, Facility, User, utc_now
from src.services.facilities.schemas import (
    BookingCreate,
    BookingDecision,
    FacilityCreate,
    FacilityUpdate,
)
from src.services.notifications.service import notify_user
from src.time_utils import as_utc

# ---------------------------------------------------------------------------
# Facilities
# ---------------------------------------------------------------------------


def get_facility(db: Session, facility_id: int) -> Facility:
    """Return a facility or raise 404."""
    facility = db.get(Facility, facility_id)
    if facility is None:
        raise NotFoundError("Facility not found")
    return facility


def _ensure_unique_facility_name(
    db: Session, building: str, name: str, exclude_id: int | None = None
) -> None:
    statement = select(Facility.id).where(
        func.lower(Facility.building) == building.strip().lower(),
        func.lower(Facility.name) == name.strip().lower(),
    )
    if exclude_id is not None:
        statement = statement.where(Facility.id != exclude_id)
    if db.scalar(statement) is not None:
        raise ConflictError("A facility with this name already exists in the building")


def create_facility(db: Session, actor: User, payload: FacilityCreate) -> Facility:
    """Register a facility (administrator only)."""
    building = payload.building.strip()
    name = payload.name.strip()
    _ensure_unique_facility_name(db, building, name)
    facility = Facility(
        name=name,
        building=building,
        facility_type=payload.facility_type.strip(),
        capacity=payload.capacity,
        description=payload.description,
        status="available",
    )
    db.add(facility)
    db.flush()
    record_audit(
        db,
        actor.id,
        "facility.created",
        "facility",
        facility.id,
        f"{facility.name} ({facility.building})",
    )
    db.commit()
    db.refresh(facility)
    return facility


def list_facilities(
    db: Session,
    building: str | None = None,
    facility_type: str | None = None,
    status: str | None = None,
    min_capacity: int | None = None,
    search: str | None = None,
) -> list[Facility]:
    """Search the facility catalogue using optional filters."""
    statement = select(Facility).order_by(Facility.building, Facility.name)
    if building:
        statement = statement.where(
            func.lower(Facility.building) == building.strip().lower()
        )
    if facility_type:
        statement = statement.where(
            func.lower(Facility.facility_type) == facility_type.strip().lower()
        )
    if status:
        statement = statement.where(Facility.status == status)
    if min_capacity is not None:
        statement = statement.where(Facility.capacity >= min_capacity)
    if search:
        pattern = f"%{search.strip().lower()}%"
        statement = statement.where(
            or_(
                func.lower(Facility.name).like(pattern),
                func.lower(Facility.building).like(pattern),
                func.lower(Facility.facility_type).like(pattern),
                func.lower(func.coalesce(Facility.description, "")).like(pattern),
            )
        )
    return list(db.scalars(statement))


def update_facility(
    db: Session, actor: User, facility_id: int, payload: FacilityUpdate
) -> Facility:
    """Update facility details or operational status (administrator only)."""
    facility = get_facility(db, facility_id)
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise BadRequestError("No fields were provided for update")

    for text_field in ("name", "building", "facility_type", "description"):
        if changes.get(text_field) is not None:
            changes[text_field] = changes[text_field].strip()

    new_name = changes.get("name", facility.name)
    new_building = changes.get("building", facility.building)
    if "name" in changes or "building" in changes:
        _ensure_unique_facility_name(db, new_building, new_name, exclude_id=facility.id)

    for field, value in changes.items():
        setattr(facility, field, value)

    summary = ", ".join(f"{field}={value}" for field, value in sorted(changes.items()))
    record_audit(db, actor.id, "facility.updated", "facility", facility.id, summary)
    db.commit()
    db.refresh(facility)
    return facility


# ---------------------------------------------------------------------------
# Bookings
# ---------------------------------------------------------------------------


def _overlapping_booking(
    db: Session, facility_id: int, start: datetime, end: datetime
) -> Booking | None:
    """Return an approved booking that overlaps the requested time slot."""
    return db.scalar(
        select(Booking)
        .where(
            Booking.facility_id == facility_id,
            Booking.status == "approved",
            Booking.start_time < end,
            Booking.end_time > start,
        )
        .limit(1)
    )


def create_booking(db: Session, actor: User, payload: BookingCreate) -> Booking:
    """Request a facility booking; new requests start in ``pending`` state."""
    facility = get_facility(db, payload.facility_id)
    if facility.status != "available":
        raise ConflictError("Facility is not available for booking")

    start = as_utc(payload.start_time)
    end = as_utc(payload.end_time)
    if end <= start:
        raise BadRequestError("Booking end time must be after start time")
    if start <= utc_now():
        raise BadRequestError("Booking start time must be in the future")
    if _overlapping_booking(db, facility.id, start, end) is not None:
        raise ConflictError(
            "The facility is already booked for the requested time slot"
        )

    booking = Booking(
        facility_id=facility.id,
        user_id=actor.id,
        purpose=payload.purpose.strip(),
        start_time=start,
        end_time=end,
        status="pending",
    )
    db.add(booking)
    db.flush()
    record_audit(
        db,
        actor.id,
        "booking.created",
        "booking",
        booking.id,
        f"{booking.reference} facility={facility.id}",
    )
    db.commit()
    db.refresh(booking)
    return booking


def list_bookings(
    db: Session,
    actor: User,
    status: str | None = None,
    facility_id: int | None = None,
) -> list[Booking]:
    """Admins see all bookings; other users only see their own requests."""
    statement = select(Booking).order_by(Booking.start_time, Booking.id)
    if actor.role != "admin":
        statement = statement.where(Booking.user_id == actor.id)
    if status is not None:
        statement = statement.where(Booking.status == status)
    if facility_id is not None:
        statement = statement.where(Booking.facility_id == facility_id)
    return list(db.scalars(statement))


def get_booking(db: Session, actor: User, booking_id: int) -> Booking:
    """Return a booking the actor owns or administers."""
    return get_booking_with_access(db, actor, booking_id)


def approve_booking(
    db: Session, actor: User, booking_id: int, payload: BookingDecision
) -> Booking:
    """Approve a pending booking after re-checking availability and conflicts."""
    booking = get_booking_with_access(db, actor, booking_id)
    if booking.status != "pending":
        raise ConflictError("Only pending bookings can be approved")
    facility = get_facility(db, booking.facility_id)
    if facility.status != "available":
        raise ConflictError("Facility is not available for booking")
    if (
        _overlapping_booking(
            db, booking.facility_id, booking.start_time, booking.end_time
        )
        is not None
    ):
        raise ConflictError(
            "The facility is already booked for the requested time slot"
        )

    reason = payload.reason.strip() if payload.reason else None
    booking.status = "approved"
    booking.decided_by = actor.id
    booking.decided_at = utc_now()
    booking.decision_reason = reason
    record_audit(
        db, actor.id, "booking.approved", "booking", booking.id, f"{booking.reference}"
    )
    approval_message = f"Your booking {booking.reference} was approved."
    if reason:
        approval_message = f"{approval_message} Reason: {reason}"
    notify_user(
        db,
        user_id=booking.user_id,
        kind="booking_decided",
        title=f"Booking {booking.reference} approved",
        message=approval_message,
        entity_type="booking",
        entity_id=booking.id,
        event_key=f"booking_decided:booking:{booking.id}:approved",
    )
    db.commit()
    db.refresh(booking)
    return booking


def reject_booking(
    db: Session, actor: User, booking_id: int, payload: BookingDecision
) -> Booking:
    """Reject a pending booking; a reason is mandatory."""
    booking = get_booking_with_access(db, actor, booking_id)
    if booking.status != "pending":
        raise ConflictError("Only pending bookings can be rejected")
    reason = (payload.reason or "").strip()
    if not reason:
        raise BadRequestError("A rejection reason is required")

    booking.status = "rejected"
    booking.decided_by = actor.id
    booking.decided_at = utc_now()
    booking.decision_reason = reason
    record_audit(
        db,
        actor.id,
        "booking.rejected",
        "booking",
        booking.id,
        f"{booking.reference}: {reason}",
    )
    notify_user(
        db,
        user_id=booking.user_id,
        kind="booking_decided",
        title=f"Booking {booking.reference} rejected",
        message=f"Your booking {booking.reference} was rejected. Reason: {reason}",
        entity_type="booking",
        entity_id=booking.id,
        event_key=f"booking_decided:booking:{booking.id}:rejected",
    )
    db.commit()
    db.refresh(booking)
    return booking


def cancel_booking(db: Session, actor: User, booking_id: int) -> Booking:
    """Cancel a pending or approved booking (owner or administrator)."""
    booking = get_booking_with_access(db, actor, booking_id)
    if booking.status not in ("pending", "approved"):
        raise ConflictError("Only pending or approved bookings can be cancelled")
    booking.status = "cancelled"
    record_audit(
        db, actor.id, "booking.cancelled", "booking", booking.id, f"{booking.reference}"
    )
    db.commit()
    db.refresh(booking)
    return booking
