"""Tests for the dashboard and analytics service."""

from datetime import timedelta

import pytest

from src.models import WorkOrder, utc_now
from tests.helpers import (
    assign_work_order,
    future,
    make_asset,
    make_booking,
    make_facility,
    make_issue,
    make_plan,
)


def _by_label(items: list[dict]) -> dict[str, int]:
    return {item["label"]: item["count"] for item in items}


@pytest.fixture()
def populated(client, admin, technician, member, other_member, session_factory):
    """Seed data covering every KPI computed by the analytics service."""
    today = utc_now().date()
    hall = make_facility(
        client,
        admin["headers"],
        name="Seminar Hall",
        building="A Block",
        facility_type="Seminar Hall",
        capacity=120,
    )
    lab = make_facility(
        client,
        admin["headers"],
        name="Lab 1",
        building="B Block",
        facility_type="Lab",
        capacity=40,
    )
    client.patch(
        f"/api/v1/facilities/{lab['id']}",
        headers=admin["headers"],
        json={"status": "under_maintenance"},
    )

    approved = make_booking(
        client, member["headers"], hall["id"], future(24), future(26)
    )
    client.post(
        f"/api/v1/bookings/{approved['id']}/approve",
        headers=admin["headers"],
        json={},
    )
    make_booking(client, other_member["headers"], hall["id"], future(30), future(31))
    rejected = make_booking(
        client, member["headers"], hall["id"], future(40), future(41)
    )
    client.post(
        f"/api/v1/bookings/{rejected['id']}/reject",
        headers=admin["headers"],
        json={"reason": "Clash with examination"},
    )

    # Issue 1: complete happy path with feedback.
    resolved_issue = make_issue(
        client, member["headers"], hall["id"], category="electrical", urgency="high"
    )
    resolved_wo = assign_work_order(
        client,
        admin["headers"],
        resolved_issue["id"],
        technician["id"],
        priority="high",
    )
    wo_url = f"/api/v1/work-orders/{resolved_wo['id']}"
    client.post(f"{wo_url}/start", headers=technician["headers"])
    client.post(
        f"{wo_url}/resolve",
        headers=technician["headers"],
        json={
            "resolution_notes": "Replaced the faulty switch",
            "time_spent_minutes": 45,
        },
    )
    client.post(
        f"/api/v1/issues/{resolved_issue['id']}/feedback",
        headers=member["headers"],
        json={"rating": 4, "comment": "Quick response"},
    )

    # Issue 2: still open and unassigned.
    make_issue(
        client, other_member["headers"], lab["id"], category="plumbing", urgency="low"
    )

    # Issue 3: assigned work order that is overdue and escalated.
    overdue_issue = make_issue(
        client, member["headers"], hall["id"], category="civil", urgency="medium"
    )
    overdue_wo = assign_work_order(
        client, admin["headers"], overdue_issue["id"], technician["id"], priority="low"
    )
    with session_factory() as session:
        work_order = session.get(WorkOrder, overdue_wo["id"])
        work_order.sla_due_at = utc_now() - timedelta(hours=2)
        session.commit()
    escalate = client.post(
        "/api/v1/work-orders/escalate-overdue", headers=admin["headers"]
    )
    assert [item["id"] for item in escalate.json()] == [overdue_wo["id"]]

    # Assets and maintenance plans.
    generator = make_asset(
        client,
        admin["headers"],
        hall["id"],
        name="Diesel Generator 1",
        asset_type="electrical",
        serial_number="GEN-2026-001",
    )
    make_plan(
        client,
        admin["headers"],
        generator["id"],
        task_name="Quarterly DG load test",
        frequency="quarterly",
        start_date=today - timedelta(days=10),
    )
    make_plan(
        client,
        admin["headers"],
        generator["id"],
        task_name="Monthly DG soak test",
        frequency="monthly",
        start_date=today + timedelta(days=5),
    )
    chiller = make_asset(
        client,
        admin["headers"],
        lab["id"],
        name="Chiller 1",
        asset_type="hvac",
        serial_number="CHL-2026-001",
        location_detail="Terrace",
    )
    client.patch(
        f"/api/v1/assets/{chiller['id']}",
        headers=admin["headers"],
        json={"status": "under_maintenance"},
    )
    paused = make_plan(
        client,
        admin["headers"],
        chiller["id"],
        task_name="Monthly chiller service",
        frequency="monthly",
        start_date=today - timedelta(days=20),
    )
    client.patch(
        f"/api/v1/maintenance-plans/{paused['id']}",
        headers=admin["headers"],
        json={"is_active": False},
    )

    return {
        "hall": hall,
        "lab": lab,
        "resolved_issue": resolved_issue,
        "overdue_wo": overdue_wo,
        "generator": generator,
    }


