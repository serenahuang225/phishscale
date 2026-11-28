import os
from email.message import EmailMessage
from email.utils import formatdate

from phishscale.detectors.base import DetectorError, EmailPayload


def read_env(name: str | None) -> str | None:
    if not name:
        return None
    value = os.environ.get(name)
    if value is None:
        raise DetectorError(f"environment variable {name} is not set")
    return value


def compose_basic(payload: EmailPayload, *, to_address: str = "recipient@example.org") -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = payload.subject or ""
    msg["From"] = payload.sender or "unknown@example.org"
    msg["To"] = to_address
    msg["Date"] = formatdate(localtime=False)
    msg.set_content(payload.body_text or "")
    if payload.body_html:
        msg.add_alternative(payload.body_html, subtype="html")
    return msg


def build_message(payload: EmailPayload) -> bytes:
    if payload.raw_eml:
        raw = payload.raw_eml.replace("\r\n", "\n").replace("\n", "\r\n")
        return raw.encode("utf-8", errors="replace")
    return compose_basic(payload).as_bytes()


def truncate(text: str, limit: int = 4000) -> str:
    return text if len(text) <= limit else text[:limit] + "...[truncated]"
