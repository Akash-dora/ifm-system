"""Tests for asset inventory and preventive-maintenance plans."""

from datetime import date, timedelta

import pytest

from src.models import utc_now
from src.services.assets.schedule import add_months, next_due_date
from tests.helpers import make_asset, make_facility, make_plan


@pytest.fixture()
def facility(client, admin):
    return make_facility(client, admin["headers"])


def _today() -> date:
    return utc_now().date()


# ---------------------------------------------------------------------------
# Assets
# ---------------------------------------------------------------------------


def test_admin_can_register_asset_with_history(client, admin, technician, facility):
    response = client.post(
        "/api/v1/assets",
        headers=admin["headers"],
        json={
            "name": "Diesel Generator 1",
            "asset_type": "electrical",
            "serial_number": "GEN-2026-001",
            "facility_id": facility["id"],
            "location_detail": "Basement electrical room",
            "purchase_date": "2024-04-01",
            "warranty_expiry": "2027-03-31",
        },
    )
    assert response.status_code == 201
    asset = response.json()
    assert asset["asset_code"] == f"AST-{asset['id']:06d}"
    assert asset["status"] == "in_service"
    assert asset["warranty_expiry"] == "2027-03-31"

    detail = client.get(f"/api/v1/assets/{asset['id']}", headers=technician["headers"])
    assert detail.status_code == 200
    payload = detail.json()
    assert payload["maintenance_plans"] == []
    assert [entry["action"] for entry in payload["history"]] == ["registered"]
    assert payload["history"][0]["performed_by"] == admin["id"]


def test_only_admin_can_write_and_only_staff_can_read_assets(
    client, admin, technician, member, facility
):
    create_forbidden = client.post(
        "/api/v1/assets",
        headers=technician["headers"],
        json={
            "name": "Pump",
            "asset_type": "plumbing",
            "serial_number": "PMP-1",
            "facility_id": facility["id"],
            "location_detail": "Pump room",
        },
    )
    member_create = client.post(
        "/api/v1/assets",
        headers=member["headers"],
        json={
            "name": "Pump",
            "asset_type": "plumbing",
            "serial_number": "PMP-1",
            "facility_id": facility["id"],
            "location_detail": "Pump room",
        },
    )
    assert create_forbidden.status_code == 403
    assert member_create.status_code == 403

    asset = make_asset(client, admin["headers"], facility["id"])
    assert client.get("/api/v1/assets", headers=member["headers"]).status_code == 403
    assert (
        client.get(
            f"/api/v1/assets/{asset['id']}", headers=member["headers"]
        ).status_code
        == 403
    )
    assert (
        client.get("/api/v1/assets", headers=technician["headers"]).status_code == 200
    )
    assert (
        client.get(
            f"/api/v1/assets/{asset['id']}", headers=technician["headers"]
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/assets/{asset['id']}",
            headers=technician["headers"],
            json={"status": "under_maintenance"},
        ).status_code
        == 403
    )


def test_asset_validation_unknown_facility_and_duplicate_serial(
    client, admin, facility
):
    unknown_facility = client.post(
        "/api/v1/assets",
        headers=admin["headers"],
        json={
            "name": "Pump",
            "asset_type": "plumbing",
            "serial_number": "PMP-1",
            "facility_id": 9999,
            "location_detail": "Pump room",
        },
    )
    bad_type = client.post(
        "/api/v1/assets",
        headers=admin["headers"],
        json={
            "name": "Pump",
            "asset_type": "teleporter",
            "serial_number": "PMP-1",
            "facility_id": facility["id"],
            "location_detail": "Pump room",
        },
    )
    assert unknown_facility.status_code == 404
    assert bad_type.status_code == 422

    make_asset(
        client,
        admin["headers"],
        facility["id"],
        asset_type="plumbing",
        serial_number="PMP-1",
    )
    same_type_duplicate = client.post(
        "/api/v1/assets",
        headers=admin["headers"],
        json={
            "name": "Pump copy",
            "asset_type": "plumbing",
            "serial_number": "pmp-1",
            "facility_id": facility["id"],
            "location_detail": "Pump room 2",
        },
    )
    different_type = client.post(
        "/api/v1/assets",
        headers=admin["headers"],
        json={
            "name": "Generator",
            "asset_type": "electrical",
            "serial_number": "PMP-1",
            "facility_id": facility["id"],
            "location_detail": "Basement",
        },
    )
    assert same_type_duplicate.status_code == 409
    assert different_type.status_code == 201


