import base64
import binascii
import re
from dataclasses import dataclass
from email import policy
from email.parser import Parser
from urllib.parse import parse_qsl, urlsplit

from bs4 import BeautifulSoup, Comment

INVISIBLE_CHARS = re.compile(
    "[­͏؜ᅟᅠ឴឵᠎​-‏‪-‮⁠-⁤⁦-⁯ㅤ﻿ﾠ]"
    "|[\U000e0000-\U000e007f]"
)
TAG_CHARS = re.compile("[\U000e0000-\U000e007f]")
URL_PATTERN = re.compile(r"(?i)\b(?:https?://|www\.)[^\s<>\"'\)\]]+")
B64_VALUE = re.compile(r"^[A-Za-z0-9+/_-]{12,}={0,2}$")
ZERO_SIZE = re.compile(r"font-size\s*:\s*0(?:\.0+)?\s*(?:px|pt|em|rem|%)?\s*(?:;|$|!)")
HIDDEN_RULES = [
    re.compile(r"display\s*:\s*none"),
    re.compile(r"visibility\s*:\s*hidden"),
    re.compile(r"opacity\s*:\s*0(?:\.0+)?\s*(?:;|$|!)"),
    re.compile(r"max-height\s*:\s*0(?:px)?\s*(?:;|$|!)"),
    re.compile(r"(?<![-\w])(?:width|height)\s*:\s*0(?:px)?\s*(?:;|$|!)"),
    ZERO_SIZE,
]
COLOR_RULE = re.compile(r"(?<![-\w])color\s*:\s*([^;!]+)")
BACKGROUND_RULE = re.compile(r"background(?:-color)?\s*:\s*([^;!]+)")


@dataclass(frozen=True)
class ParsedMime:
    subject: str
    sender: str
    body_text: str
    body_html: str | None
    attachment_count: int


def parse_mime(raw_eml: str) -> ParsedMime:
    message = Parser(policy=policy.default).parsestr(raw_eml)
    text_part = message.get_body(preferencelist=("plain",))
    html_part = message.get_body(preferencelist=("html",))
    body_text = text_part.get_content() if text_part is not None else ""
    body_html = html_part.get_content() if html_part is not None else None
    attachments = sum(1 for _ in message.iter_attachments())
    return ParsedMime(
        subject=str(message.get("Subject", "") or ""),
        sender=str(message.get("From", "") or ""),
        body_text=body_text,
        body_html=body_html,
        attachment_count=attachments,
    )


def _normalize_color(value: str) -> str:
    return re.sub(r"\s+", "", value.strip().lower())


def _style_hides(style: str) -> bool:
    lowered = style.lower()
    if any(rule.search(lowered) for rule in HIDDEN_RULES):
        return True
    color = COLOR_RULE.search(lowered)
    background = BACKGROUND_RULE.search(lowered)
    return bool(color and background and _normalize_color(color.group(1)) == _normalize_color(background.group(1)))


def _hidden_elements(soup: BeautifulSoup) -> list:
    hidden = []
    for element in soup.find_all(True):
        if element.name in {"script", "style", "head", "title", "meta", "template"}:
            hidden.append(element)
            continue
        if element.has_attr("hidden"):
            hidden.append(element)
            continue
        style = element.get("style")
        if isinstance(style, str) and _style_hides(style):
            hidden.append(element)
    return hidden


def visible_text_from_html(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for comment in soup.find_all(string=lambda s: isinstance(s, Comment)):
        comment.extract()
    for element in _hidden_elements(soup):
        if element.parent is not None:
            element.decompose()
    text = soup.get_text(separator=" ")
    return re.sub(r"[ \t\r\f\v]+", " ", re.sub(r"\n\s*\n+", "\n", text)).strip()


def has_hidden_html(html: str | None) -> bool:
    if not html:
        return False
    soup = BeautifulSoup(html, "html.parser")
    for element in _hidden_elements(soup):
        if element.name in {"script", "style", "head", "title", "meta", "template"}:
            continue
        if element.get_text(strip=True):
            return True
    return False


def strip_invisible_unicode(text: str) -> str:
    return INVISIBLE_CHARS.sub("", text)


def has_invisible_unicode(text: str) -> bool:
    return bool(INVISIBLE_CHARS.search(text))


def _try_b64(value: str) -> str | None:
    if not B64_VALUE.match(value):
        return None
    padded = value + "=" * (-len(value) % 4)
    for decoder in (base64.b64decode, base64.urlsafe_b64decode):
        try:
            decoded = decoder(padded)
        except (binascii.Error, ValueError):
            continue
        try:
            text = decoded.decode("utf-8")
        except UnicodeDecodeError:
            continue
        if text and all(ch.isprintable() for ch in text):
            return text
    return None


def decoded_link_values(text: str) -> list[str]:
    values: list[str] = []
    for match in URL_PATTERN.finditer(text):
        url = match.group(0)
        if not url.lower().startswith("http"):
            url = "http://" + url
        parts = urlsplit(url)
        for _, value in parse_qsl(parts.query, keep_blank_values=False):
            decoded = _try_b64(value)
            if decoded:
                values.append(decoded)
        fragment = _try_b64(parts.fragment) if parts.fragment else None
        if fragment:
            values.append(fragment)
    return values


def html_hrefs(html: str | None) -> list[str]:
    if not html:
        return []
    soup = BeautifulSoup(html, "html.parser")
    return [str(a.get("href")) for a in soup.find_all("a") if a.get("href")]


def detect_hidden_techniques(body_text: str, body_html: str | None) -> list[str]:
    found: list[str] = []
    if has_hidden_html(body_html):
        found.append("hidden_html")
    if has_invisible_unicode(body_text) or (body_html is not None and has_invisible_unicode(body_html)):
        found.append("invisible_unicode")
    link_text = " ".join([body_text, *html_hrefs(body_html)])
    if decoded_link_values(link_text):
        found.append("base64_link")
    return found


def decoded_view(subject: str, body_text: str, body_html: str | None) -> tuple[str, str]:
    visible = visible_text_from_html(body_html) if body_html else body_text
    visible = strip_invisible_unicode(visible)
    link_text = " ".join([body_text, *html_hrefs(body_html)])
    extras = decoded_link_values(link_text)
    if extras:
        visible = visible + "\n\n[decoded link parameters] " + " | ".join(extras)
    return strip_invisible_unicode(subject), visible
