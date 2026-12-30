"""Tests for registration, login, JWT handling, user administration and audit."""

from sqlalchemy import func, select

from src.bootstrap import bootstrap_admin
from src.models import AuditLog, User
from src.security import create_access_token, hash_password, verify_password
from tests.helpers import DEFAULT_PASSWORD, login_headers, register_user

# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------


def test_register_returns_token_and_member_profile(client):
    body = register_user(client, "New.User@Example.com", full_name="New User")

    assert body["token_type"] == "bearer"
    assert body["access_token"]
    assert body["user"]["email"] == "new.user@example.com"
    assert body["user"]["role"] == "member"
    assert body["user"]["is_active"] is True
    assert "hashed_password" not in body["user"]


def test_register_duplicate_email_is_conflict(client):
    register_user(client, "duplicate@example.com")

    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "DUPLICATE@example.com",
            "password": DEFAULT_PASSWORD,
            "full_name": "Copy Cat",
        },
    )
    assert response.status_code == 409


def test_register_rejects_invalid_email_and_short_password(client):
    bad_email = client.post(
        "/api/v1/auth/register",
        json={
            "email": "not-an-email",
            "password": DEFAULT_PASSWORD,
            "full_name": "Bad Email",
        },
    )
    short_password = client.post(
        "/api/v1/auth/register",
        json={
            "email": "short@example.com",
            "password": "short",
            "full_name": "Short Password",
        },
    )
    assert bad_email.status_code == 422
    assert short_password.status_code == 422


# ---------------------------------------------------------------------------
# Login and tokens
# ---------------------------------------------------------------------------


def test_login_returns_token_that_identifies_the_user(client):
    register_user(client, "login@example.com", full_name="Login User")

    response = client.post(
        "/api/v1/auth/login",
        json={"email": "login@example.com", "password": DEFAULT_PASSWORD},
    )
    assert response.status_code == 200
    token = response.json()["access_token"]

    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["email"] == "login@example.com"


def test_login_with_wrong_password_or_unknown_email_is_unauthorized(client):
    register_user(client, "wrong@example.com")

    wrong = client.post(
        "/api/v1/auth/login",
        json={"email": "wrong@example.com", "password": "NotThePassword1"},
    )
    unknown = client.post(
        "/api/v1/auth/login",
        json={"email": "ghost@example.com", "password": DEFAULT_PASSWORD},
    )
    assert wrong.status_code == 401
    assert unknown.status_code == 401


def test_inactive_account_cannot_login_or_use_existing_token(client, admin):
    register_user(client, "inactive@example.com")
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "inactive@example.com", "password": DEFAULT_PASSWORD},
    )
    assert login.status_code == 200
    user_id = login.json()["user"]["id"]
    old_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    deactivate = client.patch(
        f"/api/v1/users/{user_id}",
        headers=admin["headers"],
        json={"is_active": False},
    )
    assert deactivate.status_code == 200

    blocked_login = client.post(
        "/api/v1/auth/login",
        json={"email": "inactive@example.com", "password": DEFAULT_PASSWORD},
    )
    assert blocked_login.status_code == 401
    assert client.get("/api/v1/auth/me", headers=old_headers).status_code == 401


def test_me_requires_valid_token(client, member):
    missing = client.get("/api/v1/auth/me")
    garbage = client.get(
        "/api/v1/auth/me", headers={"Authorization": "Bearer not-a-jwt"}
    )
    unauthorized = client.get("/api/v1/auth/me", headers={"Authorization": "Basic abc"})
    assert missing.status_code == 401
    assert garbage.status_code == 401
    assert unauthorized.status_code == 401

    ok = client.get("/api/v1/auth/me", headers=member["headers"])
    assert ok.status_code == 200
    assert ok.json()["id"] == member["id"]


def test_expired_token_is_rejected(client, member):
    expired = create_access_token(member["id"], "member", expires_minutes=-1)
    response = client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {expired}"}
    )
    assert response.status_code == 401
    assert "expired" in response.json()["detail"].lower()


def test_password_hashing_round_trip():
    hashed = hash_password("Sup3rSecret!")
    assert "Sup3rSecret!" not in hashed
    assert verify_password("Sup3rSecret!", hashed) is True
    assert verify_password("wrong", hashed) is False
    assert verify_password("anything", "malformed-hash") is False


# ---------------------------------------------------------------------------
# User administration
# ---------------------------------------------------------------------------


def test_member_cannot_list_users_or_audit_logs(client, member):
    assert client.get("/api/v1/users", headers=member["headers"]).status_code == 403
    assert (
        client.get("/api/v1/audit-logs", headers=member["headers"]).status_code == 403
    )


