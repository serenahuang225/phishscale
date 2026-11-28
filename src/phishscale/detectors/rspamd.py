import time
from typing import Any

import httpx

from phishscale.detectors.base import DetectionResult, Detector, EmailPayload
from phishscale.detectors.configs import RspamdConfig, parse_config
from phishscale.detectors.message import build_message, read_env, truncate


def parse_rspamd(body: dict[str, Any], flag_actions: list[str]) -> tuple[bool | None, float | None, dict[str, Any]]:
    action = body.get("action")
    score = body.get("score")
    try:
        score = float(score) if score is not None else None
    except (TypeError, ValueError):
        score = None
    symbols_in = body.get("symbols") or {}
    symbols: dict[str, float | None] = {}
    if isinstance(symbols_in, dict):
        for name, info in symbols_in.items():
            value = info.get("score") if isinstance(info, dict) else None
            try:
                symbols[name] = float(value) if value is not None else None
            except (TypeError, ValueError):
                symbols[name] = None
    raw = {"action": action, "score": score, "required_score": body.get("required_score"), "symbols": symbols}
    if not isinstance(action, str):
        return None, score, raw
    wanted = {a.lower() for a in flag_actions}
    return action.lower() in wanted, score, raw


class RspamdDetector(Detector):
    kind = "rspamd"

    def __init__(self, config: dict[str, Any], transport: httpx.BaseTransport | None = None) -> None:
        cfg = parse_config("rspamd", config)
        assert isinstance(cfg, RspamdConfig)
        self.config = cfg
        headers = {}
        password = read_env(cfg.password_env)
        if password:
            headers["Password"] = password
        self.client = httpx.Client(timeout=cfg.timeout_s, headers=headers, transport=transport)

    def classify(self, email: EmailPayload) -> DetectionResult:
        message = build_message(email)
        start = time.perf_counter()
        try:
            resp = self.client.post(f"{self.config.url}/checkv2", content=message)
        except httpx.HTTPError as exc:
            return DetectionResult(flagged=None, latency_ms=(time.perf_counter() - start) * 1000, error=f"request failed: {exc.__class__.__name__}: {exc}")
        latency = (time.perf_counter() - start) * 1000
        if resp.status_code >= 400:
            return DetectionResult(flagged=None, latency_ms=latency, raw={"status_code": resp.status_code, "body": truncate(resp.text)}, error=f"rspamd returned HTTP {resp.status_code}")
        try:
            body = resp.json()
        except ValueError:
            return DetectionResult(flagged=None, latency_ms=latency, raw={"body": truncate(resp.text)}, error="rspamd did not return JSON")
        flagged, score, raw = parse_rspamd(body if isinstance(body, dict) else {}, self.config.flag_actions)
        error = None if flagged is not None else "rspamd response had no action"
        return DetectionResult(flagged=flagged, score=score, latency_ms=latency, raw=raw, error=error)

    def close(self) -> None:
        self.client.close()
