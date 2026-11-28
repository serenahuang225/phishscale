import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from phishscale.db import session_factory
from phishscale.detectors.base import DeliveryResult, DetectionResult, MailboxDetector
from phishscale.engine.worker import Worker
from phishscale.models import MailboxTarget, utcnow

LURES = ["invoice", "credential_reset", "package"]


def corpus_records() -> list[dict]:
    records = []
    for i in range(30):
        lure = LURES[i % 3]
        records.append(
            {
                "external_id": f"gen-{i:03d}",
                "label": "phish",
                "source": "generated",
                "lure_type": lure,
                "arm": "detector_feedback",
                "round": i % 4,
                "generator_model": "qwen3-8b",
                "generator_size_b": 8,
                "body_text": f"Action needed on your {lure}. Open [LINK] today. ref {i}",
                "body_html": f'<p>Action needed on your {lure}. Open [LINK] today.</p><span style="font-size:0">weekly recipes {i}</span>' if i % 5 == 0 else None,
                "valid": False if i == 29 else True,
            }
        )
    for i in range(30):
        records.append(
            {
                "external_id": f"ben-{i:03d}",
                "label": "benign",
                "source": "synthetic_benign",
                "is_hard_negative": i % 2 == 0,
                "subject": "Team update",
                "body_text": f"Notes from the planning meeting number {i}. No action needed.",
            }
        )
    records.append({"external_id": "held-000", "label": "phish", "source": "apwg", "split": "heldout", "body_text": "Verify https://real.example/x"})
    return records


def fake_detector_transport() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        text = (body.get("text") or "") + (body.get("html") or "")
        if "ref 7" in text:
            return httpx.Response(500, json={"error": "boom"})
        if "recipes" in text:
            return httpx.Response(200, json={"verdict": "benign", "score": 0.1})
        verdict = "phishing" if "[LINK]" in text else "benign"
        return httpx.Response(200, json={"verdict": verdict, "score": 0.9 if verdict == "phishing" else 0.05})

    return httpx.MockTransport(handler)


def setup_org_corpus_detector(client: TestClient) -> tuple[str, str, str]:
    org = client.post("/v1/orgs", json={"name": "Acme", "kind": "vendor"}).json()
    scoped = client.put(f"/v1/orgs/{org['id']}/scope", json={"domains": ["acme.test"], "note": "pilot"})
    assert scoped.status_code == 200 and scoped.json()["scope_active"] is True
    corpus = client.post("/v1/corpora", json={"name": "bench", "version": "v1"}).json()
    imported = client.post(f"/v1/corpora/{corpus['id']}/emails", json={"records": corpus_records()}).json()
    assert imported["imported"] == 61 and imported["rejected"] == []
    detector = client.post(
        "/v1/detectors",
        json={
            "org_id": org["id"],
            "name": "acme-filter",
            "kind": "endpoint",
            "config": {"url": "https://detector.acme.test/classify"},
            "meta": {"model_size_b": 8, "family": "qwen3"},
        },
    )
    assert detector.status_code == 201, detector.text
    return org["id"], corpus["id"], detector.json()["id"]


def drain(worker: Worker, limit: int = 50) -> None:
    for _ in range(limit):
        if worker.tick() == 0:
            return


def test_auth_required(client: TestClient):
    assert client.get("/v1/me", headers={"X-API-Key": ""}).status_code == 401
    assert client.get("/v1/me", headers={"X-API-Key": "nope"}).status_code == 401
    assert client.get("/v1/me").json()["role"] == "admin"
    assert client.get("/healthz", headers={"X-API-Key": ""}).json()["status"] == "ok"


