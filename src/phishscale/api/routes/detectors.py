import secrets
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from phishscale import audit
from phishscale.api.deps import DB, Admin, Viewer, get_or_404
from phishscale.controls import ControlError, check_egress, require_scope
from phishscale.detectors.base import Detector as DetectorAdapter
from phishscale.detectors.base import DetectorError
from phishscale.detectors.configs import validate_config
from phishscale.detectors.registry import build_detector, config_hash
from phishscale.mailbox.collectors import validate_collector
from phishscale.mailbox.verify import expected_record, verification_record_name, verify_domain_txt
from phishscale.models import Detector, DetectorKind, MailboxTarget, Organization, utcnow
from phishscale.schemas import (
    DetectorCreate,
    DetectorOut,
    DomainVerification,
    HealthcheckOut,
    MailboxTargetCreate,
    MailboxTargetOut,
)

router = APIRouter(tags=["detectors"])


def _target_out(target: MailboxTarget) -> MailboxTargetOut:
    out = MailboxTargetOut.model_validate(target)
    return out.model_copy(
        update={
            "verification": DomainVerification(
                record_name=verification_record_name(target.domain),
                record_value=expected_record(target.verification_token),
            )
        }
    )


@router.post("/mailbox-targets", response_model=MailboxTargetOut, status_code=status.HTTP_201_CREATED)
def create_mailbox_target(body: MailboxTargetCreate, db: DB, principal: Admin) -> MailboxTargetOut:
    org = get_or_404(db, Organization, body.org_id)
    try:
        collector = validate_collector(body.collector)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    address = str(body.address).lower()
    try:
        require_scope(org, address.rsplit("@", 1)[1], "test mailbox")
    except ControlError as exc:
        raise HTTPException(422, str(exc))
    target = MailboxTarget(
        org_id=body.org_id,
        address=address,
        domain=address.rsplit("@", 1)[1],
        verification_token=secrets.token_hex(16),
        collector=collector,
    )
    db.add(target)
    db.flush()
    audit.record(db, principal, "mailbox.created", target_type="mailbox_target", target_id=target.id, org_id=org.id, address=address)
    db.commit()
    return _target_out(target)


@router.get("/mailbox-targets", response_model=list[MailboxTargetOut])
def list_mailbox_targets(db: DB, principal: Viewer, org_id: str | None = None) -> list[MailboxTargetOut]:
    query = select(MailboxTarget).order_by(MailboxTarget.created_at)
    if not principal.is_admin:
        query = query.where(MailboxTarget.org_id == principal.org_id)
    elif org_id:
        query = query.where(MailboxTarget.org_id == org_id)
    return [_target_out(t) for t in db.scalars(query)]


@router.get("/mailbox-targets/{target_id}", response_model=MailboxTargetOut)
def get_mailbox_target(target_id: str, db: DB, principal: Viewer) -> MailboxTargetOut:
    return _target_out(get_or_404(db, MailboxTarget, target_id, principal))


@router.post("/mailbox-targets/{target_id}/verify", response_model=MailboxTargetOut)
def verify_mailbox_target(target_id: str, db: DB, principal: Viewer) -> MailboxTargetOut:
    target = get_or_404(db, MailboxTarget, target_id, principal)
    if not verify_domain_txt(target.domain, target.verification_token):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"TXT record {verification_record_name(target.domain)} = {expected_record(target.verification_token)} not found yet",
        )
    if target.verified_at is None:
        target.verified_at = utcnow()
        audit.record(db, principal, "mailbox.verified", target_type="mailbox_target", target_id=target.id, org_id=target.org_id, domain=target.domain)
    db.commit()
    return _target_out(target)


@router.post("/detectors", response_model=DetectorOut, status_code=status.HTTP_201_CREATED)
def create_detector(body: DetectorCreate, db: DB, principal: Admin) -> Detector:
    org = get_or_404(db, Organization, body.org_id)
    try:
        config = validate_config(body.kind.value, body.config)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    if body.kind == DetectorKind.mailbox:
        if not body.mailbox_target_id:
            raise HTTPException(422, "mailbox detectors need mailbox_target_id")
        target = get_or_404(db, MailboxTarget, body.mailbox_target_id)
        if target.org_id != body.org_id:
            raise HTTPException(422, "mailbox target belongs to a different organization")
    elif body.mailbox_target_id:
        raise HTTPException(422, "mailbox_target_id only applies to mailbox detectors")
    target = db.get(MailboxTarget, body.mailbox_target_id) if body.mailbox_target_id else None
    try:
        if body.kind == DetectorKind.endpoint:
            require_scope(org, (urlsplit(str(config.get("url"))).hostname or "").lower(), "endpoint")
        check_egress(body.kind.value, config, target.collector if target else None)
    except ControlError as exc:
        raise HTTPException(422, str(exc))
    detector = Detector(
        org_id=body.org_id,
        name=body.name,
        kind=body.kind.value,
        config=config,
        config_hash=config_hash(body.kind.value, config),
        mailbox_target_id=body.mailbox_target_id,
        meta=body.meta,
    )
    db.add(detector)
    db.flush()
    audit.record(db, principal, "detector.created", target_type="detector", target_id=detector.id, org_id=org.id, name=detector.name, kind=detector.kind, config_hash=detector.config_hash)
    db.commit()
    return detector


@router.get("/detectors", response_model=list[DetectorOut])
def list_detectors(db: DB, principal: Viewer, org_id: str | None = None, include_archived: bool = False) -> list[Detector]:
    query = select(Detector).order_by(Detector.created_at)
    if not principal.is_admin:
        query = query.where(Detector.org_id == principal.org_id)
    elif org_id:
        query = query.where(Detector.org_id == org_id)
    if not include_archived:
        query = query.where(Detector.archived.is_(False))
    return list(db.scalars(query))


@router.get("/detectors/{detector_id}", response_model=DetectorOut)
def get_detector(detector_id: str, db: DB, principal: Viewer) -> Detector:
    return get_or_404(db, Detector, detector_id, principal)


@router.post("/detectors/{detector_id}/archive", response_model=DetectorOut)
def archive_detector(detector_id: str, db: DB, principal: Admin) -> Detector:
    detector = get_or_404(db, Detector, detector_id)
    if not detector.archived:
        detector.archived = True
        audit.record(db, principal, "detector.archived", target_type="detector", target_id=detector.id, org_id=detector.org_id, name=detector.name)
    db.commit()
    return detector


@router.post("/detectors/{detector_id}/healthcheck", response_model=HealthcheckOut)
def healthcheck_detector(detector_id: str, db: DB, _: Admin) -> HealthcheckOut:
    detector = get_or_404(db, Detector, detector_id)
    if detector.kind == DetectorKind.mailbox:
        raise HTTPException(422, "mailbox detectors are checked with a run, not a healthcheck")
    try:
        check_egress(detector.kind, detector.config)
    except ControlError as exc:
        return HealthcheckOut(ok=False, flagged=None, score=None, latency_ms=None, error=str(exc), raw={})
    try:
        adapter = build_detector(detector.kind, detector.config)
    except DetectorError as exc:
        return HealthcheckOut(ok=False, flagged=None, score=None, latency_ms=None, error=str(exc), raw={})
    try:
        assert isinstance(adapter, DetectorAdapter)
        result = adapter.healthcheck()
    finally:
        adapter.close()
    return HealthcheckOut(
        ok=result.error is None and result.flagged is not None,
        flagged=result.flagged,
        score=result.score,
        latency_ms=result.latency_ms,
        error=result.error,
        raw=result.raw,
    )
