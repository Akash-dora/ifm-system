"""Tests for the facility catalogue and booking workflow."""

from datetime import timedelta

import pytest

from tests.helpers import future, iso, make_booking, make_facility

# ---------------------------------------------------------------------------
# Facilities
# ---------------------------------------------------------------------------


def test_admin_can_create_facility(client, admin):
    response = client.post(
        "/api/v1/facilities",
        headers=admin["headers"],
        json={
            "name": "Seminar Hall 1",
            "building": "Main Building",
            "facility_type": "Seminar Hall",
            "capacity": 120,
            "description": "Projector and audio system",
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["id"] > 0
    assert body["status"] == "available"
    assert body["capacity"] == 120
    assert body["name"] == "Seminar Hall 1"


@pytest.mark.parametrize("role", ["member", "technician"])
def test_non_admin_cannot_create_or_update_facility(
    client, admin, member, technician, role
):
    headers = member["headers"] if role == "member" else technician["headers"]
    facility = make_facility(client, admin["headers"])

    create = client.post(
        "/api/v1/facilities",
        headers=headers,
        json={
            "name": "Unauthorised Hall",
            "building": "Main Building",
            "facility_type": "Hall",
            "capacity": 10,
        },
    )
    update = client.patch(
        f"/api/v1/facilities/{facility['id']}",
        headers=headers,
        json={"capacity": 50},
    )
    assert create.status_code == 403
    assert update.status_code == 403


def test_create_facility_validates_capacity(client, admin):
    response = client.post(
        "/api/v1/facilities",
        headers=admin["headers"],
        json={
            "name": "Tiny Room",
            "building": "Main Building",
            "facility_type": "Room",
            "capacity": 0,
        },
    )
    assert response.status_code == 422


def test_duplicate_facility_in_same_building_is_conflict_but_other_building_is_allowed(
    client, admin
):
    make_facility(client, admin["headers"], name="Seminar Hall", building="A Block")

    duplicate = client.post(
        "/api/v1/facilities",
        headers=admin["headers"],
        json={
            "name": "seminar hall",
            "building": "a block",
            "facility_type": "Seminar Hall",
            "capacity": 100,
        },
    )
    other_building = client.post(
        "/api/v1/facilities",
        headers=admin["headers"],
        json={
            "name": "Seminar Hall",
            "building": "B Block",
            "facility_type": "Seminar Hall",
            "capacity": 100,
        },
    )
    assert duplicate.status_code == 409
    assert other_building.status_code == 201


def test_list_facilities_supports_filters_and_search(client, admin, member):
    hall = make_facility(
        client,
        admin["headers"],
        name="Seminar Hall",
        building="A Block",
        facility_type="Seminar Hall",
        capacity=120,
    )
    make_facility(
        client,
        admin["headers"],
        name="Football Ground",
        building="Sports Complex",
        facility_type="Ground",
        capacity=2000,
        description="Floodlit turf ground",
    )
    headers = member["headers"]

    all_facilities = client.get("/api/v1/facilities", headers=headers)
    by_building = client.get(
        "/api/v1/facilities", headers=headers, params={"building": "a block"}
    )
    by_type = client.get(
        "/api/v1/facilities", headers=headers, params={"facility_type": "ground"}
    )
    by_capacity = client.get(
        "/api/v1/facilities", headers=headers, params={"min_capacity": 1000}
    )
    by_search = client.get(
        "/api/v1/facilities", headers=headers, params={"search": "floodlit"}
    )
    assert all_facilities.status_code == 200
    assert len(all_facilities.json()) == 2
    assert [item["id"] for item in by_building.json()] == [hall["id"]]
    assert [item["name"] for item in by_type.json()] == ["Football Ground"]
    assert [item["name"] for item in by_capacity.json()] == ["Football Ground"]
    assert [item["name"] for item in by_search.json()] == ["Football Ground"]

    client.patch(
        f"/api/v1/facilities/{hall['id']}",
        headers=admin["headers"],
        json={"status": "under_maintenance"},
    )
    by_status = client.get(
        "/api/v1/facilities", headers=headers, params={"status": "under_maintenance"}
    )
    assert [item["id"] for item in by_status.json()] == [hall["id"]]


def test_get_facility_and_not_found(client, admin):
    facility = make_facility(client, admin["headers"])

    found = client.get(f"/api/v1/facilities/{facility['id']}", headers=admin["headers"])
    missing = client.get("/api/v1/facilities/9999", headers=admin["headers"])
    assert found.status_code == 200
    assert found.json()["id"] == facility["id"]
    assert missing.status_code == 404


def test_update_facility_and_conflict_checks(client, admin):
    first = make_facility(client, admin["headers"], name="Hall A", building="Block 1")
    make_facility(client, admin["headers"], name="Hall B", building="Block 1")

    updated = client.patch(
        f"/api/v1/facilities/{first['id']}",
        headers=admin["headers"],
        json={"capacity": 450, "description": "Renovated", "status": "closed"},
    )
    assert updated.status_code == 200
    assert updated.json()["capacity"] == 450
    assert updated.json()["status"] == "closed"
    assert updated.json()["description"] == "Renovated"

    conflict = client.patch(
        f"/api/v1/facilities/{first['id']}",
        headers=admin["headers"],
        json={"name": "hall b"},
    )
    empty = client.patch(
        f"/api/v1/facilities/{first['id']}", headers=admin["headers"], json={}
    )
    missing = client.patch(
        "/api/v1/facilities/9999", headers=admin["headers"], json={"capacity": 10}
    )
    assert conflict.status_code == 409
    assert empty.status_code == 400
    assert missing.status_code == 404


# ---------------------------------------------------------------------------
# Bookings
# ---------------------------------------------------------------------------


def test_member_can_request_booking_in_pending_state(client, admin, member):
    facility = make_facility(client, admin["headers"])
    start, end = future(24), future(26)

    booking = make_booking(client, member["headers"], facility["id"], start, end)

    assert booking["status"] == "pending"
    assert booking["facility_id"] == facility["id"]
    assert booking["user_id"] == member["id"]
    assert booking["reference"] == f"BKG-{booking['id']:06d}"
    assert booking["decided_by"] is None
    assert booking["decided_at"] is None


def test_booking_requires_future_start_and_valid_range(client, admin, member):
    facility = make_facility(client, admin["headers"])
    headers = member["headers"]

    past = client.post(
        "/api/v1/bookings",
        headers=headers,
        json={
            "facility_id": facility["id"],
            "purpose": "Past event",
            "start_time": iso(future(-2)),
            "end_time": iso(future(1)),
        },
    )
    reversed_range = client.post(
        "/api/v1/bookings",
        headers=headers,
        json={
            "facility_id": facility["id"],
            "purpose": "Backwards event",
            "start_time": iso(future(5)),
            "end_time": iso(future(4)),
        },
    )
    zero_length = client.post(
        "/api/v1/bookings",
        headers=headers,
        json={
            "facility_id": facility["id"],
            "purpose": "Zero length",
            "start_time": iso(future(5)),
            "end_time": iso(future(5)),
        },
    )
    assert past.status_code == 400
    assert reversed_range.status_code == 400
    assert zero_length.status_code == 400


def test_booking_unknown_facility_is_not_found(client, member):
    response = client.post(
        "/api/v1/bookings",
        headers=member["headers"],
        json={
            "facility_id": 9999,
            "purpose": "Ghost booking",
            "start_time": iso(future(2)),
            "end_time": iso(future(3)),
        },
    )
    assert response.status_code == 404


@pytest.mark.parametrize("status", ["under_maintenance", "closed"])
def test_unavailable_facility_cannot_be_booked(client, admin, member, status):
    facility = make_facility(client, admin["headers"])
    client.patch(
        f"/api/v1/facilities/{facility['id']}",
        headers=admin["headers"],
        json={"status": status},
    )

    response = client.post(
        "/api/v1/bookings",
        headers=member["headers"],
        json={
            "facility_id": facility["id"],
            "purpose": "Event in unavailable facility",
            "start_time": iso(future(2)),
            "end_time": iso(future(3)),
        },
    )
    assert response.status_code == 409


def test_booking_overlap_rules(client, admin, member, other_member):
    facility = make_facility(client, admin["headers"])
    first = make_booking(
        client, member["headers"], facility["id"], future(24), future(26)
    )
    overlapping_pending = make_booking(
        client, other_member["headers"], facility["id"], future(25), future(27)
    )

    # Overlapping pending requests are allowed until one is approved.
    assert overlapping_pending["status"] == "pending"

    approved = client.post(
        f"/api/v1/bookings/{first['id']}/approve",
        headers=admin["headers"],
        json={},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"

    # The other pending request can no longer be approved for the same slot.
    second_approval = client.post(
        f"/api/v1/bookings/{overlapping_pending['id']}/approve",
        headers=admin["headers"],
        json={},
    )
    assert second_approval.status_code == 409

    # A new request overlapping an approved booking is rejected immediately.
    new_overlap = client.post(
        "/api/v1/bookings",
        headers=member["headers"],
        json={
            "facility_id": facility["id"],
            "purpose": "Clashing event",
            "start_time": iso(future(25, 30)),
            "end_time": iso(future(26, 30)),
        },
    )
    assert new_overlap.status_code == 409

    # Back-to-back bookings do not overlap.
    adjacent = make_booking(
        client, member["headers"], facility["id"], future(26), future(27)
    )
    assert adjacent["status"] == "pending"


def test_list_and_get_bookings_respect_ownership(client, admin, member, other_member):
    facility = make_facility(client, admin["headers"])
    own = make_booking(
        client, member["headers"], facility["id"], future(24), future(25)
    )
    other = make_booking(
        client, other_member["headers"], facility["id"], future(30), future(31)
    )

    member_list = client.get("/api/v1/bookings", headers=member["headers"])
    admin_list = client.get("/api/v1/bookings", headers=admin["headers"])
    filtered = client.get(
        "/api/v1/bookings",
        headers=admin["headers"],
        params={"facility_id": facility["id"], "status": "pending"},
    )

    assert [item["id"] for item in member_list.json()] == [own["id"]]
    assert {item["id"] for item in admin_list.json()} == {own["id"], other["id"]}
    assert len(filtered.json()) == 2

    assert (
        client.get(
            f"/api/v1/bookings/{own['id']}", headers=member["headers"]
        ).status_code
        == 200
    )
    assert (
        client.get(
            f"/api/v1/bookings/{own['id']}", headers=admin["headers"]
        ).status_code
        == 200
    )
    assert (
        client.get(
            f"/api/v1/bookings/{own['id']}", headers=other_member["headers"]
        ).status_code
        == 403
    )
    assert (
        client.get("/api/v1/bookings/9999", headers=admin["headers"]).status_code == 404
    )


def test_only_admin_can_approve_and_decisions_are_final(
    client, admin, member, technician
):
    facility = make_facility(client, admin["headers"])
    booking = make_booking(
        client, member["headers"], facility["id"], future(24), future(25)
    )

    forbidden = client.post(
        f"/api/v1/bookings/{booking['id']}/approve",
        headers=member["headers"],
        json={},
    )
    tech_forbidden = client.post(
        f"/api/v1/bookings/{booking['id']}/approve",
        headers=technician["headers"],
        json={},
    )
    approved = client.post(
        f"/api/v1/bookings/{booking['id']}/approve",
        headers=admin["headers"],
        json={"reason": "Approved by estate office"},
    )
    assert forbidden.status_code == 403
    assert tech_forbidden.status_code == 403
    assert approved.status_code == 200
    body = approved.json()
    assert body["status"] == "approved"
    assert body["decided_by"] == admin["id"]
    assert body["decided_at"] is not None
    assert body["decision_reason"] == "Approved by estate office"

    again = client.post(
        f"/api/v1/bookings/{booking['id']}/approve",
        headers=admin["headers"],
        json={},
    )
    reject_after = client.post(
        f"/api/v1/bookings/{booking['id']}/reject",
        headers=admin["headers"],
        json={"reason": "Too late"},
    )
    assert again.status_code == 409
    assert reject_after.status_code == 409


def test_approval_blocked_when_facility_becomes_unavailable(client, admin, member):
    facility = make_facility(client, admin["headers"])
    booking = make_booking(
        client, member["headers"], facility["id"], future(24), future(25)
    )
    client.patch(
        f"/api/v1/facilities/{facility['id']}",
        headers=admin["headers"],
        json={"status": "under_maintenance"},
    )

    approval = client.post(
        f"/api/v1/bookings/{booking['id']}/approve",
        headers=admin["headers"],
        json={},
    )
    assert approval.status_code == 409


def test_reject_requires_reason_and_only_for_pending(client, admin, member):
    facility = make_facility(client, admin["headers"])
    booking = make_booking(
        client, member["headers"], facility["id"], future(24), future(25)
    )

    missing_reason = client.post(
        f"/api/v1/bookings/{booking['id']}/reject",
        headers=admin["headers"],
        json={},
    )
    blank_reason = client.post(
        f"/api/v1/bookings/{booking['id']}/reject",
        headers=admin["headers"],
        json={"reason": "   "},
    )
    rejected = client.post(
        f"/api/v1/bookings/{booking['id']}/reject",
        headers=admin["headers"],
        json={"reason": "Facility reserved for maintenance"},
    )

    assert missing_reason.status_code == 400
    assert blank_reason.status_code == 400
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"
    assert rejected.json()["decision_reason"] == "Facility reserved for maintenance"

    second_decision = client.post(
        f"/api/v1/bookings/{booking['id']}/approve",
        headers=admin["headers"],
        json={},
    )
    assert second_decision.status_code == 409


def test_owner_or_admin_can_cancel_pending_or_approved_booking(
    client, admin, member, other_member
):
    facility = make_facility(client, admin["headers"])
    pending = make_booking(
        client, member["headers"], facility["id"], future(24), future(25)
    )
    approved = make_booking(
        client, member["headers"], facility["id"], future(30), future(31)
    )
    client.post(
        f"/api/v1/bookings/{approved['id']}/approve",
        headers=admin["headers"],
        json={},
    )

    not_owner = client.post(
        f"/api/v1/bookings/{pending['id']}/cancel", headers=other_member["headers"]
    )
    cancelled_pending = client.post(
        f"/api/v1/bookings/{pending['id']}/cancel", headers=member["headers"]
    )
    cancelled_approved = client.post(
        f"/api/v1/bookings/{approved['id']}/cancel", headers=admin["headers"]
    )
    again = client.post(
        f"/api/v1/bookings/{pending['id']}/cancel", headers=member["headers"]
    )

    assert not_owner.status_code == 403
    assert cancelled_pending.status_code == 200
    assert cancelled_pending.json()["status"] == "cancelled"
    assert cancelled_approved.status_code == 200
    assert cancelled_approved.json()["status"] == "cancelled"
    assert again.status_code == 409


def test_cancelled_booking_frees_the_slot(client, admin, member, other_member):
    facility = make_facility(client, admin["headers"])
    start = future(24)
    first = make_booking(
        client, member["headers"], facility["id"], start, start + timedelta(hours=2)
    )
    client.post(
        f"/api/v1/bookings/{first['id']}/approve", headers=admin["headers"], json={}
    )
    client.post(f"/api/v1/bookings/{first['id']}/cancel", headers=member["headers"])

    replacement = make_booking(
        client,
        other_member["headers"],
        facility["id"],
        start,
        start + timedelta(hours=2),
    )
    assert replacement["status"] == "pending"


def test_audit_trail_records_booking_decisions(client, admin, member):
    facility = make_facility(client, admin["headers"])
    booking = make_booking(
        client, member["headers"], facility["id"], future(24), future(25)
    )
    client.post(
        f"/api/v1/bookings/{booking['id']}/approve", headers=admin["headers"], json={}
    )

    logs = client.get(
        "/api/v1/audit-logs",
        headers=admin["headers"],
        params={"entity_type": "booking", "action": "booking.approved"},
    )
    assert logs.status_code == 200
    entries = logs.json()
    assert len(entries) == 1
    assert entries[0]["entity_id"] == booking["id"]
    assert entries[0]["actor_id"] == admin["id"]
    assert booking["reference"] in entries[0]["details"]
