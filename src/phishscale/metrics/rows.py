from dataclasses import dataclass


@dataclass(frozen=True)
class ResultRow:
    email_id: str
    view: str
    label: str
    source: str
    lure_type: str | None
    arm: str | None
    round: int | None
    is_hard_negative: bool
    valid: bool | None
    hidden_techniques: tuple[str, ...]
    flagged: bool | None
    score: float | None
    latency_ms: float | None
    tokens_in: int | None
    tokens_out: int | None
