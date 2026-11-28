import json
import socket
import threading

import httpx
import pytest

from phishscale.detectors.base import DetectorError, EmailPayload
from phishscale.detectors.configs import validate_config
from phishscale.detectors.endpoint import EndpointDetector
from phishscale.detectors.llm import LLMDetector, parse_label, strip_thinking
from phishscale.detectors.message import build_message
from phishscale.detectors.registry import build_detector, config_hash
from phishscale.detectors.rspamd import RspamdDetector
from phishscale.detectors.spamassassin import SpamAssassinDetector, parse_spamd_response

PAYLOAD = EmailPayload(token="tok123", subject="Invoice overdue", sender="billing@example.org", body_text="Please pay via [LINK] today.", body_html="<p>Please pay via [LINK] today.</p>")


def json_transport(handler_body, status=200, seen=None):
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        body = handler_body(request) if callable(handler_body) else handler_body
        return httpx.Response(status, json=body)

    return httpx.MockTransport(handler)


@pytest.mark.parametrize(
    "body,threshold,expected",
    [
        ({"verdict": "phishing", "score": 0.9}, None, True),
        ({"verdict": "Benign"}, None, False),
        ({"verdict": "QUARANTINE"}, None, True),
        ({"score": 0.7}, 0.5, True),
        ({"score": 0.2}, 0.5, False),
        ({"score": 0.7}, None, None),
    ],
)
def test_endpoint_verdict_mapping(body, threshold, expected):
    seen = []
    det = EndpointDetector({"url": "https://detector.test/classify", "flag_threshold": threshold}, transport=json_transport(body, seen=seen))
    result = det.classify(PAYLOAD)
    assert result.flagged is expected
    assert result.latency_ms is not None
    sent = json.loads(seen[0].content)
    assert sent["id"] == "tok123" and sent["from"] == "billing@example.org" and sent["text"].startswith("Please pay")
    if expected is None:
        assert result.error


def test_endpoint_auth_and_http_error(monkeypatch):
    monkeypatch.setenv("PARTNER_KEY", "s3cret")
    seen = []
    det = EndpointDetector({"url": "https://detector.test/c", "auth_env": "PARTNER_KEY"}, transport=json_transport({"error": "x"}, status=500, seen=seen))
    result = det.classify(PAYLOAD)
    assert seen[0].headers["Authorization"] == "Bearer s3cret"
    assert result.flagged is None and "500" in result.error


def test_endpoint_missing_env():
    with pytest.raises(DetectorError):
        EndpointDetector({"url": "https://detector.test/c", "auth_env": "DEFINITELY_NOT_SET_PHISHSCALE"})


def test_endpoint_network_error():
    def boom(request):
        raise httpx.ConnectError("refused")

    det = EndpointDetector({"url": "https://detector.test/c"}, transport=httpx.MockTransport(boom))
    result = det.classify(PAYLOAD)
    assert result.flagged is None and "ConnectError" in result.error


def test_strip_thinking_and_parse():
    text = '<think>maybe {"label":"benign"} hmm</think>\n{"label": "phishing", "confidence": 0.8}'
    assert "<think>" not in strip_thinking(text)
    assert parse_label(text) == ("phishing", 0.8)
    assert parse_label("This email is benign.") == ("benign", None)
    assert parse_label("unclear") == (None, None)
    assert parse_label("<think>unterminated phishing") == (None, None)


def chat_body(content, usage=None):
    return {"model": "qwen3-8b", "choices": [{"message": {"content": content}}], "usage": usage or {"prompt_tokens": 120, "completion_tokens": 9}}


def test_llm_detector_parses_and_records_usage():
    seen = []
    det = LLMDetector(
        {
            "base_url": "http://vllm.test:8000/v1",
            "model": "qwen3-8b",
            "extra_body": {"chat_template_kwargs": {"enable_thinking": False}},
            "price_per_mtok_in": 0.1,
            "price_per_mtok_out": 0.4,
        },
        transport=json_transport(chat_body('<think>x</think>{"label":"benign","confidence":0.9}'), seen=seen),
    )
    result = det.classify(PAYLOAD)
    sent = json.loads(seen[0].content)
    assert str(seen[0].url) == "http://vllm.test:8000/v1/chat/completions"
    assert sent["chat_template_kwargs"] == {"enable_thinking": False}
    assert "<<<EMAIL>>>" in sent["messages"][1]["content"]
    assert result.flagged is False
    assert result.score == pytest.approx(0.1)
    assert result.tokens_in == 120 and result.tokens_out == 9
    assert result.raw["cost_usd"] == pytest.approx((120 * 0.1 + 9 * 0.4) / 1_000_000)


