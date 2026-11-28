from typing import Any

from sqlalchemy.orm import Session

from phishscale.models import AuditEvent
from phishscale.security import Principal


def record(
    session: Session,
    actor: Principal,
    action: str,
    *,
    target_type: str | None = None,
    target_id: str | None = None,
    org_id: str | None = None,
    **details: Any,
) -> AuditEvent:
    event = AuditEvent(
        actor=actor.identity,
        actor_name=actor.name,
        org_id=org_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        details={k: v for k, v in details.items() if v is not None},
    )
    session.add(event)
    return event
