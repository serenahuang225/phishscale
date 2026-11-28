from collections.abc import Iterator
from typing import Annotated, TypeVar

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from phishscale.db import get_session
from phishscale.security import Principal, resolve_key

M = TypeVar("M")


def get_db() -> Iterator[Session]:
    yield from get_session()


DB = Annotated[Session, Depends(get_db)]


def get_principal(
    db: DB,
    authorization: Annotated[str | None, Header()] = None,
    x_api_key: Annotated[str | None, Header()] = None,
) -> Principal:
    key = x_api_key
    if not key and authorization and authorization.lower().startswith("bearer "):
        key = authorization[7:].strip()
    principal = resolve_key(db, key)
    if principal is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing or invalid API key", headers={"WWW-Authenticate": "Bearer"})
    return principal


def require_admin(principal: Annotated[Principal, Depends(get_principal)]) -> Principal:
    if not principal.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "admin key required")
    return principal


Viewer = Annotated[Principal, Depends(get_principal)]
Admin = Annotated[Principal, Depends(require_admin)]


def get_or_404(db: Session, model: type[M], object_id: str, principal: Principal | None = None) -> M:
    obj = db.get(model, object_id)
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{model.__name__.lower()} not found")
    org_id = getattr(obj, "org_id", None)
    if principal is not None and org_id is not None and not principal.can_access_org(org_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{model.__name__.lower()} not found")
    return obj
