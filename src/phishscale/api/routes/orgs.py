from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from phishscale import audit
from phishscale.api.deps import DB, Admin, Viewer, get_or_404
from phishscale.controls import ControlError, normalize_domains, scope_active
from phishscale.models import ApiKey, Organization, utcnow
from phishscale.schemas import ApiKeyCreate, ApiKeyCreated, ApiKeyOut, Me, OrgCreate, OrgOut, ScopeUpdate
from phishscale.security import generate_key, hash_key

router = APIRouter(tags=["organizations"])


def org_out(org: Organization) -> OrgOut:
    return OrgOut.model_validate(org).model_copy(update={"scope_domains": org.scope_domains or [], "scope_active": scope_active(org)})


@router.get("/me", response_model=Me)
def whoami(principal: Viewer) -> Me:
    return Me(role=principal.role.value, org_id=principal.org_id, key_id=principal.key_id, identity=principal.identity, name=principal.name)


@router.post("/orgs", response_model=OrgOut, status_code=status.HTTP_201_CREATED)
def create_org(body: OrgCreate, db: DB, principal: Admin) -> OrgOut:
    org = Organization(name=body.name, kind=body.kind.value, scope_domains=[])
    db.add(org)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "organization name already exists")
    audit.record(db, principal, "org.created", target_type="org", target_id=org.id, org_id=org.id, name=org.name, kind=org.kind)
    db.commit()
    return org_out(org)


@router.get("/orgs", response_model=list[OrgOut])
def list_orgs(db: DB, principal: Viewer) -> list[OrgOut]:
    query = select(Organization).order_by(Organization.name)
    if not principal.is_admin:
        query = query.where(Organization.id == principal.org_id)
    return [org_out(o) for o in db.scalars(query)]


@router.get("/orgs/{org_id}", response_model=OrgOut)
def get_org(org_id: str, db: DB, principal: Viewer) -> OrgOut:
    if not principal.can_access_org(org_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "organization not found")
    return org_out(get_or_404(db, Organization, org_id))


@router.put("/orgs/{org_id}/scope", response_model=OrgOut)
def update_scope(org_id: str, body: ScopeUpdate, db: DB, principal: Admin) -> OrgOut:
    org = get_or_404(db, Organization, org_id)
    try:
        domains = normalize_domains(body.domains)
    except ControlError as exc:
        raise HTTPException(422, str(exc))
    before = list(org.scope_domains or [])
    org.scope_domains = domains
    org.scope_expires_at = body.expires_at
    org.scope_note = body.note
    audit.record(
        db, principal, "org.scope_updated", target_type="org", target_id=org.id, org_id=org.id,
        before=before, after=domains, expires_at=body.expires_at.isoformat() if body.expires_at else None,
    )
    db.commit()
    return org_out(org)


@router.post("/orgs/{org_id}/api-keys", response_model=ApiKeyCreated, status_code=status.HTTP_201_CREATED)
def create_api_key(org_id: str, body: ApiKeyCreate, db: DB, principal: Admin) -> ApiKeyCreated:
    get_or_404(db, Organization, org_id)
    key = generate_key()
    row = ApiKey(org_id=org_id, key_hash=hash_key(key), prefix=key[:10], role=body.role.value, label=body.label)
    db.add(row)
    db.flush()
    audit.record(db, principal, "key.created", target_type="api_key", target_id=row.id, org_id=org_id, role=row.role, label=row.label, prefix=row.prefix)
    db.commit()
    return ApiKeyCreated(**ApiKeyOut.model_validate(row).model_dump(), key=key)


@router.get("/orgs/{org_id}/api-keys", response_model=list[ApiKeyOut])
def list_api_keys(org_id: str, db: DB, _: Admin) -> list[ApiKey]:
    get_or_404(db, Organization, org_id)
    return list(db.scalars(select(ApiKey).where(ApiKey.org_id == org_id).order_by(ApiKey.created_at)))


@router.delete("/orgs/{org_id}/api-keys/{key_id}", response_model=ApiKeyOut)
def revoke_api_key(org_id: str, key_id: str, db: DB, principal: Admin) -> ApiKey:
    row = get_or_404(db, ApiKey, key_id)
    if row.org_id != org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "apikey not found")
    if row.revoked_at is None:
        row.revoked_at = utcnow()
        audit.record(db, principal, "key.revoked", target_type="api_key", target_id=row.id, org_id=org_id, prefix=row.prefix)
    db.commit()
    return row