def test_list_assets_supports_filters_and_search(client, admin, facility):
    make_asset(
        client,
        admin["headers"],
        facility["id"],
        name="Diesel Generator 1",
        asset_type="electrical",
        serial_number="GEN-2026-001",
        location_detail="Basement electrical room",
    )
    make_asset(
        client,
        admin["headers"],
        facility["id"],
        name="Water Pump 1",
        asset_type="plumbing",
        serial_number="PMP-2026-001",
        location_detail="Pump room",
    )
    headers = admin["headers"]

    by_type = client.get(
        "/api/v1/assets", headers=headers, params={"asset_type": "plumbing"}
    )
    by_search = client.get(
        "/api/v1/assets", headers=headers, params={"search": "diesel"}
    )
    by_facility = client.get(
        "/api/v1/assets", headers=headers, params={"facility_id": facility["id"]}
    )
    no_match = client.get("/api/v1/assets", headers=headers, params={"search": "lift"})

    assert [item["name"] for item in by_type.json()] == ["Water Pump 1"]
    assert [item["name"] for item in by_search.json()] == ["Diesel Generator 1"]
    assert len(by_facility.json()) == 2
    assert no_match.json() == []


def test_update_asset_records_status_and_relocation_history(client, admin, facility):
    asset = make_asset(client, admin["headers"], facility["id"])
    url = f"/api/v1/assets/{asset['id']}"

    updated = client.patch(
        url,
        headers=admin["headers"],
        json={"status": "under_maintenance", "location_detail": "Workshop"},
    )
    assert updated.status_code == 200
    assert updated.json()["status"] == "under_maintenance"
    assert updated.json()["location_detail"] == "Workshop"

    detail = client.get(url, headers=admin["headers"]).json()
    actions = [entry["action"] for entry in detail["history"]]
    assert actions[0] == "relocated"
    assert actions[1] == "status_changed"
    assert actions[2] == "registered"

    empty = client.patch(url, headers=admin["headers"], json={})
    missing = client.patch(
        "/api/v1/assets/9999", headers=admin["headers"], json={"status": "retired"}
    )
    assert empty.status_code == 400
    assert missing.status_code == 404


def test_retiring_asset_deactivates_its_maintenance_plans(client, admin, facility):
    asset = make_asset(client, admin["headers"], facility["id"])
    plan = make_plan(client, admin["headers"], asset["id"])
    assert plan["is_active"] is True

    retired = client.patch(
        f"/api/v1/assets/{asset['id']}",
        headers=admin["headers"],
        json={"status": "retired"},
    )
    assert retired.status_code == 200

    detail = client.get(
        f"/api/v1/assets/{asset['id']}", headers=admin["headers"]
    ).json()
    assert detail["maintenance_plans"][0]["is_active"] is False
    assert "status_changed" in [entry["action"] for entry in detail["history"]]

    new_plan = client.post(
        f"/api/v1/assets/{asset['id']}/maintenance-plans",
        headers=admin["headers"],
        json={
            "task_name": "Annual inspection",
            "frequency": "annual",
            "start_date": _today().isoformat(),
        },
    )
    assert new_plan.status_code == 409


# ---------------------------------------------------------------------------
# Preventive maintenance plans
# ---------------------------------------------------------------------------


