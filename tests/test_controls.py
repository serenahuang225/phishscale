import json
from datetime import UTC, datetime, timedelta

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text

from phishscale import config, db
from phishscale.db import session_factory
from phishscale.detectors.base import DetectionResult, Detector
from phishscale.engine.worker import Worker
from tests.test_api import corpus_records, drain, setup_org_corpus_detector


def tuned_transport() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        text_body = (body.get("text") or "") + (body.get("html") or "")
        tuned = request.url.host.startswith("tuned")
        if "recipes" in text_body and not tuned:
            return httpx.Response(200, json={"verdict": "benign"})
        if "ref 4" in text_body and tuned:
            return httpx.Response(200, json={"verdict": "benign"})
        return httpx.Response(200, json={"verdict": "phishing" if "[LINK]" in text_body else "benign"})

    return httpx.MockTransport(handler)


def set_env(monkeypatch, **values: str) -> None:
    for key, value in values.items():
        monkeypatch.setenv(f"PHISHSCALE_{key}", value)
    config.get_settings.cache_clear()


def finish(worker: Worker, rounds: int = 4) -> None:
    for hours in range(rounds):
        later = datetime.now(UTC) + timedelta(hours=hours + 1)
        worker.clock = lambda later=later: later
        drain(worker)


def test_item_budget_stops_run(client: TestClient):
    _, corpus_id, detector_id = setup_org_corpus_detector(client)
    client.post(f"/v1/corpora/{corpus_id}/freeze")
    run = client.post("/v1/runs", json={"detector_id": detector_id, "corpus_id": corpus_id, "views": ["raw"], "budget_items": 10, "concurrency": 2}).json()
    finish(Worker(session_factory(), transport=tuned_transport()))
    state = client.get(f"/v1/runs/{run['id']}").json()
    assert state["status"] == "stopped"
    assert "item budget of 10" in state["stop_reason"]
    assert state["progress"]["by_status"]["done"] == 10
    assert state["progress"]["by_status"]["cancelled"] == 49


class CostlyDetector(Detector):
    kind = "llm"

    def classify(self, email):
        return DetectionResult(flagged=True, score=0.9, raw={"cost_usd": 0.01}, tokens_in=100, tokens_out=10)


def test_spend_budget_stops_run(client: TestClient):
    _, corpus_id, detector_id = setup_org_corpus_detector(client)
    client.post(f"/v1/corpora/{corpus_id}/freeze")
    run = client.post("/v1/runs", json={"detector_id": detector_id, "corpus_id": corpus_id, "views": ["raw"], "budget_usd": 0.05, "concurrency": 1}).json()
    worker = Worker(session_factory(), detector_factory=lambda *a, **k: CostlyDetector())
    drain(worker)
    state = client.get(f"/v1/runs/{run['id']}").json()
    assert state["status"] == "stopped"
    assert "spend budget of $0.05" in state["stop_reason"]
    assert 0.05 <= state["spent_usd"] < 0.1


def test_retest_and_compare(client: TestClient):
    org_id, corpus_id, detector_id = setup_org_corpus_detector(client)
    client.post(f"/v1/corpora/{corpus_id}/freeze")
    first = client.post("/v1/runs", json={"detector_id": detector_id, "corpus_id": corpus_id, "views": ["raw"], "label": "before tuning"}).json()
    worker = Worker(session_factory(), transport=tuned_transport())
    finish(worker)
    tuned = client.post(
        "/v1/detectors",
        json={"org_id": org_id, "name": "acme-filter-v2", "kind": "endpoint", "config": {"url": "https://tuned.acme.test/classify"}},
    ).json()
    assert client.get(f"/v1/runs/{first['id']}/compare").status_code == 422
    retest = client.post(f"/v1/runs/{first['id']}/retest", json={"detector_id": tuned["id"]})
    assert retest.status_code == 201, retest.text
    retest = retest.json()
    assert retest["retest_of"] == first["id"] and retest["label"] == "Retest of before tuning"
    assert retest["progress"]["total"] == first["progress"]["total"]
    finish(worker)
    diff = client.get(f"/v1/runs/{retest['id']}/compare").json()
    assert diff["view"] == "raw" and diff["matched"] == 59
    assert diff["phish"]["fixed"] == 6
    assert diff["phish"]["regressed"] == 1
    assert diff["benign"]["new_false_positive"] == 0
    assert diff["miss_rate"]["delta_points"] < 0
    assert {c["change"] for c in diff["changes"]} == {"fixed", "regressed"}
    assert diff["changes"][0]["change"] == "regressed"
    assert diff["mcnemar_p_value"] is not None


def test_signed_manifest(client: TestClient, monkeypatch):
    set_env(monkeypatch, SIGNING_KEY="unit-test-signing-key")
    _, corpus_id, detector_id = setup_org_corpus_detector(client)
    client.post(f"/v1/corpora/{corpus_id}/freeze")
    run = client.post("/v1/runs", json={"detector_id": detector_id, "corpus_id": corpus_id, "views": ["raw"]}).json()
    finish(Worker(session_factory(), transport=tuned_transport()))
    doc = client.get(f"/v1/runs/{run['id']}/manifest").json()
    assert doc["signature"]["alg"] == "HMAC-SHA256"
    assert len(doc["manifest"]["items"]) == 59
    assert all(len(i["payload_sha256"]) == 64 and i["sent_at"] for i in doc["manifest"]["items"])
    assert doc["manifest"]["run"]["created_by"].startswith("bootstrap admin")
    assert client.post("/v1/manifests/verify", json=doc).json() == {"valid": True, "message": "signature valid"}
    doc["manifest"]["items"][0]["flagged"] = not doc["manifest"]["items"][0]["flagged"]
    tampered = client.post("/v1/manifests/verify", json=doc).json()
    assert tampered["valid"] is False and "changed after signing" in tampered["message"]


