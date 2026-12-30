"""Business logic for registration, login, user administration and audit logs."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.audit import record_audit
from src.exceptions import (
    AuthenticationError,
    BadRequestError,
    ConflictError,
    NotFoundError,
)
from src.models import AuditLog, User
from src.security import hash_password, verify_password
from src.services.auth.schemas import LoginRequest, RegisterRequest, UserUpdateRequest


def _normalize_email(email: str) -> str:
    return email.strip().lower()


def get_user_by_email(db: Session, email: str) -> User | None:
    """Find a user by email, ignoring case and surrounding whitespace."""
    return db.scalar(select(User).where(User.email == _normalize_email(email)))


def register_user(db: Session, payload: RegisterRequest) -> User:
    """Create a self-registered member account."""
    email = _normalize_email(payload.email)
    if get_user_by_email(db, email) is not None:
        raise ConflictError("An account with this email already exists")
    user = User(
        email=email,
        hashed_password=hash_password(payload.password),
        full_name=payload.full_name.strip(),
        role="member",
        is_active=True,
    )
    db.add(user)
    db.flush()
    record_audit(db, user.id, "user.registered", "user", user.id)
    db.commit()
    db.refresh(user)
    return user


def authenticate_user(db: Session, payload: LoginRequest) -> User:
    """Verify credentials and return the active user."""
    user = get_user_by_email(db, payload.email)
    if user is None or not verify_password(payload.password, user.hashed_password):
        raise AuthenticationError("Invalid email or password")
    if not user.is_active:
        raise AuthenticationError("Account is inactive")
    record_audit(db, user.id, "user.logged_in", "user", user.id)
    db.commit()
    db.refresh(user)
    return user


def list_users(
    db: Session,
    role: str | None = None,
    is_active: bool | None = None,
) -> list[User]:
    """List users with optional role and status filters."""
    statement = select(User).order_by(User.id)
    if role is not None:
        statement = statement.where(User.role == role)
    if is_active is not None:
        statement = statement.where(User.is_active == is_active)
    return list(db.scalars(statement))


def update_user(
    db: Session,
    actor: User,
    user_id: int,
    payload: UserUpdateRequest,
) -> User:
    """Update a user's role, active flag or name (administrator only)."""
    target = db.get(User, user_id)
    if target is None:
        raise NotFoundError("User not found")

    changes = payload.model_dump(exclude_unset=True, exclude_none=True)
    if not changes:
        raise BadRequestError("No fields were provided for update")

    new_role = changes.get("role")
    if target.id == actor.id and new_role is not None and new_role != "admin":
        raise BadRequestError("Administrators cannot remove their own admin role")

    if target.id == actor.id and changes.get("is_active") is False:
        raise BadRequestError("Administrators cannot deactivate their own account")

    if "full_name" in changes:
        changes["full_name"] = changes["full_name"].strip()

    for field, value in changes.items():
        setattr(target, field, value)

    summary = ", ".join(f"{field}={value}" for field, value in sorted(changes.items()))
    record_audit(db, actor.id, "user.updated", "user", target.id, summary)
    db.commit()
    db.refresh(target)
    return target


def list_audit_logs(
    db: Session,
    entity_type: str | None = None,
    action: str | None = None,
    limit: int = 100,
) -> list[AuditLog]:
    """Return the newest audit entries first."""
    statement = select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)
    if entity_type is not None:
        statement = statement.where(AuditLog.entity_type == entity_type)
    if action is not None:
        statement = statement.where(AuditLog.action == action)
    return list(db.scalars(statement))
