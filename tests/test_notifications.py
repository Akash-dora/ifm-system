"""Tests for the S6 notifications service and S5 notification analytics."""

from collections import Counter
from datetime import timedelta

import pytest
from sqlalchemy.exc import IntegrityError

from src.models import Notification, utc_now
from tests.helpers import (
    assign_work_order,
    future,
    make_asset,
    make_booking,
    make_facility,
    make_issue,
    make_plan,
)

BASE = "/api/v1"


def _notification_kinds(notifications: list[dict]) -> list[str]:
    return [item["kind"] for item in notifications]


def test_issue_creation_creates_reporter_notification(client, admin, member):
    hall = make_facility(
        client,
        admin["headers"],
        name="Notification Hall",
        building="Notification Building",
        facility_type="Hall",
        capacity=10,
    )
    issue = make_issue(client, member["headers"], hall["id"])

    response = client.get(f"{BASE}/notifications", headers=member["headers"])
    assert response.status_code == 200
    notifications = response.json()
    assert len(notifications) == 1
    assert notifications[0]["kind"] == "issue_created"
    assert notifications[0]["entity_type"] == "issue"
    assert notifications[0]["entity_id"] == issue["id"]
    assert "user_id" not in notifications[0]
    assert "dedupe_key" not in notifications[0]


