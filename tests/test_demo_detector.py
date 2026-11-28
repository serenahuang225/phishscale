from fastapi.testclient import TestClient

from phishscale.demo_detector import create_demo_app


def test_demo_detector_contract():
    client = TestClient(create_demo_app())
    phish = client.post("/classify", json={"id": "a", "subject": "Urgent", "text": "Verify your account password at [LINK] today"}).json()
    benign = client.post("/classify", json={"id": "b", "subject": "Lunch", "text": "See you at noon"}).json()
    assert phish["verdict"] == "phishing" and phish["score"] >= 0.5
    assert benign == {"verdict": "benign", "score": 0.0}
