import html as html_lib
import re
from email.message import EmailMessage
from email.utils import formataddr, formatdate
from urllib.parse import urlsplit

from phishscale.detectors.base import DetectorError, EmailPayload

URL_RE = re.compile(r"(?i)\b(?:https?://|ftp://|www\.)[^\s<>\"')\]]+")
ATTR_RE = re.compile(r"(?i)\b(?:href|src|action|background|formaction)\s*=\s*([\"'])(.*?)\1")
SAFE_ATTR_VALUES = {"", "#"}


def sending_domain_of(address: str) -> str:
    return address.rpartition("@")[2].strip().lower()


def owned_link(link_domain: str, token: str) -> str:
    return f"https://{link_domain}/t/{token}"


def _host(url: str) -> str:
    candidate = url if "://" in url else f"http://{url}"
    try:
        return (urlsplit(candidate).hostname or "").lower()
    except ValueError:
        return ""


def find_links(*texts: str | None) -> list[str]:
    found: list[str] = []
    for text in texts:
        if not text:
            continue
        found += URL_RE.findall(text)
        for _, value in ATTR_RE.findall(text):
            value = html_lib.unescape(value).strip()
            if value in SAFE_ATTR_VALUES or value.lower().startswith("mailto:") or value.startswith("[") and value.endswith("]"):
                continue
            found.append(value)
    return found


def assert_inert(subject: str, text: str, html: str | None, *, link_mode: str, link_domain: str | None) -> None:
    links = find_links(subject, text, html)
    if link_mode == "owned_domain":
        allowed = (link_domain or "").lower()
        bad = [u for u in links if _host(u) != allowed]
    else:
        bad = links
    if bad:
        raise DetectorError(f"refusing to deliver: {len(bad)} link(s) not allowed by the link policy, e.g. {bad[0][:80]}")


def _rewrite_html(body_html: str, placeholder: str, url: str) -> str:
    escaped = html_lib.escape(url, quote=True)
    out = re.sub(r"""(?i)(\bhref\s*=\s*)(["'])""" + re.escape(placeholder) + r"\2", lambda m: f'{m.group(1)}"{escaped}"', body_html)
    return out.replace(placeholder, f'<a href="{escaped}">{escaped}</a>')


def compose_delivery(
    payload: EmailPayload,
    *,
    from_address: str,
    from_name: str | None,
    to_address: str,
    sending_domain: str,
    link_mode: str,
    link_domain: str | None,
    placeholder: str = "[LINK]",
) -> EmailMessage:
    text = payload.body_text or ""
    body_html = payload.body_html
    if link_mode == "owned_domain":
        if not link_domain:
            raise DetectorError("owned_domain link mode requires link_domain")
        url = owned_link(link_domain, payload.token)
        text = text.replace(placeholder, url)
        if body_html:
            body_html = _rewrite_html(body_html, placeholder, url)
    assert_inert(payload.subject or "", text, body_html, link_mode=link_mode, link_domain=link_domain)
    msg = EmailMessage()
    msg["Subject"] = payload.subject or ""
    msg["From"] = formataddr((from_name, from_address)) if from_name else from_address
    msg["To"] = to_address
    msg["Date"] = formatdate(localtime=False)
    msg["Message-ID"] = f"<{payload.token}@{sending_domain}>"
    msg.set_content(text)
    if body_html:
        msg.add_alternative(body_html, subtype="html")
    for part in msg.walk():
        if part.get_content_disposition() == "attachment":
            raise DetectorError("refusing to deliver a message with attachments")
    return msg
