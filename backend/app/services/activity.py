"""Write entries to the permanent activity / audit log."""
from typing import Any

from sqlalchemy.orm import Session

from app.models import ActivityLog


def log_activity(
    db: Session,
    *,
    actor_id: int | None,
    action: str,
    entity_type: str,
    entity_id: int | None = None,
    task_id: int | None = None,
    details: dict[str, Any] | None = None,
    ip_address: str | None = None,
) -> ActivityLog:
    """Add an audit entry to the current transaction (caller commits)."""
    entry = ActivityLog(
        actor_id=actor_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        task_id=task_id,
        details=details or {},
        ip_address=ip_address,
    )
    db.add(entry)
    return entry
