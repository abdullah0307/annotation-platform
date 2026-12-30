"""Small shared helpers: audit logging, field updates, and common lookups."""

import json
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import AuditLog, Project, ProjectMember, User
from .permissions import GLOBAL_ADMIN, MANAGER


def record(db: Session, actor: User | None, action: str, entity_type: str,
           entity_id: Any = None, details: dict | None = None) -> None:
    """Add an audit row to the current transaction. The caller commits."""
    db.add(AuditLog(
        actor_id=actor.id if actor else None,
        action=action,
        entity_type=entity_type,
        entity_id=None if entity_id is None else str(entity_id),
        details=json.dumps(details or {}, default=str),
    ))


def apply_changes(obj: Any, data: dict) -> dict:
    """Set fields on obj and return only the ones that actually changed.

    An empty string means "clear this optional field".
    """
    changed = {}
    for field, value in data.items():
        if isinstance(value, str) and value.strip() == "":
            value = None
        column = obj.__table__.columns.get(field)
        if value is None and column is not None and not column.nullable:
            raise HTTPException(422, f"{field.replace('_', ' ').capitalize()} cannot be empty")
        if getattr(obj, field) != value:
            setattr(obj, field, value)
            changed[field] = value
    return changed


def count_active_admins(db: Session) -> int:
    return db.scalar(
        select(func.count()).select_from(User).where(User.global_role == GLOBAL_ADMIN, User.is_active.is_(True))
    ) or 0


def count_managers(db: Session, project_id: int) -> int:
    return db.scalar(
        select(func.count()).select_from(ProjectMember)
        .where(ProjectMember.project_id == project_id, ProjectMember.role == MANAGER)
    ) or 0


def ensure_writable(project: Project) -> None:
    if project.status == "archived":
        raise HTTPException(409, "This project is archived and cannot be changed")
