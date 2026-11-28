from typing import Any

import httpx

from phishscale.detectors.base import DeliveryResult, DetectionResult, DetectorError, EmailPayload, MailboxDetector, MailboxTargetInfo
from phishscale.detectors.configs import MailboxConfig, parse_config
from phishscale.mailbox.collectors import Collector, build_collector
from phishscale.mailbox.compose import compose_delivery, sending_domain_of
from phishscale.mailbox.sender import SmtpSender


class SmtpMailboxDetector(MailboxDetector):
    kind = "mailbox"

    def __init__(
        self,
        config: dict[str, Any],
        target: MailboxTargetInfo,
        transport: httpx.BaseTransport | None = None,
        placeholder: str = "[LINK]",
        sender: SmtpSender | None = None,
        collector: Collector | None = None,
    ) -> None:
        if not target.verified:
            raise DetectorError("mailbox target domain is not verified")
        cfg = parse_config("mailbox", config)
        assert isinstance(cfg, MailboxConfig)
        self.config = cfg
        self.target = target
        self.placeholder = placeholder
        self.sending_domain = sending_domain_of(cfg.from_address)
        if not self.sending_domain:
            raise DetectorError("from_address has no domain")
        self.sender = sender or SmtpSender(cfg)
        self.collector = collector or build_collector(target.collector, transport=transport, default_mailbox=target.address)

    @property
    def min_interval_seconds(self) -> float:
        return self.sender.min_interval_seconds

    def message_id(self, token: str) -> str:
        return f"<{token}@{self.sending_domain}>"

    def deliver(self, email: EmailPayload) -> DeliveryResult:
        try:
            msg = compose_delivery(
                email,
                from_address=self.config.from_address,
                from_name=self.config.from_name,
                to_address=self.target.address,
                sending_domain=self.sending_domain,
                link_mode=self.config.link_mode,
                link_domain=self.config.link_domain,
                placeholder=self.placeholder,
            )
        except DetectorError as exc:
            return DeliveryResult(delivered=False, error=str(exc), raw={"status": "policy_refused"})
        return self.sender.send(msg)

    def collect(self, email: EmailPayload) -> DetectionResult:
        return self.collector.find(self.message_id(email.token))

    def close(self) -> None:
        self.collector.close()