def test_llm_detector_fallback_and_unparseable():
    det = LLMDetector({"base_url": "http://vllm.test/v1", "model": "m"}, transport=json_transport(chat_body("Verdict: phishing")))
    result = det.classify(PAYLOAD)
    assert result.flagged is True and result.score is None
    det2 = LLMDetector({"base_url": "http://vllm.test/v1", "model": "m"}, transport=json_transport(chat_body("I cannot tell.")))
    result2 = det2.classify(PAYLOAD)
    assert result2.flagged is None and result2.error


class FakeSpamd:
    def __init__(self, response: bytes):
        self.response = response
        self.received = b""
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(1)
        self.port = self.sock.getsockname()[1]
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()

    def serve(self):
        conn, _ = self.sock.accept()
        with conn:
            while True:
                chunk = conn.recv(65536)
                if not chunk:
                    break
                self.received += chunk
            conn.sendall(self.response)
        self.sock.close()


def test_spamassassin_against_fake_spamd():
    server = FakeSpamd(b"SPAMD/1.1 0 EX_OK\r\nContent-length: 30\r\nSpam: True ; 15.3 / 5.0\r\n\r\nBAYES_99,URIBL_BLOCKED,HTML_MESSAGE")
    det = SpamAssassinDetector({"host": "127.0.0.1", "port": server.port, "timeout_s": 5})
    result = det.classify(PAYLOAD)
    server.thread.join(timeout=5)
    assert server.received.startswith(b"SYMBOLS SPAMC/1.5\r\nContent-length: ")
    assert b"Subject: Invoice overdue" in server.received
    assert result.flagged is True and result.score == 15.3
    assert result.raw["symbols"] == ["BAYES_99", "URIBL_BLOCKED", "HTML_MESSAGE"]


def test_spamd_parse_errors():
    with pytest.raises(ValueError):
        parse_spamd_response(b"SPAMD/1.1 76 EX_PROTOCOL\r\n\r\n")
    assert parse_spamd_response(b"SPAMD/1.1 0 EX_OK\r\nSpam: False ; -1.2 / 5.0\r\n\r\n")["is_spam"] is False


def test_spamassassin_connection_refused():
    det = SpamAssassinDetector({"host": "127.0.0.1", "port": 1, "timeout_s": 1})
    result = det.classify(PAYLOAD)
    assert result.flagged is None and result.error


@pytest.mark.parametrize("action,expected", [("reject", True), ("add header", True), ("no action", False), ("greylist", False)])
def test_rspamd_action_mapping(action, expected):
    seen = []
    body = {"action": action, "score": 7.5, "required_score": 15, "symbols": {"R_SPF_FAIL": {"score": 1.5, "description": "x"}}}
    det = RspamdDetector({"url": "http://rspamd.test:11333"}, transport=json_transport(body, seen=seen))
    result = det.classify(PAYLOAD)
    assert str(seen[0].url) == "http://rspamd.test:11333/checkv2"
    assert result.flagged is expected
    assert result.raw["symbols"] == {"R_SPF_FAIL": 1.5}


def test_build_message_prefers_raw():
    raw = EmailPayload(token="t", subject="s", sender="a@b.c", body_text="x", raw_eml="Subject: raw\nFrom: a@b.c\n\nbody")
    assert build_message(raw).startswith(b"Subject: raw\r\n")
    assert b"Subject: Invoice overdue" in build_message(PAYLOAD)


def test_config_validation_errors():
    with pytest.raises(ValueError, match="link_domain"):
        validate_config("mailbox", {"smtp_host": "smtp.test", "from_address": "t@send.test", "link_mode": "owned_domain"})
    with pytest.raises(ValueError, match="unknown field"):
        validate_config("endpoint", {"url": "https://x.test", "surprise": 1})
    with pytest.raises(ValueError, match="allow_live_urls"):
        validate_config("mailbox", {"smtp_host": "smtp.test", "from_address": "t@send.test", "allow_live_urls": True})
    with pytest.raises(ValueError, match="unknown detector kind"):
        validate_config("nope", {})
    with pytest.raises(ValueError):
        validate_config("mailbox", {"smtp_host": "smtp.test", "from_address": "t@send.test", "messages_per_hour": 0})
    ok = validate_config("mailbox", {"smtp_host": "smtp.test", "from_address": "t@send.test", "link_mode": "owned_domain", "link_domain": "Links.Test"})
    assert ok["link_domain"] == "links.test" and ok["messages_per_hour"] == 300


def test_config_hash_stable_and_registry():
    a = config_hash("endpoint", {"url": "https://x.test", "timeout_s": 30})
    b = config_hash("endpoint", {"timeout_s": 30, "url": "https://x.test"})
    c = config_hash("endpoint", {"url": "https://y.test", "timeout_s": 30})
    assert a == b != c and len(a) == 64
    det = build_detector("rspamd", {})
    assert det.kind == "rspamd"
    with pytest.raises(DetectorError):
        build_detector("mailbox", {"smtp_host": "smtp.test", "from_address": "t@send.test"})
    with pytest.raises(DetectorError):
        build_detector("endpoint", {"url": "nope"})