def test_admin_can_list_and_filter_users(client, admin, technician, member):
    all_users = client.get("/api/v1/users", headers=admin["headers"])
    technicians = client.get(
        "/api/v1/users", headers=admin["headers"], params={"role": "technician"}
    )
    inactive = client.get(
        "/api/v1/users", headers=admin["headers"], params={"is_active": False}
    )

    assert all_users.status_code == 200
    assert len(all_users.json()) == 3
    assert [user["email"] for user in technicians.json()] == ["technician@example.com"]
    assert inactive.json() == []


def test_admin_can_promote_a_member_to_technician(
    client, admin, member, session_factory
):
    promoted = client.patch(
        f"/api/v1/users/{member['id']}",
        headers=admin["headers"],
        json={"role": "technician", "full_name": "Field Technician"},
    )
    assert promoted.status_code == 200
    assert promoted.json()["role"] == "technician"

    new_headers = login_headers(client, member["email"])
    me = client.get("/api/v1/auth/me", headers=new_headers)
    assert me.json()["role"] == "technician"
    assert me.json()["full_name"] == "Field Technician"

    with session_factory() as session:
        updated = session.scalar(
            select(AuditLog.action).where(
                AuditLog.entity_type == "user",
                AuditLog.entity_id == member["id"],
                AuditLog.action == "user.updated",
            )
        )
    assert updated == "user.updated"


def test_admin_cannot_demote_or_deactivate_self(client, admin):
    demote = client.patch(
        f"/api/v1/users/{admin['id']}",
        headers=admin["headers"],
        json={"role": "member"},
    )
    deactivate = client.patch(
        f"/api/v1/users/{admin['id']}",
        headers=admin["headers"],
        json={"is_active": False},
    )
    assert demote.status_code == 400
    assert deactivate.status_code == 400


def test_update_user_unknown_or_empty_payload_is_rejected(client, admin):
    unknown = client.patch(
        "/api/v1/users/9999", headers=admin["headers"], json={"role": "technician"}
    )
    assert unknown.status_code == 404

    empty = client.patch(
        f"/api/v1/users/{admin['id']}", headers=admin["headers"], json={}
    )
    assert empty.status_code == 400

    bad_role = client.patch(
        f"/api/v1/users/{admin['id']}", headers=admin["headers"], json={"role": "root"}
    )
    assert bad_role.status_code == 422


# ---------------------------------------------------------------------------
# Audit logs
# ---------------------------------------------------------------------------


def test_audit_log_records_registration_and_login_and_supports_filters(
    client, admin, member
):
    response = client.get(
        "/api/v1/audit-logs",
        headers=admin["headers"],
        params={"entity_type": "user", "action": "user.logged_in", "limit": 100},
    )
    assert response.status_code == 200
    actions = {entry["action"] for entry in response.json()}
    assert actions == {"user.logged_in"}
    assert all(entry["entity_type"] == "user" for entry in response.json())

    limited = client.get(
        "/api/v1/audit-logs", headers=admin["headers"], params={"limit": 1}
    )
    assert len(limited.json()) == 1


def test_bootstrap_admin_creates_account_once(client, db_session, monkeypatch):
    monkeypatch.setenv("ADMIN_EMAIL", "bootstrap-admin@example.com")
    monkeypatch.setenv("ADMIN_PASSWORD", "BootstrapPass123")
    monkeypatch.setenv("ADMIN_NAME", "Bootstrap Admin")

    created = bootstrap_admin(db_session)
    again = bootstrap_admin(db_session)

    assert created is not None
    assert created.role == "admin"
    assert again is not None and again.id == created.id
    count = db_session.scalar(
        select(func.count())
        .select_from(User)
        .where(User.email == "bootstrap-admin@example.com")
    )
    assert count == 1


def test_bootstrap_admin_is_noop_when_credentials_are_missing(db_session, monkeypatch):
    monkeypatch.delenv("ADMIN_EMAIL", raising=False)
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    assert bootstrap_admin(db_session) is None


# ---------------------------------------------------------------------------
# Application metadata
# ---------------------------------------------------------------------------


def test_health_root_and_openapi(client):
    health = client.get("/health")
    root = client.get("/")
    schema = client.get("/openapi.json")

    assert health.status_code == 200
    assert health.json() == {"status": "ok"}
    assert root.status_code == 200
    assert root.json()["docs"] == "/docs"
    assert schema.status_code == 200
    paths = schema.json()["paths"]
    for expected in (
        "/api/v1/auth/login",
        "/api/v1/facilities",
        "/api/v1/bookings",
        "/api/v1/issues",
        "/api/v1/work-orders",
        "/api/v1/assets",
        "/api/v1/maintenance-plans",
        "/api/v1/analytics/overview",
    ):
        assert expected in paths
