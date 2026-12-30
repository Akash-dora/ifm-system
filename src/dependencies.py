"""Shared FastAPI dependencies for authentication and role checks."""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from src.database import get_db
from src.exceptions import AuthenticationError, ForbiddenError
from src.models import User
from src.security import decode_access_token

bearer_scheme = HTTPBearer(auto_error=False)

DbSession = Annotated[Session, Depends(get_db)]
BearerCredentials = Annotated[
    HTTPAuthorizationCredentials | None, Depends(bearer_scheme)
]


def get_current_user(credentials: BearerCredentials, db: DbSession) -> User:
    """Resolve the authenticated, active user from a Bearer token."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AuthenticationError("Not authenticated")
    payload = decode_access_token(credentials.credentials)
    try:
        user_id = int(payload.get("sub"))
    except (TypeError, ValueError) as exc:
        raise AuthenticationError("Invalid access token") from exc
    user = db.get(User, user_id)
    if user is None:
        raise AuthenticationError("Invalid access token")
    if not user.is_active:
        raise AuthenticationError("Account is inactive")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_roles(*allowed_roles: str) -> Callable[..., User]:
    """Build a dependency that only allows the listed roles."""

    def role_checker(current_user: CurrentUser) -> User:
        if current_user.role not in allowed_roles:
            raise ForbiddenError("Insufficient permissions for this operation")
        return current_user

    return role_checker


AdminUser = Annotated[User, Depends(require_roles("admin"))]
TechnicianUser = Annotated[User, Depends(require_roles("technician"))]
AdminOrTechnician = Annotated[User, Depends(require_roles("admin", "technician"))]
