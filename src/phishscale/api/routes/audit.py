from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from phishscale.api.deps import DB, Admin
from phishscale.models import AuditEvent
from phishscale.schemas import AuditOut, Page

router = APIRouter(tags=["audit"])


@router.get("/audit", response_model=Page[AuditOut])
def list_audit(
    db: DB,
    _: Admin,
    org_id: str | None = None,
    action: str | None = None,
    target_id: str | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> Page[AuditOut]:
    query = select(AuditEvent)
    if org_id:
        query = query.where(AuditEvent.org_id == org_id)
    if action:
        query = query.where(AuditEvent.action.startswith(action))
    if target_id:
        query = query.where(AuditEvent.target_id == target_id)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(query.order_by(AuditEvent.at.desc()).offset(offset).limit(limit))
    return Page[AuditOut](items=[AuditOut.model_validate(r) for r in rows], total=total, offset=offset, limit=limit)


@router.get("/audit/actions", response_model=list[str])
def list_actions(db: DB, _: Admin) -> list[str]:
    return sorted(db.scalars(select(AuditEvent.action).distinct()))