def test_overview_kpis_reflect_operational_data(client, admin, populated):
    response = client.get("/api/v1/analytics/overview", headers=admin["headers"])
    assert response.status_code == 200
    body = response.json()

    assert body["facilities_total"] == 2
    assert body["facilities_available"] == 1
    assert body["facilities_under_maintenance"] == 1
    assert body["bookings_total"] == 3
    assert body["bookings_pending"] == 1
    assert body["bookings_approved"] == 1
    assert body["issues_total"] == 3
    assert body["issues_open"] == 2
    assert body["issues_resolved"] == 1
    assert body["issues_closed"] == 0
    assert body["work_orders_total"] == 2
    assert body["work_orders_overdue"] == 1
    assert body["avg_response_hours"] is not None
    assert body["avg_response_hours"] >= 0
    assert body["avg_resolution_hours"] is not None
    assert body["avg_resolution_hours"] >= 0
    assert body["avg_feedback_rating"] == 4.0
    assert body["assets_total"] == 2
    assert body["assets_under_maintenance"] == 1
    assert body["maintenance_plans_active"] == 2
    assert body["maintenance_plans_due"] == 1
    assert body["maintenance_plans_overdue"] == 1


def test_issue_analytics_breakdowns_and_quality_metrics(client, admin, populated):
    response = client.get("/api/v1/analytics/issues", headers=admin["headers"])
    assert response.status_code == 200
    body = response.json()

    assert body["total"] == 3
    assert _by_label(body["by_status"]) == {
        "open": 1,
        "assigned": 1,
        "in_progress": 0,
        "blocked": 0,
        "resolved": 1,
        "closed": 0,
    }
    assert _by_label(body["by_category"]) == {
        "electrical": 1,
        "plumbing": 1,
        "civil": 1,
        "hvac": 0,
        "mechanical": 0,
        "lift": 0,
        "fire_safety": 0,
        "other": 0,
    }
    assert _by_label(body["by_urgency"]) == {"low": 1, "medium": 1, "high": 1}
    assert body["avg_resolution_hours"] is not None
    assert body["avg_resolution_hours"] >= 0
    assert body["avg_feedback_rating"] == 4.0


def test_work_order_analytics(client, admin, populated):
    response = client.get("/api/v1/analytics/work-orders", headers=admin["headers"])
    assert response.status_code == 200
    body = response.json()

    assert body["total"] == 2
    assert _by_label(body["by_status"]) == {
        "assigned": 1,
        "in_progress": 0,
        "blocked": 0,
        "resolved": 1,
        "closed": 0,
    }
    assert _by_label(body["by_priority"]) == {
        "low": 1,
        "medium": 0,
        "high": 1,
        "critical": 0,
    }
    assert body["overdue"] == 1
    assert body["escalated"] == 1
    assert body["avg_time_spent_minutes"] == 45.0


def test_facility_analytics(client, admin, populated):
    response = client.get("/api/v1/analytics/facilities", headers=admin["headers"])
    assert response.status_code == 200
    body = response.json()

    assert _by_label(body["by_status"]) == {
        "available": 1,
        "under_maintenance": 1,
        "closed": 0,
    }
    assert _by_label(body["by_building"]) == {"A Block": 1, "B Block": 1}
    assert _by_label(body["bookings_by_status"]) == {
        "pending": 1,
        "approved": 1,
        "rejected": 1,
        "cancelled": 0,
    }
    assert len(body["top_facilities"]) == 1
    top = body["top_facilities"][0]
    assert top["facility_id"] == populated["hall"]["id"]
    assert top["facility_name"] == "Seminar Hall"
    assert top["approved_bookings"] == 1
    assert top["approved_hours"] == 2.0


def test_asset_analytics(client, admin, populated):
    response = client.get("/api/v1/analytics/assets", headers=admin["headers"])
    assert response.status_code == 200
    body = response.json()

    assert body["total"] == 2
    assert _by_label(body["by_type"]) == {
        "electrical": 1,
        "plumbing": 0,
        "civil": 0,
        "hvac": 1,
        "mechanical": 0,
        "lift": 0,
        "fire_safety": 0,
        "furniture": 0,
        "it_equipment": 0,
        "other": 0,
    }
    assert _by_label(body["by_status"]) == {
        "in_service": 1,
        "under_maintenance": 1,
        "retired": 0,
    }
    assert body["maintenance_due"] == 1
    assert body["maintenance_overdue"] == 1


def test_analytics_empty_database_returns_zero_metrics(client, admin):
    overview = client.get("/api/v1/analytics/overview", headers=admin["headers"]).json()
    assert overview["facilities_total"] == 0
    assert overview["avg_response_hours"] is None
    assert overview["avg_resolution_hours"] is None
    assert overview["avg_feedback_rating"] is None

    facilities = client.get(
        "/api/v1/analytics/facilities", headers=admin["headers"]
    ).json()
    assert facilities["top_facilities"] == []
    assert facilities["by_building"] == []

    work_orders = client.get(
        "/api/v1/analytics/work-orders", headers=admin["headers"]
    ).json()
    assert work_orders["avg_time_spent_minutes"] is None


def test_analytics_requires_admin_role(client, member, technician):
    endpoints = (
        "/api/v1/analytics/overview",
        "/api/v1/analytics/issues",
        "/api/v1/analytics/work-orders",
        "/api/v1/analytics/facilities",
        "/api/v1/analytics/assets",
    )
    for endpoint in endpoints:
        assert client.get(endpoint).status_code == 401
        assert client.get(endpoint, headers=member["headers"]).status_code == 403
        assert client.get(endpoint, headers=technician["headers"]).status_code == 403