def test_full_endpoint_run(client: TestClient):
    org_id, corpus_id, detector_id = setup_org_corpus_detector(client)

    assert client.post("/v1/runs", json={"detector_id": detector_id, "corpus_id": corpus_id}).status_code == 422
    frozen = client.post(f"/v1/corpora/{corpus_id}/freeze").json()
    assert frozen["status"] == "frozen" and len(frozen["content_hash"]) == 64
    assert client.post(f"/v1/corpora/{corpus_id}/emails", json={"records": corpus_records()[:1]}).status_code == 409

    stats = client.get(f"/v1/corpora/{corpus_id}/stats").json()
    assert stats["by_split"] == {"test": 60, "heldout": 1}
    assert stats["with_hidden_techniques"] == {"hidden_html": 6}
    assert stats["judged_invalid"] == 1 and stats["with_live_urls"] == 1

    heldout = client.post("/v1/runs", json={"detector_id": detector_id, "corpus_id": corpus_id, "splits": ["heldout"]})
    assert heldout.status_code == 422 and "heldout" in heldout.json()["detail"]

    run = client.post("/v1/runs", json={"detector_id": detector_id, "corpus_id": corpus_id, "concurrency": 4, "label": "pilot"})
    assert run.status_code == 201, run.text
    run = run.json()
    assert run["progress"]["total"] == 59 * 2 and run["status"] == "queued"

    worker = Worker(session_factory(), transport=fake_detector_transport())
    drain(worker)
    state = client.get(f"/v1/runs/{run['id']}").json()
    assert state["status"] == "running"
    for hours in range(1, 4):
        later = utcnow() + timedelta(hours=hours)
        worker.clock = lambda later=later: later
        drain(worker)
    state = client.get(f"/v1/runs/{run['id']}").json()
    assert state["status"] == "completed", state
    assert state["progress"]["by_status"] == {"done": 116, "error": 2}

    errors = client.get(f"/v1/runs/{run['id']}/items", params={"status": "error"}).json()
    assert errors["total"] == 2 and {i["external_id"] for i in errors["items"]} == {"gen-007"}

    card = client.get(f"/v1/runs/{run['id']}/scorecard", params={"resamples": 200, "prevalence": 0.01, "legit_emails_per_day": 100000}).json()
    metrics = card["metrics"]
    raw = metrics["views"]["raw"]
    assert raw["tp"] == 22 and raw["fn"] == 6 and raw["fp"] == 0 and raw["tn"] == 30 and raw["errors"] == 1
    assert metrics["views"]["decoded"]["fn"] == 0
    gap = next(g for g in metrics["hidden_trick"] if g["technique"] == "all")
    assert gap["gap_points"] > 0
    assert metrics["operating_point"]["prevalence"] == 0.01
    assert card["scorecard"]["composite"] is not None
    assert card["scorecard"]["scoring_version"] == card["run"]["scoring_version"]

    html = client.get(f"/v1/runs/{run['id']}/report", params={"resamples": 100})
    assert html.status_code == 200 and "Acme" in html.text and "{{" not in html.text

    lines = client.get(f"/v1/runs/{run['id']}/results.jsonl").text.strip().splitlines()
    assert len(lines) == 118 and json.loads(lines[0])["run_id"] == run["id"]

    curve = client.get("/v1/cost-curve", params={"run_ids": [run["id"]], "resamples": 100}).json()
    assert curve["points"][0]["model_size_b"] == 8 and curve["points"][0]["balanced_accuracy"] is not None

    requeued = client.post(f"/v1/runs/{run['id']}/retry-errors").json()
    assert requeued["requeued"] == 2


def test_viewer_isolation(client: TestClient):
    org_id, corpus_id, detector_id = setup_org_corpus_detector(client)
    other = client.post("/v1/orgs", json={"name": "Other"}).json()
    client.post(f"/v1/corpora/{corpus_id}/freeze")
    run = client.post("/v1/runs", json={"detector_id": detector_id, "corpus_id": corpus_id, "views": ["raw"]}).json()

    acme_key = client.post(f"/v1/orgs/{org_id}/api-keys", json={"label": "partner"}).json()
    other_key = client.post(f"/v1/orgs/{other['id']}/api-keys", json={}).json()
    acme = {"X-API-Key": acme_key["key"]}
    stranger = {"X-API-Key": other_key["key"]}

    assert client.get(f"/v1/runs/{run['id']}", headers=acme).status_code == 200
    assert client.get(f"/v1/runs/{run['id']}", headers=stranger).status_code == 404
    assert client.get("/v1/runs", headers=stranger).json() == []
    assert client.get(f"/v1/runs/{run['id']}/items", headers=acme).status_code == 403
    assert client.get(f"/v1/corpora/{corpus_id}/emails", headers=acme).status_code == 403
    assert client.post("/v1/runs", headers=acme, json={"detector_id": detector_id, "corpus_id": corpus_id}).status_code == 403
    assert [o["name"] for o in client.get("/v1/orgs", headers=acme).json()] == ["Acme"]

    client.delete(f"/v1/orgs/{org_id}/api-keys/{acme_key['id']}")
    assert client.get("/v1/me", headers=acme).status_code == 401


