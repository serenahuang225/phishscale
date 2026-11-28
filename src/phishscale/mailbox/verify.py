from typing import Any

import dns.exception
import dns.resolver


def verification_record_name(domain: str) -> str:
    return f"_phishscale.{domain.strip().rstrip('.').lower()}"


def expected_record(token: str) -> str:
    return f"phishscale-verification={token}"


def verify_domain_txt(domain: str, token: str, resolver: Any = None) -> bool:
    resolver = resolver or dns.resolver.Resolver()
    try:
        answer = resolver.resolve(verification_record_name(domain), "TXT")
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer, dns.resolver.NoNameservers, dns.exception.Timeout, dns.exception.DNSException):
        return False
    want = expected_record(token)
    for record in answer:
        strings = getattr(record, "strings", None)
        if strings is not None:
            value = b"".join(s if isinstance(s, bytes) else s.encode() for s in strings).decode("utf-8", errors="replace")
        else:
            value = str(record).strip('"')
        if value.strip() == want:
            return True
    return False