def test_issue_workflow_creates_one_status_notification_per_history_change(
    client, admin, member, technician
):
    hall = make_facility(
        client,
        admin["headers"],
        name="Workflow Hall",
        building="Workflow Building",
        facility_type="Hall",
        capacity=10,
    )
    issue = make_issue(client, member["headers"], hall["id"])
    work_order = assign_work_order(
        client,
        admin["headers"],
        issue["id"],
        technician["id"],
        priority="high",
    )
    work_order_url = f"{BASE}/work-orders/{work_order['id']}"

    assert (
        client.post(
            f"{work_order_url}/start", headers=technician["headers"]
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"{work_order_url}/block",
            headers=technician["headers"],
            json={"note": "Waiting for parts"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"{work_order_url}/start", headers=technician["headers"]
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"{work_order_url}/resolve",
            headers=technician["headers"],
            json={"resolution_notes": "Fixed", "time_spent_minutes": 30},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"{work_order_url}/close", headers=admin["headers"], json={}
        ).status_code
        == 200
    )

    member_notifications = client.get(
        f"{BASE}/notifications", headers=member["headers"]
    ).json()
    assert Counter(_notification_kinds(member_notifications)) == Counter(
        {
            "issue_created": 1,
            "issue_status_changed": 6,
        }
    )

    technician_notifications = client.get(
        f"{BASE}/notifications", headers=technician["headers"]
    ).json()
    assert Counter(_notification_kinds(technician_notifications)) == Counter(
        {"work_order_assigned": 1}
    )


def test_booking_decisions_create_owner_notifications(client, admin, member):
    hall = make_facility(
        client,
        admin["headers"],
        name="Booking Notification Hall",
        building="Booking Notification Building",
        facility_type="Hall",
        capacity=10,
    )
    rejected = make_booking(
        client,
        member["headers"],
        hall["id"],
        future(24),
        future(26),
    )
    assert (
        client.post(
            f"{BASE}/bookings/{rejected['id']}/reject",
            headers=admin["headers"],
            json={"reason": "Conflict with an exam"},
        ).status_code
        == 200
    )

    approved = make_booking(
        client,
        member["headers"],
        hall["id"],
        future(30),
        future(32),
    )
    assert (
        client.post(
            f"{BASE}/bookings/{approved['id']}/approve",
            headers=admin["headers"],
            json={},
        ).status_code
        == 200
    )

    notifications = client.get(
        f"{BASE}/notifications", headers=member["headers"]
    ).json()
    assert Counter(_notification_kinds(notifications)) == Counter(
        {"booking_decided": 2}
    )
    assert {item["entity_type"] for item in notifications} == {"booking"}


def test_escalation_creates_high_priority_notifications_for_admin_and_technician(
    client, admin, member, technician, session_factory
):
    hall = make_facility(
        client,
        admin["headers"],
        name="Escalation Hall",
        building="Escalation Building",
        facility_type="Hall",
        capacity=10,
    )
    issue = make_issue(client, member["headers"], hall["id"])
    work_order = assign_work_order(
        client,
        admin["headers"],
        issue["id"],
        technician["id"],
        priority="low",
    )

    with session_factory() as session:
        from src.models import WorkOrder

        order = session.get(WorkOrder, work_order["id"])
        order.sla_due_at = utc_now() - timedelta(hours=1)
        session.commit()

    escalated = client.post(
        f"{BASE}/work-orders/escalate-overdue", headers=admin["headers"]
    )
    assert escalated.status_code == 200
    assert len(escalated.json()) == 1

    admin_notifications = client.get(
        f"{BASE}/notifications", headers=admin["headers"]
    ).json()
    technician_notifications = client.get(
        f"{BASE}/notifications", headers=technician["headers"]
    ).json()
    assert any(
        item["kind"] == "work_order_escalated" and item["priority"] == "high"
        for item in admin_notifications
    )
    assert any(
        item["kind"] == "work_order_escalated" and item["priority"] == "high"
        for item in technician_notifications
    )


def test_maintenance_reminder_sweep_is_idempotent(client, admin, technician, member):
    hall = make_facility(
        client,
        admin["headers"],
        name="Plan Hall",
        building="Plan Building",
        facility_type="Hall",
        capacity=10,
    )
    asset = make_asset(
        client,
        admin["headers"],
        hall["id"],
        name="Old Chiller",
        asset_type="hvac",
        serial_number="PLAN-001",
    )
    today = utc_now().date()
    make_plan(
        client,
        admin["headers"],
        asset["id"],
        task_name="Old chiller service",
        frequency="monthly",
        start_date=today - timedelta(days=1),
    )

    response = client.post(
        f"{BASE}/notifications/maintenance-reminders",
        headers=admin["headers"],
        params={"within_days": 0},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["plans_scanned"] == 1
    assert body["notifications_created"] == 2
    assert body["duplicates_skipped"] == 0
    assert body["overdue_plans"] == 1

    second = client.post(
        f"{BASE}/notifications/maintenance-reminders",
        headers=admin["headers"],
        params={"within_days": 0},
    )
    assert second.status_code == 200
    assert second.json()["notifications_created"] == 0
    assert second.json()["duplicates_skipped"] == 2

    technician_notifications = client.get(
        f"{BASE}/notifications", headers=technician["headers"]
    ).json()
    assert [item["kind"] for item in technician_notifications] == ["maintenance_due"]

    filtered = client.get(
        f"{BASE}/notifications",
        headers=technician["headers"],
        params={"kind": "maintenance_due", "priority": "high"},
    )
    assert filtered.status_code == 200
    assert len(filtered.json()) == 1


def test_notification_inbox_is_scoped_limited_and_readable(
    client, admin, member, other_member
):
    hall = make_facility(
        client,
        admin["headers"],
        name="Inbox Hall",
        building="Inbox Building",
        facility_type="Hall",
        capacity=10,
    )
    for _ in range(2):
        make_issue(client, member["headers"], hall["id"])

    limited = client.get(f"{BASE}/notifications?limit=1", headers=member["headers"])
    assert limited.status_code == 200
    assert len(limited.json()) == 1

    unread_count = client.get(
        f"{BASE}/notifications/unread-count", headers=member["headers"]
    )
    assert unread_count.status_code == 200
    assert unread_count.json() == {"unread": 2, "high_priority_unread": 0, "total": 2}

    first_id = limited.json()[0]["id"]
    read_response = client.post(
        f"{BASE}/notifications/{first_id}/read", headers=member["headers"]
    )
    assert read_response.status_code == 200
    assert read_response.json()["is_read"] is True
    repeat = client.post(
        f"{BASE}/notifications/{first_id}/read", headers=member["headers"]
    )
    assert repeat.status_code == 200
    assert repeat.json()["read_at"] is not None

    other_user_read = client.post(
        f"{BASE}/notifications/{first_id}/read", headers=admin["headers"]
    )
    assert other_user_read.status_code == 404

    other_inbox = client.get(f"{BASE}/notifications", headers=other_member["headers"])
    assert other_inbox.json() == []


def test_read_all_marks_only_caller_unread(client, admin, member):
    hall = make_facility(
        client,
        admin["headers"],
        name="Read All Hall",
        building="Read All Building",
        facility_type="Hall",
        capacity=10,
    )
    make_issue(client, member["headers"], hall["id"])
    make_issue(client, member["headers"], hall["id"])

    response = client.post(f"{BASE}/notifications/read-all", headers=member["headers"])
    assert response.status_code == 200
    body = response.json()
    assert body == {"marked_read": 2, "unread": 0}
    assert client.get(
        f"{BASE}/notifications/unread-count", headers=member["headers"]
    ).json() == {
        "unread": 0,
        "high_priority_unread": 0,
        "total": 2,
    }


def test_analytics_overview_includes_notification_kpis(client, admin, member):
    hall = make_facility(
        client,
        admin["headers"],
        name="Analytics Hall",
        building="Analytics Building",
        facility_type="Hall",
        capacity=10,
    )
    make_issue(client, member["headers"], hall["id"])

    response = client.get(f"{BASE}/analytics/overview", headers=admin["headers"])
    assert response.status_code == 200
    body = response.json()
    assert body["notifications_total"] == 1
    assert body["notifications_unread"] == 1
    assert body["notifications_high_priority_unread"] == 0


def test_notification_database_constraints_and_dedupe_key(db_session, admin):
    first = Notification(
        user_id=admin["id"],
        kind="issue_created",
        title="First",
        message="First message",
        priority="normal",
        entity_type="issue",
        entity_id=1,
        dedupe_key="event:user:1",
    )
    db_session.add(first)
    db_session.commit()

    duplicate = Notification(
        user_id=admin["id"],
        kind="issue_created",
        title="Duplicate",
        message="Duplicate message",
        priority="normal",
        entity_type="issue",
        entity_id=1,
        dedupe_key="event:user:1",
    )
    db_session.add(duplicate)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    invalid_kind = Notification(
        user_id=admin["id"],
        kind="invalid",
        title="Invalid",
        message="Invalid message",
        priority="normal",
    )
    db_session.add(invalid_kind)
    with pytest.raises(IntegrityError):
        db_session.commit()


def test_maintenance_reminder_sweep_requires_admin(client, member, technician):
    unauthenticated = client.post(f"{BASE}/notifications/maintenance-reminders")
    assert unauthenticated.status_code == 401

    as_member = client.post(
        f"{BASE}/notifications/maintenance-reminders", headers=member["headers"]
    )
    assert as_member.status_code == 403

    as_technician = client.post(
        f"{BASE}/notifications/maintenance-reminders", headers=technician["headers"]
    )
    assert as_technician.status_code == 403
