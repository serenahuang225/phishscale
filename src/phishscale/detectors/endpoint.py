import time
from typing import Any

import httpx

from phishscale.detectors.base import DetectionResult, Detector, EmailPayload
from phishscale.detectors.configs import EndpointConfig, parse_config
from phishscale.detectors.message import read_env, truncate

FLAG_VERDICTS = {"phishing", "phish", "spam", "malicious", "suspicious", "block", "blocked", "quarantine", "quarantined"}


def map_verdict(body: dict[str, Any], threshold: float | None) -> tuple[bool | None, float | None]:
    score = body.get("score")
    try:
        score = float(score) if score is not None else None
    except (TypeError, ValueError):
        score = None
    verdict = body.get("verdict")
    if isinstance(verdict, str) and verdict.strip():
        return verdict.strip().lower() in FLAG_VERDICTS, score
    if score is not None and threshold is not None:
        return score >= threshold, score
    return None, score


class EndpointDetector(Detector):
    kind = "endpoint"

    def __init__(self, config: dict[str, Any], transport: httpx.BaseTransport | None = None) -> None:
        cfg = parse_config("endpoint", config)
        assert isinstance(cfg, EndpointConfig)
        self.config = cfg
        headers = {"Content-Type": "application/json", **cfg.extra_headers}
        secret = read_env(cfg.auth_env)
        if secret:
            headers[cfg.auth_header] = f"{cfg.auth_scheme} {secret}".strip() if cfg.auth_scheme else secret
        self.client = httpx.Client(timeout=cfg.timeout_s, headers=headers, transport=transport)

    def classify(self, email: EmailPayload) -> DetectionResult:
        payload = {
            "id": email.token,
            "subject": email.subject,
            "from": email.sender,
            "text": email.body_text,
            "html": email.body_html,
            "raw": email.raw_eml,
        }
        start = time.perf_counter()
        try:
            resp = self.client.post(self.config.url, json=payload)
        except httpx.HTTPError as exc:
            return DetectionResult(flagged=None, error=f"request failed: {exc.__class__.__name__}: {exc}", latency_ms=(time.perf_counter() - start) * 1000)
        latency = (time.perf_counter() - start) * 1000
        raw: dict[str, Any] = {"status_code": resp.status_code, "body": truncate(resp.text)}
        if resp.status_code >= 400:
            return DetectionResult(flagged=None, raw=raw, latency_ms=latency, error=f"endpoint returned HTTP {resp.status_code}")
        try:
            body = resp.json()
        except ValueError:
            return DetectionResult(flagged=None, raw=raw, latency_ms=latency, error="endpoint did not return JSON")
        if not isinstance(body, dict):
            return DetectionResult(flagged=None, raw=raw, latency_ms=latency, error="endpoint JSON is not an object")
        flagged, score = map_verdict(body, self.config.flag_threshold)
        error = None if flagged is not None else "response had no usable verdict or score threshold"
        return DetectionResult(flagged=flagged, score=score, raw=raw, latency_ms=latency, error=error)

    def close(self) -> None:
        self.client.close()
