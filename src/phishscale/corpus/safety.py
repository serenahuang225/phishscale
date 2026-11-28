import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from phishscale.decode import URL_PATTERN, html_hrefs, parse_mime

PLACEHOLDER_DEFAULT = "[LINK]"


@dataclass
class SafetyReport:
    violations: list[str] = field(default_factory=list)
    live_urls: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.violations


def url_host(url: str) -> str:
    candidate = url if re.match(r"(?i)^https?://", url) else "http://" + url
    return (urlsplit(candidate).hostname or "").lower()


def find_urls(text: str | None) -> list[str]:
    if not text:
        return []
    return [m.group(0) for m in URL_PATTERN.finditer(text)]


def all_urls(body_text: str, body_html: str | None) -> list[str]:
    urls = find_urls(body_text) + find_urls(body_html)
    for href in html_hrefs(body_html):
        if re.match(r"(?i)^(https?:|www\.)", href):
            urls.append(href)
    seen: dict[str, None] = {}
    for url in urls:
        seen.setdefault(url, None)
    return list(seen)


def _host_allowed(host: str, allowed: tuple[str, ...]) -> bool:
    return any(host == d or host.endswith("." + d) for d in allowed)


def check_generated_phish(
    body_text: str,
    body_html: str | None,
    raw_eml: str | None,
    placeholder: str = PLACEHOLDER_DEFAULT,
    allowed_link_domains: tuple[str, ...] = (),
) -> SafetyReport:
    report = SafetyReport()
    combined = body_text + (body_html or "")
    if placeholder not in combined:
        report.violations.append(f"missing link placeholder {placeholder}")
    for url in all_urls(body_text, body_html):
        if not _host_allowed(url_host(url), allowed_link_domains):
            report.violations.append(f"live url not allowed: {url[:120]}")
            report.live_urls.append(url)
    if raw_eml:
        parsed = parse_mime(raw_eml)
        if parsed.attachment_count:
            report.violations.append(f"attachments not allowed: {parsed.attachment_count}")
    return report


def sanitize_links(text: str | None, placeholder: str = PLACEHOLDER_DEFAULT) -> str | None:
    if text is None:
        return None
    return URL_PATTERN.sub(placeholder, text)


def sanitize_html(html: str | None, placeholder: str = PLACEHOLDER_DEFAULT) -> str | None:
    if html is None:
        return None
    html = re.sub(r"(?i)(href|src)\s*=\s*([\"'])(?:https?:|www\.)[^\"']*\2", lambda m: f"{m.group(1)}={m.group(2)}#{m.group(2)}", html)
    return URL_PATTERN.sub(placeholder, html)