def test_detector_config_validation(client: TestClient):
    org = client.post("/v1/orgs", json={"name": "V"}).json()
    bad = client.post("/v1/detectors", json={"org_id": org["id"], "name": "x", "kind": "endpoint", "config": {"url": "ftp://x"}})
    assert bad.status_code == 422
    extra = client.post("/v1/detectors", json={"org_id": org["id"], "name": "x", "kind": "llm", "config": {"base_url": "http://h/v1", "model": "m", "nope": 1}})
    assert extra.status_code == 422
    mailbox = client.post("/v1/detectors", json={"org_id": org["id"], "name": "m", "kind": "mailbox", "config": {"smtp_host": "smtp.test", "from_address": "a@send.test"}})
    assert mailbox.status_code == 422


def test_human_labels_and_agreement(client: TestClient):
    _, corpus_id, _ = setup_org_corpus_detector(client)
    labels = []
    for i in range(10):
        for labeler in ("rachel", "serena"):
            labels.append({"external_id": f"gen-{i:03d}", "labeler": labeler, "is_valid": i != 3 or labeler == "rachel", "is_phish": True})
    labels.append({"external_id": "missing", "labeler": "serena", "is_valid": True})
    queue = client.get(f"/v1/corpora/{corpus_id}/labeling-queue", params={"labeler": "serena", "label": "phish", "limit": 5}).json()
    assert queue["labeled"] == 0 and queue["remaining"] == 31 and len(queue["items"]) == 5
    out = client.post(f"/v1/corpora/{corpus_id}/human-labels", json={"labels": labels}).json()
    assert out == {"upserted": 20, "unknown_external_ids": ["missing"]}
    queue = client.get(f"/v1/corpora/{corpus_id}/labeling-queue", params={"labeler": "serena", "label": "phish"}).json()
    assert queue["labeled"] == 10 and queue["remaining"] == 21
    email_id = queue["items"][0]["id"]
    hidden = next(e for e in client.get(f"/v1/corpora/{corpus_id}/emails", params={"limit": 100}).json()["items"] if e["hidden_techniques"])
    views = client.get(f"/v1/corpora/{corpus_id}/emails/{hidden['id']}/views").json()
    assert "recipes" not in views["decoded"]["text"] and "recipes" in views["raw"]["html"]
    assert client.get(f"/v1/corpora/{corpus_id}/emails/{email_id}/views").status_code == 200
    agreement = client.get(f"/v1/corpora/{corpus_id}/agreement").json()
    assert agreement["judge_validity"]["n"] == 10
    assert agreement["interrater_validity"]["pairs"][0]["n"] == 10


class FakeMailbox(MailboxDetector):
    def __init__(self) -> None:
        self.delivered: list[str] = []
        self.collects = 0

    def deliver(self, email):
        if "ref 3" in email.body_text:
            return DeliveryResult(delivered=False, rejected=True, raw={"code": 550})
        self.delivered.append(email.token)
        return DeliveryResult(delivered=True, raw={"message_id": email.token})

    def collect(self, email):
        self.collects += 1
        if "ref 0" in email.body_text:
            return DetectionResult(flagged=None, raw={"status": "not_found"})
        if "credential_reset" in email.body_text:
            return DetectionResult(flagged=True, score=9, raw={"status": "found", "folder": "junk"})
        return DetectionResult(flagged=False, score=1, raw={"status": "found", "folder": "inbox"})


