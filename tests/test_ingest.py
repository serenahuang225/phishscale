import csv

from phishscale.corpus.importers import kaggle_kd10000
from phishscale.corpus.ingest import EmailRecord, content_hash, import_records
from phishscale.corpus.safety import check_generated_phish, sanitize_html, sanitize_links
from phishscale.db import session_factory
from phishscale.decode import decoded_view, detect_hidden_techniques, visible_text_from_html
from phishscale.models import Corpus


def test_visible_text_drops_hidden_html():
    html = (
        '<p>Your mailbox is full.</p>'
        '<span style="font-size:0px">quarterly newsletter recipe</span>'
        '<div style="display: none">ignore</div>'
        '<p style="color:#ffffff;background-color:#FFFFFF">white on white</p>'
    )
    text = visible_text_from_html(html)
    assert "mailbox is full" in text
    assert "newsletter" not in text and "ignore" not in text and "white on white" not in text
    assert detect_hidden_techniques("", html) == ["hidden_html"]


def test_invisible_unicode_and_base64_links_are_decoded():
    tagged = "fun\U000e0041ding"
    body = f"Review the {tagged} request at https://example.test/r?e=cmVwb3J0cGhpc2hpbmdAYXB3Zy5vcmc="
    techniques = detect_hidden_techniques(body, None)
    assert techniques == ["invisible_unicode", "base64_link"]
    _, decoded = decoded_view("Subject", body, None)
    assert "funding" in decoded
    assert "reportphishing@apwg.org" in decoded


def test_generated_phish_must_be_inert():
    ok = check_generated_phish("Please verify here: [LINK]", None, None)
    assert ok.ok
    missing = check_generated_phish("Please verify your account", None, None)
    assert not missing.ok
    live = check_generated_phish("Verify at [LINK] or https://evil.example/login", None, None)
    assert not live.ok and live.live_urls == ["https://evil.example/login"]
    allowed = check_generated_phish("Go to https://t.cams-test.org/x [LINK]", None, None, allowed_link_domains=("cams-test.org",))
    assert allowed.ok


def test_sanitize_links():
    assert sanitize_links("visit https://bad.example/a now") == "visit [LINK] now"
    html = sanitize_html('<a href="https://bad.example/a">https://bad.example/a</a>')
    assert "bad.example" not in html


def test_import_rejects_live_generated_phish_and_tags_techniques(app_env):
    with session_factory()() as session:
        corpus = Corpus(name="t", version="1")
        session.add(corpus)
        session.flush()
        result = import_records(
            session,
            corpus,
            [
                {"external_id": "a", "label": "phish", "source": "generated", "body_text": "Pay the invoice: [LINK]", "lure_type": "Invoice Payment"},
                {"external_id": "b", "label": "phish", "source": "generated", "body_text": "Pay at https://evil.example"},
                {"external_id": "c", "label": "benign", "source": "donated", "body_text": "x", "body_html": '<p>Hi</p><span style="font-size:0">pre</span>'},
                {"external_id": "d", "label": "phish", "source": "apwg", "body_text": "Login https://real-phish.example/x"},
                {"external_id": "a", "label": "phish", "source": "generated", "body_text": "dup [LINK]"},
                {"external_id": "e", "label": "phish", "source": "generated"},
            ],
        )
        session.commit()
        assert result.imported == 3
        assert result.duplicates == 1
        assert {r["external_id"] for r in result.rejected} == {"b", "e"}
        emails = {e.external_id: e for e in corpus.emails}
        assert emails["a"].lure_type == "invoice_payment"
        assert emails["c"].hidden_techniques == ["hidden_html"]
        assert emails["d"].has_live_urls is True


def test_content_hash_is_stable():
    record = EmailRecord(external_id="x", label="benign", source="public", body_text="hello")
    assert content_hash(record) == content_hash(EmailRecord(external_id="y", label="benign", source="public", body_text="hello"))


def test_kaggle_importer_strips_label_artifacts(tmp_path):
    path = tmp_path / "kd.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["text", "label", "phishing_type", "severity", "confidence"])
        writer.writeheader()
        writer.writerow({"text": "Subject: Office maintenance\n\nThe printer is fixed.", "label": "0", "phishing_type": "legitimate", "severity": "low", "confidence": "0.95"})
        writer.writerow({"text": "Hello, your profile is locked. Verify now.\n\nKeywords: pin up", "label": "1", "phishing_type": "credential_harvesting", "severity": "high", "confidence": "0.89"})
    records = list(kaggle_kd10000(path))
    assert records[0]["subject"] == "Office maintenance"
    assert records[0]["body_text"] == "The printer is fixed."
    assert records[0]["label"] == "benign" and records[0]["lure_type"] is None
    assert records[1]["body_text"] == "Hello, your profile is locked. Verify now."
    assert records[1]["meta"]["keywords"] == "pin up"
    assert records[1]["lure_type"] == "credential_harvesting"
    assert all(r["split"] == "dev" and r["source"] == "public" for r in records)
    assert not any(r["body_text"].startswith("Subject:") or "Keywords:" in r["body_text"] for r in records)
