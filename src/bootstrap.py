"""Bootstrap an administrator account from environment variables."""

import os

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.models import User
from src.security import hash_password


def bootstrap_admin(db: Session) -> User | None:
    """Create the initial admin when ADMIN_EMAIL and ADMIN_PASSWORD are set."""
    email = os.getenv("ADMIN_EMAIL", "").strip().lower()
    password = os.getenv("ADMIN_PASSWORD", "")
    if not email or not password:
        return None
    existing = db.scalar(select(User).where(User.email == email))
    if existing is not None:
        return existing
    admin = User(
        email=email,
        hashed_password=hash_password(password),
        full_name=os.getenv("ADMIN_NAME", "Facilities Administrator"),
        role="admin",
        is_active=True,
    )
    db.add(admin)
    db.commit()
    db.refresh(admin)
    return admin