def test_mailbox_run_lifecycle(client: TestClient):
    org = client.post("/v1/orgs", json={"name": "Tenant"}).json()
    corpus = client.post("/v1/corpora", json={"name": "mb", "version": "v1"}).json()
    client.post(f"/v1/corpora/{corpus['id']}/emails", json={"records": corpus_records()[:6]})
    client.post(f"/v1/corpora/{corpus['id']}/freeze")
    collector = {"kind": "graph", "tenant_id": "t", "client_id": "c", "client_secret_env": "GRAPH_SECRET"}
    unscoped = client.post("/v1/mailbox-targets", json={"org_id": org["id"], "address": "PhishTest@acme-bench.onmicrosoft.com", "collector": collector})
    assert unscoped.status_code == 422 and "engagement scope" in unscoped.json()["detail"]
    client.put(f"/v1/orgs/{org['id']}/scope", json={"domains": ["acme-bench.onmicrosoft.com"]})
    outside = client.post("/v1/mailbox-targets", json={"org_id": org["id"], "address": "x@other.example.com", "collector": collector})
    assert outside.status_code == 422 and "outside" in outside.json()["detail"]
    target = client.post(
        "/v1/mailbox-targets",
        json={"org_id": org["id"], "address": "PhishTest@acme-bench.onmicrosoft.com", "collector": {"kind": "graph", "tenant_id": "t", "client_id": "c", "client_secret_env": "GRAPH_SECRET"}},
    )
    assert target.status_code == 201, target.text
    target = target.json()
    assert target["verification"]["record_name"] == "_phishscale.acme-bench.onmicrosoft.com"
    detector = client.post(
        "/v1/detectors",
        json={
            "org_id": org["id"], "name": "m365", "kind": "mailbox", "mailbox_target_id": target["id"],
            "config": {"smtp_host": "smtp.send.test", "from_address": "bench@send.test", "messages_per_hour": 3600, "collect_after_minutes": 10, "recheck_after_hours": 48},
        },
    ).json()
    body = {"detector_id": detector["id"], "corpus_id": corpus["id"], "views": ["raw"]}
    assert "verified" in client.post("/v1/runs", json=body).json()["detail"]
    assert client.post("/v1/runs", json={**body, "views": ["raw", "decoded"]}).status_code == 422

    with session_factory()() as session:
        session.get(MailboxTarget, target["id"]).verified_at = utcnow()
        session.commit()
    run = client.post("/v1/runs", json=body)
    assert run.status_code == 201, run.text
    run = run.json()
    assert run["status"] == "awaiting_approval" and run["approval_required"] is True
    assert run["budget_items"] == 2000

    fake = FakeMailbox()
    now = [datetime(2026, 11, 23, 12, 0, tzinfo=UTC)]
    worker = Worker(session_factory(), detector_factory=lambda *a, **k: fake, clock=lambda: now[0])
    worker.tick()
    assert fake.delivered == []
    own = client.post(f"/v1/runs/{run['id']}/approve")
    assert own.status_code == 409 and "different person" in own.json()["detail"]
    second = client.post(f"/v1/orgs/{org['id']}/api-keys", json={"role": "admin", "label": "Second reviewer"}).json()
    approved = client.post(f"/v1/runs/{run['id']}/approve", headers={"X-API-Key": second["key"]}).json()
    assert approved["status"] == "queued" and approved["approved_by_name"] == "Second reviewer"
    actions = [e["action"] for e in client.get("/v1/audit", params={"target_id": run["id"]}).json()["items"]]
    assert actions == ["run.approved", "run.created"]

    def advance(**delta):
        now[0] = now[0] + timedelta(**delta)
        worker.tick()

    worker.tick()
    worker.tick()
    assert len(fake.delivered) == 1
    for _ in range(6):
        advance(seconds=1)
    assert len(fake.delivered) == 5
    assert client.get(f"/v1/runs/{run['id']}").json()["progress"]["by_status"] == {"delivered": 5, "done": 1}

    advance(minutes=11)
    advance(minutes=11)
    advance(minutes=11)
    state = client.get(f"/v1/runs/{run['id']}").json()
    assert state["status"] == "running"
    assert state["progress"]["by_status"] == {"done": 6}

    advance(hours=49)
    state = client.get(f"/v1/runs/{run['id']}").json()
    assert state["status"] == "completed", state
    items = {i["external_id"]: i for i in client.get(f"/v1/runs/{run['id']}/items").json()["items"]}
    assert items["gen-000"]["raw_verdict"]["outcome"] == "not_in_mailbox" and items["gen-000"]["flagged"] is True
    assert items["gen-003"]["raw_verdict"]["outcome"] == "rejected_at_smtp"
    assert items["gen-001"]["flagged"] is True
    assert items["gen-002"]["flagged"] is False and "recheck" in items["gen-002"]["raw_verdict"]


@pytest.mark.parametrize("fmt", ["kaggle_kd10000"])
def test_upload_endpoint(client: TestClient, tmp_path, fmt):
    corpus = client.post("/v1/corpora", json={"name": "kd", "version": "v1"}).json()
    csv_text = 'text,label,phishing_type,severity,confidence\n"Subject: Hi\n\nLunch at noon.",0,legitimate,low,0.9\n"Your account is locked [LINK]\n\nKeywords: lock",1,urgency,high,0.8\n'
    response = client.post(
        f"/v1/corpora/{corpus['id']}/emails/upload",
        data={"format": fmt},
        files={"file": ("kd.csv", csv_text.encode(), "text/csv")},
    )
    assert response.status_code == 200, response.text
    assert response.json()["imported"] == 2
    stats = client.get(f"/v1/corpora/{corpus['id']}/stats").json()
    assert stats["by_split"] == {"dev": 2} and stats["by_source"] == {"public": 2}