def test_unsigned_manifest_without_key(client: TestClient):
    _, corpus_id, detector_id = setup_org_corpus_detector(client)
    client.post(f"/v1/corpora/{corpus_id}/freeze")
    run = client.post("/v1/runs", json={"detector_id": detector_id, "corpus_id": corpus_id, "views": ["raw"]}).json()
    doc = client.get(f"/v1/runs/{run['id']}/manifest").json()
    assert doc["signature"] is None
    assert client.post("/v1/manifests/verify", json=doc).json()["message"] == "manifest is unsigned"


def test_egress_allowlist(client: TestClient, monkeypatch):
    org_id, corpus_id, detector_id = setup_org_corpus_detector(client)
    client.post(f"/v1/corpora/{corpus_id}/freeze")
    set_env(monkeypatch, EGRESS_ALLOWLIST="127.0.0.1,localhost,models.internal.test")
    blocked = client.post("/v1/detectors", json={"org_id": org_id, "name": "x", "kind": "endpoint", "config": {"url": "https://other.acme.test/c"}})
    assert blocked.status_code == 422 and "egress allowlist" in blocked.json()["detail"]
    llm = client.post("/v1/detectors", json={"org_id": org_id, "name": "qwen", "kind": "llm", "config": {"base_url": "http://gpu.models.internal.test:8000/v1", "model": "m"}})
    assert llm.status_code == 201, llm.text
    run = client.post("/v1/runs", json={"detector_id": detector_id, "corpus_id": corpus_id})
    assert run.status_code == 422 and "egress allowlist" in run.json()["detail"]
    health = client.post(f"/v1/detectors/{detector_id}/healthcheck").json()
    assert health["ok"] is False and "egress allowlist" in health["error"]


def test_scope_expiry_blocks_external_runs(client: TestClient):
    org_id, corpus_id, detector_id = setup_org_corpus_detector(client)
    client.post(f"/v1/corpora/{corpus_id}/freeze")
    past = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    org = client.put(f"/v1/orgs/{org_id}/scope", json={"domains": ["acme.test"], "expires_at": past}).json()
    assert org["scope_active"] is False
    run = client.post("/v1/runs", json={"detector_id": detector_id, "corpus_id": corpus_id})
    assert run.status_code == 422 and "expired" in run.json()["detail"]
    bad = client.put(f"/v1/orgs/{org_id}/scope", json={"domains": ["not a domain"]})
    assert bad.status_code == 422


def test_internal_org_endpoint_needs_no_scope(client: TestClient):
    org = client.post("/v1/orgs", json={"name": "CAMS internal", "kind": "internal"}).json()
    detector = client.post("/v1/detectors", json={"org_id": org["id"], "name": "demo", "kind": "endpoint", "config": {"url": "http://127.0.0.1:8002/classify"}})
    assert detector.status_code == 201, detector.text


def test_approval_mode_external(client: TestClient, monkeypatch):
    set_env(monkeypatch, APPROVAL_REQUIRED_FOR="external")
    _, corpus_id, detector_id = setup_org_corpus_detector(client)
    client.post(f"/v1/corpora/{corpus_id}/freeze")
    run = client.post("/v1/runs", json={"detector_id": detector_id, "corpus_id": corpus_id}).json()
    assert run["status"] == "awaiting_approval"
    drain(Worker(session_factory(), transport=tuned_transport()))
    assert client.get(f"/v1/runs/{run['id']}").json()["status"] == "awaiting_approval"
    cancelled = client.post(f"/v1/runs/{run['id']}/cancel").json()
    assert cancelled["status"] == "cancelled"
    me = client.get("/v1/me").json()
    assert me["identity"].startswith("env:") and me["name"].startswith("bootstrap admin")
    events = client.get("/v1/audit", params={"action": "run."}).json()
    assert [e["action"] for e in events["items"]] == ["run.cancelled", "run.created"]


def test_add_missing_columns_on_old_database(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'old.db'}"
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE organizations (id VARCHAR(32) PRIMARY KEY, name VARCHAR(200), kind VARCHAR(32), created_at TIMESTAMP)"))
        conn.execute(text("INSERT INTO organizations VALUES ('o1', 'Old org', 'vendor', '2026-11-01')"))
    engine.dispose()
    monkeypatch.setenv("PHISHSCALE_DATABASE_URL", url)
    config.get_settings.cache_clear()
    db.reset_engine()
    added = db.init_db()
    assert "organizations.scope_domains" in added
    columns = {c["name"] for c in inspect(db.get_engine()).get_columns("organizations")}
    assert {"scope_domains", "scope_expires_at", "scope_note"} <= columns
    assert db.init_db() == []
    from phishscale.models import Organization

    with session_factory()() as session:
        assert session.get(Organization, "o1").scope_domains == []
    db.reset_engine()
    config.get_settings.cache_clear()


def test_records_fixture_is_stable():
    assert len(corpus_records()) == 61


def test_api_timestamps_are_utc_aware(client: TestClient):
    org = client.post("/v1/orgs", json={"name": "Clock"}).json()
    assert org["created_at"].endswith(("+00:00", "Z"))
    stored = datetime.fromisoformat(org["created_at"].replace("Z", "+00:00"))
    assert abs((datetime.now(UTC) - stored).total_seconds()) < 60