def test_create_plan_defaults_and_validation(client, admin, facility):
    asset = make_asset(client, admin["headers"], facility["id"])
    start = _today()

    response = client.post(
        f"/api/v1/assets/{asset['id']}/maintenance-plans",
        headers=admin["headers"],
        json={
            "task_name": "Monthly DG soak test",
            "frequency": "monthly",
            "start_date": start.isoformat(),
        },
    )
    assert response.status_code == 201
    plan = response.json()
    assert plan["next_due_date"] == start.isoformat()
    assert plan["last_completed_at"] is None
    assert plan["is_active"] is True
    assert plan["is_due"] is True
    assert plan["is_overdue"] is False

    unknown_asset = client.post(
        "/api/v1/assets/9999/maintenance-plans",
        headers=admin["headers"],
        json={
            "task_name": "Test",
            "frequency": "daily",
            "start_date": start.isoformat(),
        },
    )
    bad_frequency = client.post(
        f"/api/v1/assets/{asset['id']}/maintenance-plans",
        headers=admin["headers"],
        json={
            "task_name": "Test",
            "frequency": "hourly",
            "start_date": start.isoformat(),
        },
    )
    short_name = client.post(
        f"/api/v1/assets/{asset['id']}/maintenance-plans",
        headers=admin["headers"],
        json={"task_name": "x", "frequency": "daily", "start_date": start.isoformat()},
    )
    assert unknown_asset.status_code == 404
    assert bad_frequency.status_code == 422
    assert short_name.status_code == 422


def test_list_plans_filters_due_and_overdue(client, admin, facility):
    asset = make_asset(client, admin["headers"], facility["id"])
    today = _today()
    overdue_plan = make_plan(
        client,
        admin["headers"],
        asset["id"],
        task_name="Overdue task",
        start_date=today - timedelta(days=3),
    )
    due_today = make_plan(
        client,
        admin["headers"],
        asset["id"],
        task_name="Due today task",
        start_date=today,
    )
    future_plan = make_plan(
        client,
        admin["headers"],
        asset["id"],
        task_name="Future task",
        start_date=today + timedelta(days=10),
    )
    paused_plan = make_plan(
        client,
        admin["headers"],
        asset["id"],
        task_name="Paused task",
        start_date=today - timedelta(days=5),
    )
    client.patch(
        f"/api/v1/maintenance-plans/{paused_plan['id']}",
        headers=admin["headers"],
        json={"is_active": False},
    )

    headers = admin["headers"]
    active = client.get("/api/v1/maintenance-plans", headers=headers)
    due = client.get(
        "/api/v1/maintenance-plans", headers=headers, params={"due_only": True}
    )
    overdue = client.get(
        "/api/v1/maintenance-plans", headers=headers, params={"overdue_only": True}
    )
    with_inactive = client.get(
        "/api/v1/maintenance-plans", headers=headers, params={"include_inactive": True}
    )
    for_asset = client.get(
        "/api/v1/maintenance-plans", headers=headers, params={"asset_id": asset["id"]}
    )

    active_names = {item["task_name"] for item in active.json()}
    assert active_names == {"Overdue task", "Due today task", "Future task"}
    assert {item["task_name"] for item in due.json()} == {
        "Overdue task",
        "Due today task",
    }
    assert [item["id"] for item in overdue.json()] == [overdue_plan["id"]]
    assert len(with_inactive.json()) == 4
    assert len(for_asset.json()) == 3
    assert (
        next(item for item in active.json() if item["id"] == due_today["id"])[
            "is_overdue"
        ]
        is False
    )
    assert (
        next(item for item in active.json() if item["id"] == future_plan["id"])[
            "is_due"
        ]
        is False
    )


