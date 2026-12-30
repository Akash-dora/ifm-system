"""Small helper for writing audit-log rows inside service transactions."""

from sqlalchemy.orm import Session

from src.models import AuditLog


def record_audit(
    db: Session,
    actor_id: int | None,
    action: str,
    entity_type: str,
    entity_id: int | None = None,
    details: str | None = None,
) -> None:
    """Stage an audit entry on the current session; the caller commits."""
    db.add(
        AuditLog(
            actor_id=actor_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            details=details,
        )
    )
