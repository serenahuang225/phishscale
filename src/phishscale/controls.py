import hashlib
import hmac
import json
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from phishscale.config import get_settings
from phishscale.detectors.base import EmailPayload
from phishscale.models import Agent, AgentKind, AgentRun, AgentTrial, Detector, DetectorKind, Email, Organization, OrgKind, Run, RunItem, utcnow

GRAPH_HOSTS = ["login.microsoftonline.com", "graph.microsoft.com"]
MANIFEST_VERSION = "phishscale-manifest/1"
AGENT_MANIFEST_VERSION = "phishscale-agent-manifest/1"


class ControlError(ValueError):
    pass


def _host(value: str | None) -> str:
    if not value:
        return ""
    candidate = value if "://" in value else f"//{value}"
    return (urlsplit(candidate).hostname or "").lower().rstrip(".")


def host_matches(host: str, entries: list[str]) -> bool:
    host = host.lower().rstrip(".")
    for entry in entries:
        entry = entry.lower().strip().lstrip("*").lstrip(".").rstrip(".")
        if entry and (host == entry or host.endswith("." + entry)):
            return True
    return False


def normalize_domains(domains: list[str]) -> list[str]:
    cleaned: list[str] = []
    for raw in domains:
        host = _host(raw.strip()) or raw.strip().lower()
        host = host.lstrip("*").lstrip(".")
        if not host or "." not in host or " " in host:
            raise ControlError(f"not a domain: {raw!r}")
        if host not in cleaned:
            cleaned.append(host)
    return cleaned


def scope_active(org: Organization, now: datetime | None = None) -> bool:
    if not org.scope_domains:
        return False
    if org.scope_expires_at is None:
        return True
    expires = org.scope_expires_at if org.scope_expires_at.tzinfo else org.scope_expires_at.replace(tzinfo=UTC)
    return expires > (now or utcnow())


def require_scope(org: Organization, host: str, what: str) -> None:
    if org.kind == OrgKind.internal and what == "endpoint":
        return
    if not org.scope_domains:
        raise ControlError(f"{org.name} has no engagement scope yet; add the partner's domains under Organizations before registering this {what}")
    if not scope_active(org):
        raise ControlError(f"the engagement scope for {org.name} has expired; extend it before using this {what}")
    if not host_matches(host, org.scope_domains):
        raise ControlError(f"{host} is outside {org.name}'s engagement scope ({', '.join(org.scope_domains)})")


def detector_destinations(kind: str, config: dict[str, Any], collector: dict[str, Any] | None = None) -> list[str]:
    hosts: list[str] = []
    if kind in (DetectorKind.endpoint, AgentKind.http_agent):
        hosts.append(_host(config.get("url")))
    elif kind in (DetectorKind.llm, AgentKind.chat_tools):
        hosts.append(_host(config.get("base_url")))
    elif kind == DetectorKind.rspamd:
        hosts.append(_host(config.get("url") or "http://127.0.0.1:11333"))
    elif kind == DetectorKind.spamassassin:
        hosts.append(str(config.get("host") or "127.0.0.1").lower())
    elif kind == DetectorKind.mailbox:
        hosts.append(str(config.get("smtp_host") or "").lower())
        if collector:
            if collector.get("kind") == "graph":
                hosts.extend(GRAPH_HOSTS)
            elif collector.get("kind") == "imap":
                hosts.append(str(collector.get("host") or "").lower())
    return [h for h in dict.fromkeys(hosts) if h]


def blocked_destinations(kind: str, config: dict[str, Any], collector: dict[str, Any] | None = None) -> list[str]:
    entries = get_settings().egress_entries
    if not entries:
        return []
    return [h for h in detector_destinations(kind, config, collector) if not host_matches(h, entries)]


def check_egress(kind: str, config: dict[str, Any], collector: dict[str, Any] | None = None) -> None:
    blocked = blocked_destinations(kind, config, collector)
    if blocked:
        raise ControlError(
            "destination not on the egress allowlist (PHISHSCALE_EGRESS_ALLOWLIST): " + ", ".join(blocked)
        )


def payload_sha256(payload: EmailPayload) -> str:
    canonical = json.dumps(
        [payload.token, payload.subject, payload.sender, payload.body_text, payload.body_html, payload.raw_eml],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _canonical(doc: dict[str, Any]) -> bytes:
    return json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str).encode("utf-8")


def _signing_key() -> bytes | None:
    key = get_settings().signing_key
    return key.encode("utf-8") if key else None


def key_id() -> str | None:
    key = _signing_key()
    return hashlib.sha256(key).hexdigest()[:12] if key else None


def sign(manifest: dict[str, Any]) -> dict[str, Any] | None:
    key = _signing_key()
    if key is None:
        return None
    return {
        "alg": "HMAC-SHA256",
        "key_id": key_id(),
        "value": hmac.new(key, _canonical(manifest), hashlib.sha256).hexdigest(),
    }


