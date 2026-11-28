import re
import socket
import time
from typing import Any

from phishscale.detectors.base import DetectionResult, Detector, EmailPayload
from phishscale.detectors.configs import SpamAssassinConfig, parse_config
from phishscale.detectors.message import build_message, truncate

SPAM_RE = re.compile(r"^Spam:\s*(True|False|Yes|No)\s*;\s*(-?[\d.]+)\s*/\s*(-?[\d.]+)", re.IGNORECASE | re.MULTILINE)
STATUS_RE = re.compile(r"^SPAMD/[\d.]+\s+(\d+)\s+(.*)$", re.MULTILINE)


def parse_spamd_response(data: bytes) -> dict[str, Any]:
    text = data.decode("utf-8", errors="replace")
    head, _, body = text.replace("\r\n", "\n").partition("\n\n")
    status = STATUS_RE.search(head)
    if not status:
        raise ValueError("no SPAMD status line")
    code = int(status.group(1))
    if code != 0:
        raise ValueError(f"spamd error {code}: {status.group(2).strip()}")
    match = SPAM_RE.search(head)
    if not match:
        raise ValueError("no Spam header in spamd response")
    symbols = [s.strip() for s in body.replace("\n", ",").split(",") if s.strip()]
    return {
        "is_spam": match.group(1).lower() in {"true", "yes"},
        "score": float(match.group(2)),
        "threshold": float(match.group(3)),
        "symbols": symbols,
    }


class SpamAssassinDetector(Detector):
    kind = "spamassassin"

    def __init__(self, config: dict[str, Any]) -> None:
        cfg = parse_config("spamassassin", config)
        assert isinstance(cfg, SpamAssassinConfig)
        self.config = cfg

    def _exchange(self, message: bytes) -> bytes:
        request = b"SYMBOLS SPAMC/1.5\r\nContent-length: " + str(len(message)).encode() + b"\r\n\r\n" + message
        with socket.create_connection((self.config.host, self.config.port), timeout=self.config.timeout_s) as sock:
            sock.sendall(request)
            sock.shutdown(socket.SHUT_WR)
            chunks = []
            while True:
                chunk = sock.recv(65536)
                if not chunk:
                    break
                chunks.append(chunk)
        return b"".join(chunks)

    def classify(self, email: EmailPayload) -> DetectionResult:
        message = build_message(email)
        start = time.perf_counter()
        try:
            response = self._exchange(message)
        except OSError as exc:
            return DetectionResult(flagged=None, latency_ms=(time.perf_counter() - start) * 1000, error=f"spamd connection failed: {exc}")
        latency = (time.perf_counter() - start) * 1000
        try:
            parsed = parse_spamd_response(response)
        except ValueError as exc:
            return DetectionResult(flagged=None, latency_ms=latency, raw={"response": truncate(response.decode("utf-8", errors="replace"))}, error=str(exc))
        return DetectionResult(flagged=parsed["is_spam"], score=parsed["score"], latency_ms=latency, raw=parsed)
