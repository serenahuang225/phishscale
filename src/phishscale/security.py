import hashlib
import hmac
import secrets
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from phishscale.config import get_settings
from phishscale.models import ApiKey, Role


@dataclass(frozen=True)
class Principal:
    role: Role
    org_id: str | None
    key_id: str | None
    identity: str = "system"
    name: str = "system"

    @property
    def is_admin(self) -> bool:
        return self.role == Role.admin

    def can_access_org(self, org_id: str) -> bool:
        return self.is_admin or self.org_id == org_id


SYSTEM = Principal(role=Role.admin, org_id=None, key_id=None, identity="system", name="system")


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def generate_key() -> str:
    return "psk_" + secrets.token_urlsafe(32)


def resolve_key(session: Session, key: str | None) -> Principal | None:
    if not key:
        return None
    for admin_key in get_settings().admin_key_set:
        if hmac.compare_digest(admin_key, key):
            fingerprint = hash_key(admin_key)[:8]
            return Principal(
                role=Role.admin,
                org_id=None,
                key_id=None,
                identity=f"env:{fingerprint}",
                name=f"bootstrap admin ({fingerprint})",
            )
    row = session.scalar(select(ApiKey).where(ApiKey.key_hash == hash_key(key), ApiKey.revoked_at.is_(None)))
    if row is None:
        return None
    return Principal(
        role=Role(row.role),
        org_id=row.org_id,
        key_id=row.id,
        identity=f"key:{row.id}",
        name=row.label or f"{row.role} key {row.prefix}",
    )
