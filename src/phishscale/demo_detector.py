import re

from fastapi import FastAPI
from pydantic import BaseModel

SIGNALS = {
    r"\[link\]": 0.25,
    r"\b(verify|confirm|validate)\b": 0.2,
    r"\b(password|credentials?|login|sign[- ]?in|account)\b": 0.15,
    r"\b(urgent|immediately|within 24 hours|today|suspend(ed)?|locked|expire[sd]?)\b": 0.2,
    r"\b(invoice|payment|wire|bank|refund|gift card)\b": 0.15,
    r"\b(click|open the attachment|download)\b": 0.1,
}


class ContractRequest(BaseModel):
    id: str
    subject: str = ""
    text: str = ""
    html: str | None = None
    raw: str | None = None


def create_demo_app(threshold: float = 0.5) -> FastAPI:
    app = FastAPI(title="PhishScale demo keyword detector")

    @app.post("/classify")
    def classify(body: ContractRequest) -> dict:
        content = f"{body.subject}\n{body.text}\n{body.html or ''}".lower()
        score = min(1.0, sum(weight for pattern, weight in SIGNALS.items() if re.search(pattern, content)))
        return {"verdict": "phishing" if score >= threshold else "benign", "score": round(score, 3)}

    return app