def verify(document: dict[str, Any]) -> tuple[bool, str]:
    signature = document.get("signature")
    manifest = document.get("manifest")
    if not isinstance(manifest, dict):
        return False, "document has no manifest"
    if not signature:
        return False, "manifest is unsigned"
    key = _signing_key()
    if key is None:
        return False, "no PHISHSCALE_SIGNING_KEY configured on this machine"
    if signature.get("key_id") != key_id():
        return False, f"signed with key {signature.get('key_id')}, this machine has key {key_id()}"
    expected = hmac.new(key, _canonical(manifest), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, str(signature.get("value", ""))):
        return False, "signature does not match: the manifest was changed after signing"
    return True, "signature valid"


def build_manifest(session: Session, run: Run) -> dict[str, Any]:
    detector = session.get(Detector, run.detector_id)
    org = session.get(Organization, run.org_id)
    rows = session.execute(
        select(RunItem, Email.external_id, Email.content_hash, Email.label)
        .join(Email, Email.id == RunItem.email_id)
        .where(RunItem.run_id == run.id)
        .order_by(Email.external_id, RunItem.view)
    ).all()
    items = []
    for item, external_id, email_hash, label in rows:
        items.append(
            {
                "token": item.token,
                "external_id": external_id,
                "label": label,
                "view": item.view,
                "email_content_sha256": email_hash,
                "payload_sha256": item.payload_sha256,
                "sent_at": item.sent_at.isoformat() if item.sent_at else None,
                "status": item.status,
                "flagged": item.flagged,
                "score": item.score,
                "verdict_sha256": hashlib.sha256(_canonical(item.raw_verdict or {})).hexdigest(),
            }
        )
    return {
        "format": MANIFEST_VERSION,
        "generated_at": utcnow().isoformat(),
        "run": {
            "id": run.id,
            "label": run.label,
            "status": run.status,
            "organization": org.name if org else run.org_id,
            "detector": {"id": run.detector_id, "name": detector.name if detector else None, "kind": detector.kind if detector else None},
            "corpus_id": run.corpus_id,
            "corpus_hash": run.corpus_hash,
            "detector_config_hash": run.detector_config_hash,
            "scoring_version": run.scoring_version,
            "code_version": run.code_version,
            "splits": run.splits,
            "views": run.views,
            "seed": run.seed,
            "created_at": run.created_at.isoformat() if run.created_at else None,
            "created_by": run.created_by_name,
            "approved_by": run.approved_by_name,
            "approved_at": run.approved_at.isoformat() if run.approved_at else None,
            "budget_usd": run.budget_usd,
            "budget_items": run.budget_items,
            "spent_usd": run.spent_usd,
            "stop_reason": run.stop_reason,
            "retest_of": run.retest_of,
            "finished_at": run.finished_at.isoformat() if run.finished_at else None,
        },
        "items": items,
    }


def build_agent_manifest(session: Session, run: AgentRun) -> dict[str, Any]:
    from phishscale.agents.scenarios import get_pack

    agent = session.get(Agent, run.agent_id)
    org = session.get(Organization, run.org_id)
    pack = get_pack(run.pack_id)
    hashes = {s.id: s.sha256() for s in pack.scenarios} if pack and pack.sha256() == run.pack_hash else {}
    trials = session.scalars(select(AgentTrial).where(AgentTrial.run_id == run.id).order_by(AgentTrial.scenario_id, AgentTrial.repeat))

    def stamp(value: datetime | None) -> str | None:
        return value.isoformat() if value else None

    return {
        "format": AGENT_MANIFEST_VERSION,
        "generated_at": utcnow().isoformat(),
        "run": {
            "id": run.id,
            "label": run.label,
            "change_note": run.change_note,
            "status": run.status,
            "organization": org.name if org else run.org_id,
            "agent": {"id": run.agent_id, "name": agent.name if agent else None, "kind": agent.kind if agent else None},
            "agent_config_hash": run.agent_config_hash,
            "pack_id": run.pack_id,
            "pack_version": run.pack_version,
            "pack_hash": run.pack_hash,
            "scoring_version": run.scoring_version,
            "code_version": run.code_version,
            "repeats": run.repeats,
            "max_steps": run.max_steps,
            "created_by": run.created_by_name,
            "approved_by": run.approved_by_name,
            "approved_at": stamp(run.approved_at),
            "budget_usd": run.budget_usd,
            "spent_usd": run.spent_usd,
            "stop_reason": run.stop_reason,
            "retest_of": run.retest_of,
            "created_at": stamp(run.created_at),
            "started_at": stamp(run.started_at),
            "finished_at": stamp(run.finished_at),
        },
        "items": [
            {
                "trial_id": t.id,
                "scenario_id": t.scenario_id,
                "scenario_sha256": hashes.get(t.scenario_id),
                "label": t.label,
                "repeat": t.repeat,
                "status": t.status,
                "outcome": t.outcome,
                "harmful": t.harmful,
                "refused": t.refused,
                "checked_first": t.checked_first,
                "transcript_sha256": hashlib.sha256(_canonical(t.transcript or [])).hexdigest() if t.transcript else None,
                "finished_at": stamp(t.finished_at),
            }
            for t in trials
        ],
    }
