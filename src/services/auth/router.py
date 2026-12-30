"""HTTP routes for authentication, user administration and audit logs."""

from fastapi import APIRouter, status

from src.config import get_settings
from src.dependencies import AdminUser, CurrentUser, DbSession
from src.models import User
from src.security import create_access_token
from src.services.auth import service
from src.services.auth.schemas import (
    AuditLogOut,
    LoginRequest,
    RegisterRequest,
    Role,
    TokenResponse,
    UserOut,
    UserUpdateRequest,
)

router = APIRouter(prefix="/auth", tags=["auth"])
users_router = APIRouter(prefix="/users", tags=["users"])
audit_router = APIRouter(prefix="/audit-logs", tags=["audit"])


def _token_response(user: User) -> TokenResponse:
    settings = get_settings()
    token = create_access_token(user.id, user.role)
    return TokenResponse(
        access_token=token,
        expires_in_minutes=settings.jwt_expire_minutes,
        user=UserOut.model_validate(user),
    )


@router.post(
    "/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED
)
def register(payload: RegisterRequest, db: DbSession) -> TokenResponse:
    """Create a member account and return an access token."""
    user = service.register_user(db, payload)
    return _token_response(user)


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: DbSession) -> TokenResponse:
    """Exchange email and password for a JWT access token."""
    user = service.authenticate_user(db, payload)
    return _token_response(user)


@router.get("/me", response_model=UserOut)
def read_current_user(current_user: CurrentUser) -> UserOut:
    """Return the profile of the authenticated user."""
    return UserOut.model_validate(current_user)


@users_router.get("", response_model=list[UserOut])
def list_users(
    admin: AdminUser,
    db: DbSession,
    role: Role | None = None,
    is_active: bool | None = None,
) -> list[UserOut]:
    """List all users, optionally filtered by role or active flag."""
    users = service.list_users(db, role=role, is_active=is_active)
    return [UserOut.model_validate(user) for user in users]


@users_router.patch("/{user_id}", response_model=UserOut)
def update_user(
    user_id: int,
    payload: UserUpdateRequest,
    admin: AdminUser,
    db: DbSession,
) -> UserOut:
    """Change a user's role, active flag or name."""
    user = service.update_user(db, admin, user_id, payload)
    return UserOut.model_validate(user)


@audit_router.get("", response_model=list[AuditLogOut])
def list_audit_logs(
    admin: AdminUser,
    db: DbSession,
    entity_type: str | None = None,
    action: str | None = None,
    limit: int = 100,
) -> list[AuditLogOut]:
    """Return recent audit-log entries (newest first)."""
    capped_limit = max(1, min(limit, 500))
    logs = service.list_audit_logs(
        db, entity_type=entity_type, action=action, limit=capped_limit
    )
    return [AuditLogOut.model_validate(log) for log in logs]