def test_get_plan_and_access_control(client, admin, technician, member, facility):
    asset = make_asset(client, admin["headers"], facility["id"])
    plan = make_plan(client, admin["headers"], asset["id"])

    assert (
        client.get(
            f"/api/v1/maintenance-plans/{plan['id']}", headers=technician["headers"]
        ).status_code
        == 200
    )
    assert (
        client.get(
            f"/api/v1/maintenance-plans/{plan['id']}", headers=member["headers"]
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/api/v1/maintenance-plans/9999", headers=admin["headers"]
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/maintenance-plans/{plan['id']}/complete",
            headers=technician["headers"],
        ).status_code
        == 403
    )


def test_update_plan_rename_pause_and_reschedule(client, admin, facility):
    asset = make_asset(client, admin["headers"], facility["id"])
    start = date(2026, 1, 15)
    plan = make_plan(
        client,
        admin["headers"],
        asset["id"],
        task_name="Monthly inspection",
        frequency="monthly",
        start_date=start,
    )
    url = f"/api/v1/maintenance-plans/{plan['id']}"

    updated = client.patch(
        url,
        headers=admin["headers"],
        json={"frequency": "quarterly", "task_name": "Quarterly inspection"},
    )
    assert updated.status_code == 200
    body = updated.json()
    assert body["frequency"] == "quarterly"
    assert body["task_name"] == "Quarterly inspection"
    assert body["next_due_date"] == add_months(start, 3).isoformat()

    paused = client.patch(url, headers=admin["headers"], json={"is_active": False})
    assert paused.status_code == 200
    assert paused.json()["is_active"] is False

    empty = client.patch(url, headers=admin["headers"], json={})
    assert empty.status_code == 400


def test_complete_plan_rolls_schedule_forward(client, admin, facility):
    asset = make_asset(client, admin["headers"], facility["id"])
    today = _today()
    overdue_plan = make_plan(
        client,
        admin["headers"],
        asset["id"],
        task_name="Quarterly DG load test",
        frequency="quarterly",
        start_date=today - timedelta(days=40),
    )

    completed = client.post(
        f"/api/v1/maintenance-plans/{overdue_plan['id']}/complete",
        headers=admin["headers"],
    )
    assert completed.status_code == 200
    body = completed.json()
    assert body["last_completed_at"] is not None
    assert body["next_due_date"] == add_months(today, 3).isoformat()
    assert body["is_overdue"] is False

    # Completing early rolls forward from the scheduled due date.
    second = client.post(
        f"/api/v1/maintenance-plans/{overdue_plan['id']}/complete",
        headers=admin["headers"],
    )
    assert (
        second.json()["next_due_date"]
        == add_months(add_months(today, 3), 3).isoformat()
    )

    detail = client.get(
        f"/api/v1/assets/{asset['id']}", headers=admin["headers"]
    ).json()
    actions = [entry["action"] for entry in detail["history"]]
    assert actions.count("maintenance_completed") == 2


def test_complete_inactive_or_unknown_plan_is_rejected(client, admin, facility):
    asset = make_asset(client, admin["headers"], facility["id"])
    plan = make_plan(client, admin["headers"], asset["id"])
    client.patch(
        f"/api/v1/maintenance-plans/{plan['id']}",
        headers=admin["headers"],
        json={"is_active": False},
    )

    inactive = client.post(
        f"/api/v1/maintenance-plans/{plan['id']}/complete",
        headers=admin["headers"],
    )
    unknown = client.post(
        "/api/v1/maintenance-plans/9999/complete", headers=admin["headers"]
    )
    assert inactive.status_code == 409
    assert unknown.status_code == 404


def test_next_due_for_weekly_plan(client, admin, facility):
    asset = make_asset(client, admin["headers"], facility["id"])
    today = _today()
    plan = make_plan(
        client,
        admin["headers"],
        asset["id"],
        task_name="Weekly fire pump check",
        frequency="weekly",
        start_date=today,
    )
    completed = client.post(
        f"/api/v1/maintenance-plans/{plan['id']}/complete",
        headers=admin["headers"],
    )
    assert (
        completed.json()["next_due_date"] == next_due_date(today, "weekly").isoformat()
    )
