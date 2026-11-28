import smtplib
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import dns.resolver
import httpx
import pytest

from phishscale.detectors.base import DetectorError, EmailPayload, MailboxTargetInfo
from phishscale.mailbox import sender as sender_mod
from phishscale.mailbox.collectors import GraphCollector, build_collector, parse_spam_headers, validate_collector
from phishscale.mailbox.compose import compose_delivery
from phishscale.mailbox.detector import SmtpMailboxDetector
from phishscale.mailbox.sender import SmtpSender
from phishscale.mailbox.verify import expected_record, verification_record_name, verify_domain_txt

PAYLOAD = EmailPayload(
    token="abc123",
    subject="Your mailbox is almost full",
    sender="it-support@example.org",
    body_text="Review your storage here: [LINK]",
    body_html='<p>Review your storage <a href="[LINK]">here</a>. Or paste [LINK]</p>',
    raw_eml="Subject: original\nX-Original: leak\n\nraw body",
)

MAILBOX_CFG = {"smtp_host": "smtp.send.test", "from_address": "notices@send.test", "smtp_starttls": False}
GRAPH_COLLECTOR = {"kind": "graph", "tenant_id": "tid", "client_id": "cid", "client_secret_env": "GRAPH_SECRET"}


def compose(payload=PAYLOAD, **kw):
    args = dict(from_address="notices@send.test", from_name="Notices", to_address="bench@partner.test", sending_domain="send.test", link_mode="placeholder", link_domain=None)
    args.update(kw)
    return compose_delivery(payload, **args)


def test_compose_placeholder_mode_keeps_placeholder_and_ignores_raw():
    msg = compose()
    assert msg["Message-ID"] == "<abc123@send.test>"
    assert msg["To"] == "bench@partner.test"
    assert msg["Subject"] == "Your mailbox is almost full"
    assert msg["X-Original"] is None
    assert not any(k.lower().startswith("x-phishscale") for k in msg.keys())
    assert "[LINK]" in msg.get_body(("plain",)).get_content()


def test_compose_placeholder_mode_rejects_real_urls():
    bad_text = EmailPayload(token="t", subject="s", sender="a@b.test", body_text="go to https://evil.test/login now")
    with pytest.raises(DetectorError):
        compose(bad_text)
    bad_html = EmailPayload(token="t", subject="s", sender="a@b.test", body_text="ok", body_html='<a href="http://evil.test">x</a>')
    with pytest.raises(DetectorError):
        compose(bad_html)
    bare = EmailPayload(token="t", subject="s", sender="a@b.test", body_text="visit www.evil.test")
    with pytest.raises(DetectorError):
        compose(bare)


def test_compose_owned_domain_rewrites_links():
    msg = compose(link_mode="owned_domain", link_domain="links.test")
    text = msg.get_body(("plain",)).get_content()
    html = msg.get_body(("html",)).get_content()
    assert "https://links.test/t/abc123" in text and "[LINK]" not in text
    assert 'href="https://links.test/t/abc123"' in html and "[LINK]" not in html
    mixed = EmailPayload(token="t2", subject="s", sender="a@b.test", body_text="[LINK] and https://evil.test")
    with pytest.raises(DetectorError):
        compose(mixed, link_mode="owned_domain", link_domain="links.test")


class FakeSMTP:
    instances = []

    def __init__(self, host, port, timeout=None):
        self.host, self.port = host, port
        self.sent = []
        self.logged_in = None
        self.fail = FakeSMTP.fail_mode
        FakeSMTP.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def ehlo(self):
        pass

    def starttls(self, context=None):
        self.tls = True

    def login(self, u, p):
        self.logged_in = (u, p)

    def send_message(self, msg):
        if self.fail == "refused":
            raise smtplib.SMTPRecipientsRefused({"bench@partner.test": (550, b"5.7.1 rejected as spam")})
        if self.fail == "data5xx":
            raise smtplib.SMTPDataError(554, b"content rejected")
        if self.fail == "data4xx":
            raise smtplib.SMTPDataError(451, b"try later")
        if self.fail == "network":
            raise ConnectionRefusedError("no route")
        self.sent.append(msg)
        return {}


