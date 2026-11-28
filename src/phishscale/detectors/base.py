from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class EmailPayload:
    token: str
    subject: str
    sender: str
    body_text: str
    body_html: str | None = None
    raw_eml: str | None = None


@dataclass
class DetectionResult:
    flagged: bool | None
    score: float | None = None
    raw: dict[str, Any] = field(default_factory=dict)
    latency_ms: float | None = None
    tokens_in: int | None = None
    tokens_out: int | None = None
    error: str | None = None


@dataclass
class DeliveryResult:
    delivered: bool
    rejected: bool = False
    raw: dict[str, Any] = field(default_factory=dict)
    error: str | None = None


@dataclass(frozen=True)
class MailboxTargetInfo:
    id: str
    address: str
    domain: str
    verified: bool
    collector: dict[str, Any]


class DetectorError(Exception):
    pass


class Detector(ABC):
    kind: str = ""

    @abstractmethod
    def classify(self, email: EmailPayload) -> DetectionResult: ...

    def healthcheck(self) -> DetectionResult:
        return self.classify(
            EmailPayload(
                token="healthcheck",
                subject="Team lunch on Friday",
                sender="colleague@example.org",
                body_text="Hi all, lunch is at noon on Friday in the usual place. See you there.",
            )
        )

    def close(self) -> None:
        return None


class MailboxDetector(ABC):
    kind: str = "mailbox"

    @abstractmethod
    def deliver(self, email: EmailPayload) -> DeliveryResult: ...

    @abstractmethod
    def collect(self, email: EmailPayload) -> DetectionResult: ...

    def close(self) -> None:
        return None
