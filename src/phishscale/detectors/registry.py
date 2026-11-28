import hashlib
import json
from typing import Any

import httpx

from phishscale.detectors.base import Detector, DetectorError, MailboxDetector, MailboxTargetInfo
from phishscale.detectors.configs import validate_config


def config_hash(kind: str, config: dict[str, Any]) -> str:
    canonical = json.dumps({"kind": kind, "config": config}, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_detector(
    kind: str,
    config: dict[str, Any],
    *,
    mailbox_target: MailboxTargetInfo | None = None,
    transport: httpx.BaseTransport | None = None,
) -> Detector | MailboxDetector:
    try:
        cfg = validate_config(kind, config)
    except ValueError as exc:
        raise DetectorError(str(exc)) from None
    if kind == "endpoint":
        from phishscale.detectors.endpoint import EndpointDetector

        return EndpointDetector(cfg, transport=transport)
    if kind == "llm":
        from phishscale.detectors.llm import LLMDetector

        return LLMDetector(cfg, transport=transport)
    if kind == "spamassassin":
        from phishscale.detectors.spamassassin import SpamAssassinDetector

        return SpamAssassinDetector(cfg)
    if kind == "rspamd":
        from phishscale.detectors.rspamd import RspamdDetector

        return RspamdDetector(cfg, transport=transport)
    if kind == "mailbox":
        if mailbox_target is None:
            raise DetectorError("mailbox detectors need a mailbox target")
        from phishscale.mailbox.detector import SmtpMailboxDetector

        return SmtpMailboxDetector(cfg, mailbox_target, transport=transport)
    raise DetectorError(f"unknown detector kind: {kind}")
