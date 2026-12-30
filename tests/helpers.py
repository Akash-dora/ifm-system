"""Reusable helpers for arranging data through the public API."""

from datetime import UTC, datetime, timedelta

from src.models import User, utc_now

DEFAULT_PASSWORD = "StrongPass123"


def register_user(
    client,
    email: str,
    full_name: str = "Test User",
    password: str = DEFAULT_PASSWORD,
) -> dict:
    """Register a member through the API and return the token response body."""
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": full_name},
    )
    assert response.status_code == 201, response.text
    return response.json()


def login_headers(
    client, email: str, password: str = DEFAULT_PASSWORD
) -> dict[str, str]:
    """Log in and return an Authorization header."""
    response = client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def make_user(
    client,
    session_factory,
    email: str,
    role: str = "member",
    full_name: str | None = None,
) -> dict:
    """Create a user, optionally promote it in the database, then log in."""
    name = full_name or email.split("@")[0].replace(".", " ").title()
    data = register_user(client, email, full_name=name)
    user_id = data["user"]["id"]
    if role != "member":
        with session_factory() as session:
            user = session.get(User, user_id)
            user.role = role
            session.commit()
    return {"id": user_id, "email": email, "headers": login_headers(client, email)}


def iso(value: datetime) -> str:
    """Serialize an aware datetime as an ISO-8601 UTC string."""
    return value.astimezone(UTC).isoformat()


def future(hours: int = 24, minutes: int = 0) -> datetime:
    """Return a UTC datetime offset from now."""
    return utc_now() + timedelta(hours=hours, minutes=minutes)


def make_facility(
    client,
    admin_headers: dict[str, str],
    name: str = "Main Auditorium",
    building: str = "Main Building",
    facility_type: str = "Auditorium",
    capacity: int = 300,
    description: str | None = "Ground-floor auditorium with projection",
) -> dict:
    """Create a facility and return the response body."""
    response = client.post(
        "/api/v1/facilities",
        headers=admin_headers,
        json={
            "name": name,
            "building": building,
            "facility_type": facility_type,
            "capacity": capacity,
            "description": description,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def make_booking(
    client,
    headers: dict[str, str],
    facility_id: int,
    start: datetime,
    end: datetime,
    purpose: str = "Guest lecture",
) -> dict:
    """Create a booking request and return the response body."""
    response = client.post(
        "/api/v1/bookings",
        headers=headers,
        json={
            "facility_id": facility_id,
            "purpose": purpose,
            "start_time": iso(start),
            "end_time": iso(end),
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def make_issue(
    client,
    headers: dict[str, str],
    facility_id: int,
    category: str = "electrical",
    description: str = "Corridor lights are flickering continuously",
    urgency: str = "medium",
) -> dict:
    """Report an issue and return the response body."""
    response = client.post(
        "/api/v1/issues",
        headers=headers,
        json={
            "facility_id": facility_id,
            "category": category,
            "description": description,
            "urgency": urgency,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def assign_work_order(
    client,
    admin_headers: dict[str, str],
    issue_id: int,
    technician_id: int,
    priority: str | None = "high",
    note: str | None = None,
) -> dict:
    """Assign an issue to a technician and return the work-order body."""
    payload: dict = {"technician_id": technician_id}
    if priority is not None:
        payload["priority"] = priority
    if note is not None:
        payload["note"] = note
    response = client.post(
        f"/api/v1/issues/{issue_id}/assign", headers=admin_headers, json=payload
    )
    assert response.status_code == 201, response.text
    return response.json()


def make_asset(
    client,
    admin_headers: dict[str, str],
    facility_id: int,
    name: str = "Diesel Generator 1",
    asset_type: str = "electrical",
    serial_number: str = "GEN-2026-001",
    location_detail: str = "Basement electrical room",
) -> dict:
    """Register an asset and return the response body."""
    response = client.post(
        "/api/v1/assets",
        headers=admin_headers,
        json={
            "name": name,
            "asset_type": asset_type,
            "serial_number": serial_number,
            "facility_id": facility_id,
            "location_detail": location_detail,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def make_plan(
    client,
    admin_headers: dict[str, str],
    asset_id: int,
    task_name: str = "Quarterly generator load test",
    frequency: str = "quarterly",
    start_date=None,
) -> dict:
    """Create a preventive-maintenance plan and return the response body."""
    if start_date is None:
        start_date = utc_now().date()
    response = client.post(
        f"/api/v1/assets/{asset_id}/maintenance-plans",
        headers=admin_headers,
        json={
            "task_name": task_name,
            "frequency": frequency,
            "start_date": start_date.isoformat(),
        },
    )
    assert response.status_code == 201, response.text
    return response.json()
