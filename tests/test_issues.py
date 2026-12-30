"""Tests for complaints, work orders, SLA escalation and feedback."""

from datetime import datetime, timedelta

import pytest

from src.config import get_settings
from src.models import WorkOrder, utc_now
from tests.helpers import (
    assign_work_order,
    make_facility,
    make_issue,
)


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value)


@pytest.fixture()
def facility(client, admin):
    return make_facility(client, admin["headers"])


# ---------------------------------------------------------------------------
# Issues
# ---------------------------------------------------------------------------


def test_member_can_report_issue(client, member, facility):
    response = client.post(
        "/api/v1/issues",
        headers=member["headers"],
        json={
            "facility_id": facility["id"],
            "category": "electrical",
            "description": "Lights in the west corridor are flickering",
            "urgency": "high",
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "open"
    assert body["ticket_number"] == f"IFM-{body['id']:06d}"
    assert body["reporter_id"] == member["id"]
    assert body["feedback_rating"] is None

    detail = client.get(f"/api/v1/issues/{body['id']}", headers=member["headers"])
    assert detail.status_code == 200
    payload = detail.json()
    assert payload["work_order"] is None
    assert [entry["status"] for entry in payload["history"]] == ["open"]
    assert payload["history"][0]["changed_by"] == member["id"]


def test_issue_validation_and_unknown_facility(client, member):
    invalid_category = client.post(
        "/api/v1/issues",
        headers=member["headers"],
        json={
            "facility_id": 1,
            "category": "cosmic_rays",
            "description": "Something is wrong with the building",
        },
    )
    short_description = client.post(
        "/api/v1/issues",
        headers=member["headers"],
        json={"facility_id": 1, "category": "civil", "description": "bad"},
    )
    missing_facility = client.post(
        "/api/v1/issues",
        headers=member["headers"],
        json={
            "facility_id": 9999,
            "category": "civil",
            "description": "Crack in the staircase wall",
        },
    )
    assert invalid_category.status_code == 422
    assert short_description.status_code == 422
    assert missing_facility.status_code == 404


def test_issue_visibility_depends_on_role(
    client, admin, technician, other_technician, member, other_member, facility
):
    first = make_issue(client, member["headers"], facility["id"], category="electrical")
    second = make_issue(client, member["headers"], facility["id"], category="plumbing")
    third = make_issue(
        client, other_member["headers"], facility["id"], category="civil"
    )
    assign_work_order(client, admin["headers"], first["id"], technician["id"])

    own = client.get("/api/v1/issues", headers=member["headers"])
    admin_all = client.get("/api/v1/issues", headers=admin["headers"])
    technician_assigned = client.get("/api/v1/issues", headers=technician["headers"])
    other_tech = client.get("/api/v1/issues", headers=other_technician["headers"])

    assert {item["id"] for item in own.json()} == {first["id"], second["id"]}
    assert {item["id"] for item in admin_all.json()} == {
        first["id"],
        second["id"],
        third["id"],
    }
    assert [item["id"] for item in technician_assigned.json()] == [first["id"]]
    assert other_tech.json() == []

    # Filters
    by_category = client.get(
        "/api/v1/issues", headers=admin["headers"], params={"category": "civil"}
    )
    by_status = client.get(
        "/api/v1/issues", headers=admin["headers"], params={"status": "assigned"}
    )
    by_urgency = client.get(
        "/api/v1/issues", headers=admin["headers"], params={"urgency": "medium"}
    )
    by_facility = client.get(
        "/api/v1/issues",
        headers=admin["headers"],
        params={"facility_id": facility["id"]},
    )
    assert [item["id"] for item in by_category.json()] == [third["id"]]
    assert [item["id"] for item in by_status.json()] == [first["id"]]
    assert len(by_urgency.json()) == 3
    assert len(by_facility.json()) == 3


def test_issue_detail_access_control(
    client, admin, technician, other_technician, member, other_member, facility
):
    issue = make_issue(client, member["headers"], facility["id"])
    url = f"/api/v1/issues/{issue['id']}"

    assert client.get(url, headers=member["headers"]).status_code == 200
    assert client.get(url, headers=admin["headers"]).status_code == 200
    assert client.get(url, headers=other_member["headers"]).status_code == 403
    assert client.get(url, headers=technician["headers"]).status_code == 403

    assign_work_order(client, admin["headers"], issue["id"], technician["id"])
    assert client.get(url, headers=technician["headers"]).status_code == 200
    assert client.get(url, headers=other_technician["headers"]).status_code == 403
    assert (
        client.get("/api/v1/issues/9999", headers=admin["headers"]).status_code == 404
    )


def test_issue_history_endpoint(client, admin, member, other_member, facility):
    issue = make_issue(client, member["headers"], facility["id"])
    url = f"/api/v1/issues/{issue['id']}/history"

    owner = client.get(url, headers=member["headers"])
    forbidden = client.get(url, headers=other_member["headers"])
    history = client.get(url, headers=admin["headers"])
    assert owner.status_code == 200
    assert forbidden.status_code == 403
    assert history.status_code == 200
    assert [entry["status"] for entry in history.json()] == ["open"]


# ---------------------------------------------------------------------------
# Assignment and SLA
# ---------------------------------------------------------------------------


def test_only_admin_can_assign_and_target_must_be_active_technician(
    client, admin, technician, member, other_member, facility
):
    issue = make_issue(client, member["headers"], facility["id"])
    url = f"/api/v1/issues/{issue['id']}/assign"
    body = {"technician_id": technician["id"], "priority": "high"}

    assert client.post(url, headers=member["headers"], json=body).status_code == 403
    assert client.post(url, headers=technician["headers"], json=body).status_code == 403

    assign_to_member = client.post(
        url, headers=admin["headers"], json={"technician_id": other_member["id"]}
    )
    assign_to_unknown = client.post(
        url, headers=admin["headers"], json={"technician_id": 9999}
    )
    # Deactivate the technician and verify assignment is rejected.
    client.patch(
        f"/api/v1/users/{technician['id']}",
        headers=admin["headers"],
        json={"is_active": False},
    )
    assign_to_inactive = client.post(url, headers=admin["headers"], json=body)
    unknown_issue = client.post(
        "/api/v1/issues/9999/assign", headers=admin["headers"], json=body
    )

    assert assign_to_member.status_code == 400
    assert assign_to_unknown.status_code == 400
    assert assign_to_inactive.status_code == 400
    assert unknown_issue.status_code == 404


def test_assign_creates_work_order_and_updates_issue(
    client, admin, technician, member, facility
):
    issue = make_issue(client, member["headers"], facility["id"], urgency="high")
    work_order = assign_work_order(
        client, admin["headers"], issue["id"], technician["id"], note="Send electrician"
    )

    assert work_order["status"] == "assigned"
    assert work_order["priority"] == "high"
    assert work_order["technician_id"] == technician["id"]
    assert work_order["work_order_number"] == f"WO-{work_order['id']:06d}"
    assert work_order["escalation_level"] == 0
    assert work_order["sla_breached"] is False

    detail = client.get(
        f"/api/v1/issues/{issue['id']}", headers=admin["headers"]
    ).json()
    assert detail["status"] == "assigned"
    assert detail["work_order"]["id"] == work_order["id"]
    assert [entry["status"] for entry in detail["history"]] == ["open", "assigned"]
    assert detail["history"][-1]["note"] == "Send electrician"


def test_assign_defaults_priority_to_issue_urgency(
    client, admin, technician, member, facility
):
    issue = make_issue(client, member["headers"], facility["id"], urgency="high")
    response = client.post(
        f"/api/v1/issues/{issue['id']}/assign",
        headers=admin["headers"],
        json={"technician_id": technician["id"]},
    )
    assert response.status_code == 201
    assert response.json()["priority"] == "high"


@pytest.mark.parametrize(
    "priority,expected_hours",
    [
        ("low", 72),
        ("medium", 48),
        ("high", 24),
        ("critical", 4),
    ],
)
def test_sla_due_time_uses_configured_hours_for_priority(
    client, admin, technician, member, facility, priority, expected_hours
):
    settings = get_settings()
    assert settings.sla_hours[priority] == expected_hours
    issue = make_issue(client, member["headers"], facility["id"])

    work_order = assign_work_order(
        client, admin["headers"], issue["id"], technician["id"], priority=priority
    )
    assigned_at = _parse(work_order["assigned_at"])
    due_at = _parse(work_order["sla_due_at"])
    assert (
        timedelta(hours=expected_hours) - timedelta(seconds=2)
        <= (due_at - assigned_at)
        <= timedelta(hours=expected_hours) + timedelta(seconds=2)
    )


def test_duplicate_assignment_is_conflict(client, admin, technician, member, facility):
    issue = make_issue(client, member["headers"], facility["id"])
    assign_work_order(client, admin["headers"], issue["id"], technician["id"])

    second = client.post(
        f"/api/v1/issues/{issue['id']}/assign",
        headers=admin["headers"],
        json={"technician_id": technician["id"], "priority": "low"},
    )
    assert second.status_code == 409


# ---------------------------------------------------------------------------
# Work-order workflow
# ---------------------------------------------------------------------------


def test_work_order_list_and_detail_access(
    client, admin, technician, other_technician, member, facility
):
    first_issue = make_issue(client, member["headers"], facility["id"])
    second_issue = make_issue(client, member["headers"], facility["id"])
    first = assign_work_order(
        client,
        admin["headers"],
        first_issue["id"],
        technician["id"],
        priority="critical",
    )
    second = assign_work_order(
        client,
        admin["headers"],
        second_issue["id"],
        other_technician["id"],
        priority="low",
    )

    member_list = client.get("/api/v1/work-orders", headers=member["headers"])
    tech_list = client.get("/api/v1/work-orders", headers=technician["headers"])
    admin_list = client.get("/api/v1/work-orders", headers=admin["headers"])
    admin_filtered = client.get(
        "/api/v1/work-orders",
        headers=admin["headers"],
        params={"priority": "critical", "technician_id": technician["id"]},
    )
    assert member_list.status_code == 403
    assert [item["id"] for item in tech_list.json()] == [first["id"]]
    assert {item["id"] for item in admin_list.json()} == {first["id"], second["id"]}
    assert [item["id"] for item in admin_filtered.json()] == [first["id"]]

    assert (
        client.get(
            f"/api/v1/work-orders/{first['id']}", headers=technician["headers"]
        ).status_code
        == 200
    )
    assert (
        client.get(
            f"/api/v1/work-orders/{first['id']}", headers=other_technician["headers"]
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/work-orders/{second['id']}", headers=member["headers"]
        ).status_code
        == 403
    )
    assert (
        client.get("/api/v1/work-orders/9999", headers=admin["headers"]).status_code
        == 404
    )


def test_full_work_order_lifecycle(
    client, admin, technician, other_technician, member, facility
):
    issue = make_issue(client, member["headers"], facility["id"])
    work_order = assign_work_order(
        client, admin["headers"], issue["id"], technician["id"], priority="high"
    )
    wo_url = f"/api/v1/work-orders/{work_order['id']}"

    started = client.post(f"{wo_url}/start", headers=technician["headers"], json={})
    assert started.status_code == 200
    assert started.json()["status"] == "in_progress"
    assert started.json()["started_at"] is not None
    first_started_at = started.json()["started_at"]

    # A second technician cannot touch the work order.
    assert (
        client.post(f"{wo_url}/start", headers=other_technician["headers"]).status_code
        == 403
    )

    blocked = client.post(
        f"{wo_url}/block",
        headers=technician["headers"],
        json={"note": "Waiting for a replacement circuit breaker"},
    )
    assert blocked.status_code == 200
    assert blocked.json()["status"] == "blocked"

    resumed = client.post(f"{wo_url}/start", headers=technician["headers"], json={})
    assert resumed.status_code == 200
    assert resumed.json()["status"] == "in_progress"
    assert resumed.json()["started_at"] == first_started_at

    resolved = client.post(
        f"{wo_url}/resolve",
        headers=technician["headers"],
        json={
            "resolution_notes": "Replaced the breaker and tested the circuit",
            "time_spent_minutes": 75,
            "parts_used": "32A MCB x1",
        },
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"
    assert resolved.json()["time_spent_minutes"] == 75
    assert resolved.json()["parts_used"] == "32A MCB x1"
    assert resolved.json()["resolved_at"] is not None

    # Technicians cannot verify and close their own work.
    assert (
        client.post(f"{wo_url}/close", headers=technician["headers"]).status_code == 403
    )
    closed = client.post(
        f"{wo_url}/close",
        headers=admin["headers"],
        json={"note": "Verified by estate office"},
    )
    assert closed.status_code == 200
    assert closed.json()["status"] == "closed"
    assert closed.json()["closed_at"] is not None

    detail = client.get(
        f"/api/v1/issues/{issue['id']}", headers=member["headers"]
    ).json()
    assert detail["status"] == "closed"
    assert detail["resolved_at"] is not None
    assert detail["work_order"]["status"] == "closed"
    assert [entry["status"] for entry in detail["history"]] == [
        "open",
        "assigned",
        "in_progress",
        "blocked",
        "in_progress",
        "resolved",
        "closed",
    ]
    assert detail["history"][-1]["note"] == "Verified by estate office"


def test_invalid_work_order_transitions_are_conflicts(
    client, admin, technician, member, facility
):
    issue = make_issue(client, member["headers"], facility["id"])
    work_order = assign_work_order(
        client, admin["headers"], issue["id"], technician["id"]
    )
    wo_url = f"/api/v1/work-orders/{work_order['id']}"

    # Cannot block or resolve before starting, cannot close before resolving.
    assert (
        client.post(
            f"{wo_url}/block", headers=technician["headers"], json={"note": "No reason"}
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"{wo_url}/resolve",
            headers=technician["headers"],
            json={"resolution_notes": "Done already"},
        ).status_code
        == 409
    )
    assert client.post(f"{wo_url}/close", headers=admin["headers"]).status_code == 409
    assert (
        client.post(f"{wo_url}/start", headers=technician["headers"]).status_code == 200
    )
    assert (
        client.post(f"{wo_url}/start", headers=technician["headers"]).status_code == 409
    )


def test_block_requires_reason_and_resolve_requires_notes(
    client, admin, technician, member, facility
):
    issue = make_issue(client, member["headers"], facility["id"])
    work_order = assign_work_order(
        client, admin["headers"], issue["id"], technician["id"]
    )
    wo_url = f"/api/v1/work-orders/{work_order['id']}"
    client.post(f"{wo_url}/start", headers=technician["headers"])

    empty_reason = client.post(
        f"{wo_url}/block", headers=technician["headers"], json={"note": "  "}
    )
    missing_notes = client.post(
        f"{wo_url}/resolve", headers=technician["headers"], json={}
    )
    too_short = client.post(
        f"{wo_url}/resolve",
        headers=technician["headers"],
        json={"resolution_notes": "ok"},
    )
    negative_time = client.post(
        f"{wo_url}/resolve",
        headers=technician["headers"],
        json={"resolution_notes": "Replaced the lamp", "time_spent_minutes": -5},
    )
    assert empty_reason.status_code == 400
    assert missing_notes.status_code == 422
    assert too_short.status_code == 422
    assert negative_time.status_code == 422


def test_blocked_work_order_can_be_resolved_directly(
    client, admin, technician, member, facility
):
    issue = make_issue(client, member["headers"], facility["id"])
    work_order = assign_work_order(
        client, admin["headers"], issue["id"], technician["id"]
    )
    wo_url = f"/api/v1/work-orders/{work_order['id']}"
    client.post(f"{wo_url}/start", headers=technician["headers"])
    client.post(
        f"{wo_url}/block",
        headers=technician["headers"],
        json={"note": "Spare part unavailable"},
    )

    resolved = client.post(
        f"{wo_url}/resolve",
        headers=technician["headers"],
        json={"resolution_notes": "Part procured and replaced"},
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"
    issue_detail = client.get(
        f"/api/v1/issues/{issue['id']}", headers=admin["headers"]
    ).json()
    assert issue_detail["status"] == "resolved"
    assert [entry["status"] for entry in issue_detail["history"]] == [
        "open",
        "assigned",
        "in_progress",
        "blocked",
        "resolved",
    ]


def test_resolved_issue_cannot_be_assigned_again(
    client, admin, technician, member, facility
):
    issue = make_issue(client, member["headers"], facility["id"])
    work_order = assign_work_order(
        client, admin["headers"], issue["id"], technician["id"]
    )
    wo_url = f"/api/v1/work-orders/{work_order['id']}"
    client.post(f"{wo_url}/start", headers=technician["headers"])
    client.post(
        f"{wo_url}/resolve",
        headers=technician["headers"],
        json={"resolution_notes": "Fixed the fault"},
    )

    reassign = client.post(
        f"/api/v1/issues/{issue['id']}/assign",
        headers=admin["headers"],
        json={"technician_id": technician["id"]},
    )
    assert reassign.status_code == 409


# ---------------------------------------------------------------------------
# SLA escalation
# ---------------------------------------------------------------------------


def _age_work_order(
    session_factory, work_order_id: int, hours_overdue: int = 2
) -> None:
    with session_factory() as session:
        work_order = session.get(WorkOrder, work_order_id)
        work_order.sla_due_at = utc_now() - timedelta(hours=hours_overdue)
        session.commit()


def test_overdue_filter_and_escalation_are_admin_only_and_idempotent(
    client, admin, technician, member, facility, session_factory
):
    overdue_issue = make_issue(client, member["headers"], facility["id"])
    fresh_issue = make_issue(client, member["headers"], facility["id"])
    overdue = assign_work_order(
        client, admin["headers"], overdue_issue["id"], technician["id"]
    )
    fresh = assign_work_order(
        client, admin["headers"], fresh_issue["id"], technician["id"]
    )
    _age_work_order(session_factory, overdue["id"])

    overdue_list = client.get(
        "/api/v1/work-orders",
        headers=admin["headers"],
        params={"overdue_only": True},
    )
    assert [item["id"] for item in overdue_list.json()] == [overdue["id"]]
    fetched = client.get(
        f"/api/v1/work-orders/{overdue['id']}", headers=admin["headers"]
    ).json()
    assert fetched["sla_breached"] is True
    assert fetched["escalation_level"] == 0

    assert (
        client.post(
            "/api/v1/work-orders/escalate-overdue", headers=member["headers"]
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/work-orders/escalate-overdue", headers=technician["headers"]
        ).status_code
        == 403
    )

    first_run = client.post(
        "/api/v1/work-orders/escalate-overdue", headers=admin["headers"]
    )
    assert first_run.status_code == 200
    escalated = first_run.json()
    assert [item["id"] for item in escalated] == [overdue["id"]]
    assert escalated[0]["escalation_level"] == 1
    assert escalated[0]["escalated_at"] is not None

    second_run = client.post(
        "/api/v1/work-orders/escalate-overdue", headers=admin["headers"]
    )
    assert second_run.status_code == 200
    assert second_run.json() == []

    # The fresh work order remains untouched.
    fresh_fetched = client.get(
        f"/api/v1/work-orders/{fresh['id']}", headers=admin["headers"]
    ).json()
    assert fresh_fetched["escalation_level"] == 0
    assert fresh_fetched["sla_breached"] is False

    logs = client.get(
        "/api/v1/audit-logs",
        headers=admin["headers"],
        params={"action": "work_order.escalated"},
    ).json()
    assert len(logs) == 1
    assert logs[0]["entity_id"] == overdue["id"]


def test_resolved_or_closed_work_orders_are_not_escalated(
    client, admin, technician, member, facility, session_factory
):
    issue = make_issue(client, member["headers"], facility["id"])
    work_order = assign_work_order(
        client, admin["headers"], issue["id"], technician["id"]
    )
    wo_url = f"/api/v1/work-orders/{work_order['id']}"
    client.post(f"{wo_url}/start", headers=technician["headers"])
    client.post(
        f"{wo_url}/resolve",
        headers=technician["headers"],
        json={"resolution_notes": "Fixed before the SLA expired"},
    )
    _age_work_order(session_factory, work_order["id"])

    run = client.post("/api/v1/work-orders/escalate-overdue", headers=admin["headers"])
    assert run.status_code == 200
    assert run.json() == []
    fetched = client.get(wo_url, headers=admin["headers"]).json()
    assert fetched["sla_breached"] is False
    assert fetched["escalation_level"] == 0


# ---------------------------------------------------------------------------
# Feedback
# ---------------------------------------------------------------------------


def _resolve_issue(client, admin, technician, member, issue_id):
    work_order = assign_work_order(client, admin["headers"], issue_id, technician["id"])
    wo_url = f"/api/v1/work-orders/{work_order['id']}"
    client.post(f"{wo_url}/start", headers=technician["headers"])
    response = client.post(
        f"{wo_url}/resolve",
        headers=technician["headers"],
        json={"resolution_notes": "Replaced faulty component"},
    )
    assert response.status_code == 200
    return work_order


def test_feedback_rules(client, admin, technician, member, other_member, facility):
    issue = make_issue(client, member["headers"], facility["id"])
    url = f"/api/v1/issues/{issue['id']}/feedback"

    before_resolution = client.post(url, headers=member["headers"], json={"rating": 4})
    assert before_resolution.status_code == 409

    _resolve_issue(client, admin, technician, member, issue["id"])

    not_reporter = client.post(url, headers=other_member["headers"], json={"rating": 5})
    admin_attempt = client.post(url, headers=admin["headers"], json={"rating": 5})
    invalid_rating = client.post(url, headers=member["headers"], json={"rating": 6})
    blank_rating = client.post(url, headers=member["headers"], json={})
    assert not_reporter.status_code == 403
    assert admin_attempt.status_code == 403
    assert invalid_rating.status_code == 422
    assert blank_rating.status_code == 422

    accepted = client.post(
        url,
        headers=member["headers"],
        json={"rating": 4, "comment": "Fixed quickly, but the corridor was dusty"},
    )
    assert accepted.status_code == 200
    body = accepted.json()
    assert body["feedback_rating"] == 4
    assert body["feedback_comment"] == "Fixed quickly, but the corridor was dusty"
    assert body["feedback_at"] is not None

    duplicate = client.post(url, headers=member["headers"], json={"rating": 5})
    assert duplicate.status_code == 409


def test_feedback_allowed_after_closure(client, admin, technician, member, facility):
    issue = make_issue(client, member["headers"], facility["id"])
    work_order = _resolve_issue(client, admin, technician, member, issue["id"])
    client.post(
        f"/api/v1/work-orders/{work_order['id']}/close", headers=admin["headers"]
    )

    response = client.post(
        f"/api/v1/issues/{issue['id']}/feedback",
        headers=member["headers"],
        json={"rating": 5},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "closed"
    assert response.json()["feedback_rating"] == 5
