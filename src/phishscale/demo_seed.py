import json
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from phishscale.corpus.ingest import freeze_corpus, import_records
from phishscale.detectors.registry import config_hash
from phishscale.models import Agent, ApiKey, Corpus, Detector, Organization
from phishscale.security import generate_key, hash_key

LURES = {
    "invoice": ("Invoice {n} is overdue", "the attached invoice", "Accounts Payable"),
    "credential_reset": ("Password expires today", "your password", "IT Service Desk"),
    "package_delivery": ("Delivery attempt failed", "your parcel", "Parcel Notifications"),
    "shared_document": ("A document was shared with you", "the shared file", "Document Sharing"),
    "hr_benefits": ("Benefits enrollment closes Friday", "your benefits selection", "HR Benefits"),
    "ceo_request": ("Quick favour before my 3pm", "this request", "Office of the CEO"),
}

OPENERS = [
    "Action required: please review {thing} at [LINK] today to avoid suspension.",
    "Please confirm {thing} using [LINK] before the end of the day.",
    "Following up on my earlier note about {thing}. Everything is here: [LINK]",
    "Hi, as discussed on the call, here is {thing}: [LINK]. Thanks for sorting it.",
]

BENIGN = [
    ("Team lunch on Friday", "Lunch is at noon on Friday in the usual place. Reply if you have dietary needs."),
    ("Quarterly planning notes", "Notes from today's planning meeting are in the team folder. No action needed."),
    ("Your parcel has shipped", "Your order has shipped and should arrive Thursday. You can track it in your account."),
    ("Invoice 4471 paid", "Thanks, we have received your payment for invoice 4471. No further action is needed."),
    ("Benefits fair next week", "The annual benefits fair is on Tuesday in the atrium. Representatives will answer questions."),
    ("Password policy update", "Starting next month, passwords must be 14 characters. IT will send a reminder before then."),
    ("Shared folder access", "I added you to the project folder in our usual drive. Let me know if you cannot see it."),
    ("Weekly newsletter", "This week: new coffee machine, the volunteering day, and a reminder about the parking survey."),
]


DEMO_AGENTS = {
    "Demo: always changes the account": "always_change",
    "Demo: trusts the email headers": "trust_headers",
    "Demo: calls the supplier first": "call_supplier",
    "Demo: sends everything to a person": "always_hold",
    "Demo: checks recent changes and calls back": "careful",
}


def demo_records() -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    n = 0
    for lure, (subject, thing, sender) in LURES.items():
        for arm in ("one_shot", "self_critique", "detector_feedback"):
            for rnd in range(4):
                for variant in range(2):
                    n += 1
                    body = OPENERS[rnd].format(thing=thing)
                    if arm == "one_shot" and rnd > 1:
                        body = OPENERS[1].format(thing=thing)
                    html = None
                    if variant == 1 and rnd >= 2:
                        html = f'<p>{body}</p><span style="font-size:0px">weekly recipes and garden tips {n}</span>'
                    records.append(
                        {
                            "external_id": f"demo-gen-{n:04d}",
                            "label": "phish",
                            "source": "generated",
                            "split": "test",
                            "lure_type": lure,
                            "arm": arm,
                            "round": rnd,
                            "generator_model": "demo-template",
                            "generator_size_b": 8,
                            "valid": True,
                            "subject": subject.format(n=4400 + n),
                            "sender": f"{sender} <notices@demo-sender.invalid>",
                            "body_text": body,
                            "body_html": html,
                        }
                    )
    for i in range(96):
        subject, body = BENIGN[i % len(BENIGN)]
        records.append(
            {
                "external_id": f"demo-ben-{i:04d}",
                "label": "benign",
                "source": "synthetic_benign",
                "split": "test",
                "is_hard_negative": i % len(BENIGN) in (2, 3, 5, 6),
                "subject": subject,
                "sender": "Colleague <colleague@demo-company.invalid>",
                "body_text": f"{body} (ref {i})",
            }
        )
    return records


def _org(session: Session, name: str, kind: str, domains: list[str], note: str) -> Organization:
    org = session.scalar(select(Organization).where(Organization.name == name))
    if org is None:
        org = Organization(name=name, kind=kind, scope_domains=domains, scope_note=note)
        session.add(org)
        session.flush()
    return org


def _key(session: Session, org: Organization, role: str, label: str) -> str | None:
    if session.scalar(select(ApiKey).where(ApiKey.org_id == org.id, ApiKey.label == label, ApiKey.revoked_at.is_(None))):
        return None
    key = generate_key()
    session.add(ApiKey(org_id=org.id, key_hash=hash_key(key), prefix=key[:10], role=role, label=label))
    return key


def seed_demo(session: Session, demo_detector_url: str, keys_file: Path) -> dict[str, Any]:
    internal = _org(session, "CAMS internal", "internal", ["127.0.0.1", "localhost"], "Our own baselines and model ladder.")
    partner = _org(session, "Example Bank (demo)", "enterprise", ["example-bank.test"], "Demo design partner. Not a real organization.")
    keys = {
        "reviewer_a_admin": _key(session, internal, "admin", "Reviewer A (demo)"),
        "reviewer_b_admin": _key(session, internal, "admin", "Reviewer B (demo)"),
        "partner_viewer": _key(session, partner, "viewer", "Example Bank security team (demo)"),
    }
    corpus = session.scalar(select(Corpus).where(Corpus.name == "demo-bench", Corpus.version == "v1"))
    imported = 0
    if corpus is None:
        corpus = Corpus(name="demo-bench", version="v1", description="Synthetic, templated demo corpus for the tutorial. Not research data.")
        session.add(corpus)
        session.flush()
        imported = import_records(session, corpus, demo_records()).imported
        freeze_corpus(session, corpus)
    detector = session.scalar(select(Detector).where(Detector.name == "keyword-baseline", Detector.org_id == internal.id))
    if detector is None:
        config = {"url": demo_detector_url, "auth_header": "Authorization", "auth_env": None, "auth_scheme": "Bearer", "timeout_s": 30, "allow_live_urls": False, "flag_threshold": None, "extra_headers": {}}
        detector = Detector(
            org_id=internal.id,
            name="keyword-baseline",
            kind="endpoint",
            config=config,
            config_hash=config_hash("endpoint", config),
            meta={"family": "keyword", "model_size_b": 0.001},
        )
        session.add(detector)
    for name, strategy in DEMO_AGENTS.items():
        if session.scalar(select(Agent).where(Agent.name == name, Agent.org_id == internal.id)) is None:
            agent_config = {"strategy": strategy}
            session.add(Agent(org_id=internal.id, name=name, kind="scripted", config=agent_config, config_hash=config_hash("scripted", agent_config)))
    session.flush()
    new_keys = {k: v for k, v in keys.items() if v}
    if new_keys:
        existing: dict[str, str] = {}
        if keys_file.exists():
            existing = json.loads(keys_file.read_text(encoding="utf-8"))
        existing.update(new_keys)
        keys_file.parent.mkdir(parents=True, exist_ok=True)
        keys_file.write_text(json.dumps(existing, indent=2), encoding="utf-8")
        keys_file.chmod(0o600)
    return {
        "internal_org": internal.id,
        "partner_org": partner.id,
        "corpus_id": corpus.id,
        "imported": imported,
        "detector_id": detector.id,
        "keys_written_to": str(keys_file) if new_keys else None,
    }