@pytest.fixture
def fake_smtp(monkeypatch):
    FakeSMTP.instances = []
    FakeSMTP.fail_mode = None
    monkeypatch.setattr(sender_mod.smtplib, "SMTP", FakeSMTP)
    return FakeSMTP


@pytest.mark.parametrize(
    "mode,delivered,rejected,has_error",
    [(None, True, False, False), ("refused", False, True, False), ("data5xx", False, True, False), ("data4xx", False, False, True), ("network", False, False, True)],
)
def test_smtp_sender_outcomes(fake_smtp, monkeypatch, mode, delivered, rejected, has_error):
    monkeypatch.setenv("SMTP_USER", "u")
    monkeypatch.setenv("SMTP_PASS", "p")
    fake_smtp.fail_mode = mode
    s = SmtpSender({**MAILBOX_CFG, "smtp_username_env": "SMTP_USER", "smtp_password_env": "SMTP_PASS", "messages_per_hour": 120})
    assert s.min_interval_seconds == 30
    result = s.send(compose())
    assert result.delivered is delivered and result.rejected is rejected
    assert bool(result.error) is has_error
    assert fake_smtp.instances[0].logged_in == ("u", "p")


def graph_transport(found_folder="inbox", found=True, calls=None):
    def handler(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(request)
        url = str(request.url)
        if "login.microsoftonline.com" in url:
            return httpx.Response(200, json={"access_token": "tok", "expires_in": 3600})
        path = urlsplit(url).path
        if path.endswith("/mailFolders/inbox"):
            return httpx.Response(200, json={"id": "F_INBOX"})
        if path.endswith("/mailFolders/junkemail"):
            return httpx.Response(200, json={"id": "F_JUNK"})
        if path.endswith("/mailFolders/F_OTHER"):
            return httpx.Response(200, json={"displayName": "Quarantine Review"})
        if path.endswith("/messages"):
            qs = parse_qs(urlsplit(url).query)
            assert qs["$filter"] == ["internetMessageId eq '<abc123@send.test>'"]
            if not found:
                return httpx.Response(200, json={"value": []})
            parent = {"inbox": "F_INBOX", "junk": "F_JUNK", "other": "F_OTHER"}[found_folder]
            return httpx.Response(200, json={"value": [{"id": "M1", "parentFolderId": parent}]})
        if path.endswith("/messages/M1"):
            return httpx.Response(
                200,
                json={
                    "internetMessageHeaders": [
                        {"name": "X-Forefront-Antispam-Report", "value": "CIP:1.2.3.4;CTRY:;LANG:en;SCL:5;SRV:;IPV:NLI;SFV:SPM;"},
                        {"name": "X-Microsoft-Antispam", "value": "BCL:0;"},
                    ]
                },
            )
        return httpx.Response(404, json={})

    return httpx.MockTransport(handler)


@pytest.mark.parametrize("folder,flagged,label", [("inbox", False, "inbox"), ("junk", True, "junk"), ("other", True, "other:Quarantine Review")])
def test_graph_collector_folder_mapping(monkeypatch, folder, flagged, label):
    monkeypatch.setenv("GRAPH_SECRET", "x")
    calls = []
    col = GraphCollector(GRAPH_COLLECTOR, transport=graph_transport(folder, calls=calls), default_mailbox="bench@partner.test")
    result = col.find("<abc123@send.test>")
    assert result.flagged is flagged
    assert result.raw["folder"] == label
    assert result.raw["scl"] == 5 and result.raw["sfv"] == "SPM" and result.raw["bcl"] == 0
    assert result.score == 5.0
    assert any("/users/bench@partner.test/messages" in str(c.url) for c in calls)
    token_calls = [c for c in calls if "login.microsoftonline.com" in str(c.url)]
    col.find("<abc123@send.test>")
    assert len([c for c in calls if "login.microsoftonline.com" in str(c.url)]) == len(token_calls) == 1


def test_graph_collector_not_found(monkeypatch):
    monkeypatch.setenv("GRAPH_SECRET", "x")
    col = GraphCollector(GRAPH_COLLECTOR, transport=graph_transport(found=False), default_mailbox="bench@partner.test")
    result = col.find("<abc123@send.test>")
    assert result.flagged is None and result.raw == {"status": "not_found"} and result.error is None


def test_collector_validation():
    with pytest.raises(ValueError):
        validate_collector({"kind": "pop3"})
    with pytest.raises(ValueError, match="unknown field"):
        validate_collector({**GRAPH_COLLECTOR, "extra": 1})
    imap = validate_collector({"kind": "imap", "host": "imap.test", "username_env": "U", "password_env": "P"})
    assert imap["folders"] == {"inbox": "INBOX", "junk": "Junk"}
    with pytest.raises(DetectorError):
        build_collector(GRAPH_COLLECTOR | {"client_secret_env": "UNSET_SECRET_PHISHSCALE"}, default_mailbox="x@y.test")


def test_parse_spam_headers():
    out = parse_spam_headers({"x-spam-status": "Yes, score=9", "Authentication-Results": "spf=fail"})
    assert out == {"x_spam_status": "Yes, score=9", "authentication_results": "spf=fail"}


class FakeResolver:
    def __init__(self, records=None, exc=None):
        self.records, self.exc = records, exc
        self.asked = None

    def resolve(self, name, rtype):
        self.asked = (name, rtype)
        if self.exc:
            raise self.exc
        return [SimpleNamespace(strings=[r.encode()]) for r in self.records]


def test_verify_domain_txt():
    assert verification_record_name("Partner.test.") == "_phishscale.partner.test"
    r = FakeResolver(records=["v=spf1 -all", expected_record("tok9")])
    assert verify_domain_txt("partner.test", "tok9", resolver=r) is True
    assert r.asked == ("_phishscale.partner.test", "TXT")
    assert verify_domain_txt("partner.test", "other", resolver=FakeResolver(records=[expected_record("tok9")])) is False
    assert verify_domain_txt("partner.test", "tok9", resolver=FakeResolver(exc=dns.resolver.NXDOMAIN())) is False
    assert verify_domain_txt("partner.test", "tok9", resolver=FakeResolver(exc=dns.resolver.NoAnswer())) is False


def test_mailbox_detector_requires_verification_and_round_trips(fake_smtp, monkeypatch):
    monkeypatch.setenv("GRAPH_SECRET", "x")
    unverified = MailboxTargetInfo(id="m1", address="bench@partner.test", domain="partner.test", verified=False, collector=GRAPH_COLLECTOR)
    with pytest.raises(DetectorError):
        SmtpMailboxDetector(MAILBOX_CFG, unverified)
    target = MailboxTargetInfo(id="m1", address="bench@partner.test", domain="partner.test", verified=True, collector=GRAPH_COLLECTOR)
    det = SmtpMailboxDetector(MAILBOX_CFG, target, transport=graph_transport("junk"))
    delivered = det.deliver(PAYLOAD)
    assert delivered.delivered is True
    sent = fake_smtp.instances[0].sent[0]
    assert sent["Message-ID"] == "<abc123@send.test>" and sent["To"] == "bench@partner.test"
    result = det.collect(PAYLOAD)
    assert result.flagged is True and result.raw["folder"] == "junk"
    refused = det.deliver(EmailPayload(token="z", subject="s", sender="a@b.test", body_text="https://evil.test"))
    assert refused.delivered is False and refused.raw["status"] == "policy_refused"
