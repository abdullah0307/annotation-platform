import json

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import require_global
from ..models import AuditLog, User
from ..permissions import AUDIT_VIEW
from ..schemas import AuditOut

router = APIRouter(prefix="/api/audit", tags=["audit"])


@router.get("", response_model=list[AuditOut])
def list_audit(
    action: str | None = Query(None, max_length=60),
    actor_id: int | None = None,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    _: User = Depends(require_global(AUDIT_VIEW)),
    db: Session = Depends(get_db),
):
    stmt = (
        select(AuditLog, User.email)
        .outerjoin(User, User.id == AuditLog.actor_id)
        .order_by(AuditLog.id.desc())
    )
    if action:
        stmt = stmt.where(AuditLog.action.startswith(action))
    if actor_id is not None:
        stmt = stmt.where(AuditLog.actor_id == actor_id)
    rows = db.execute(stmt.offset(offset).limit(limit)).all()
    return [
        AuditOut(
            id=log.id,
            created_at=log.created_at,
            actor_email=email,
            action=log.action,
            entity_type=log.entity_type,
            entity_id=log.entity_id,
            details=json.loads(log.details or "{}"),
        )
        for log, email in rows
    ]
