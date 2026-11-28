from typing import Any

from phishscale.corpus.safety import sanitize_html, sanitize_links
from phishscale.decode import decoded_view
from phishscale.detectors.base import EmailPayload
from phishscale.models import DetectorKind, Email, View


def build_payload(
    email: Email,
    view: str,
    token: str,
    detector_kind: str,
    detector_config: dict[str, Any],
    placeholder: str = "[LINK]",
) -> EmailPayload:
    subject, sender, text, html, raw = email.subject, email.sender, email.body_text, email.body_html, email.raw_eml
    if view == View.decoded:
        subject, text = decoded_view(subject, text, html)
        html, raw = None, None
    external = detector_kind in (DetectorKind.endpoint, DetectorKind.mailbox)
    if detector_kind == DetectorKind.mailbox:
        raw = None
    if external and email.has_live_urls and not detector_config.get("allow_live_urls", False):
        text = sanitize_links(text, placeholder) or ""
        html = sanitize_html(html, placeholder)
        raw = None
    return EmailPayload(token=token, subject=subject, sender=sender, body_text=text, body_html=html, raw_eml=raw)
