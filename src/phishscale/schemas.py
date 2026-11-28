from datetime import datetime
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from phishscale.models import Arm, DetectorKind, Label, OrgKind, Role, Source, Split, View

T = TypeVar("T")


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class OrgCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200)
    kind: OrgKind = OrgKind.enterprise


class OrgOut(ORMModel):
    id: str
    name: str
    kind: str
    scope_domains: list[str] = Field(default_factory=list)
    scope_expires_at: datetime | None = None
    scope_note: str | None = None
    scope_active: bool = False
    created_at: datetime


class ScopeUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    domains: list[str] = Field(default_factory=list, max_length=200)
    expires_at: datetime | None = None
    note: str | None = Field(default=None, max_length=2000)


class ApiKeyCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Role = Role.viewer
    label: str | None = Field(default=None, max_length=200)


class ApiKeyOut(ORMModel):
    id: str
    org_id: str
    prefix: str
    role: str
    label: str | None
    created_at: datetime
    revoked_at: datetime | None


class ApiKeyCreated(ApiKeyOut):
    key: str


class Me(BaseModel):
    role: str
    org_id: str | None
    key_id: str | None
    identity: str
    name: str


class AuditOut(ORMModel):
    id: str
    at: datetime
    actor: str
    actor_name: str | None
    org_id: str | None
    action: str
    target_type: str | None
    target_id: str | None
    details: dict[str, Any]


class CorpusCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200, pattern=r"^[A-Za-z0-9._-]+$")
    version: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._-]+$")
    description: str | None = None
    meta: dict[str, Any] = Field(default_factory=dict)


class CorpusOut(ORMModel):
    id: str
    name: str
    version: str
    description: str | None
    status: str
    content_hash: str | None
    meta: dict[str, Any]
    created_at: datetime
    frozen_at: datetime | None
    email_count: int = 0


class CorpusStats(BaseModel):
    total: int
    by_label: dict[str, int]
    by_source: dict[str, int]
    by_split: dict[str, int]
    by_lure_type: dict[str, int]
    by_arm_round: dict[str, int]
    hard_negatives: int
    with_hidden_techniques: dict[str, int]
    judged_invalid: int
    with_live_urls: int


class ImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    records: list[dict[str, Any]] = Field(min_length=1, max_length=50000)
    default_split: Split = Split.test
    allowed_link_domains: list[str] = Field(default_factory=list)


class ImportOut(BaseModel):
    imported: int
    duplicates: int
    rejected: list[dict[str, Any]]
    email_count: int


class EmailSummary(ORMModel):
    id: str
    external_id: str
    label: str
    source: str
    split: str
    lure_type: str | None
    arm: str | None
    round: int | None
    generator_model: str | None
    generator_size_b: float | None
    generator_reasoning: bool | None
    is_hard_negative: bool
    valid: bool | None
    has_live_urls: bool
    hidden_techniques: list[str]
    subject: str


class EmailDetail(EmailSummary):
    sender: str
    body_text: str
    body_html: str | None
    raw_eml: str | None
    content_hash: str
    meta: dict[str, Any]


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    offset: int
    limit: int


class EmailViewText(BaseModel):
    subject: str
    text: str
    html: str | None = None


class EmailViews(BaseModel):
    raw: EmailViewText
    decoded: EmailViewText
    hidden_techniques: list[str]


class LabelingQueueOut(BaseModel):
    items: list[EmailDetail]
    labeled: int
    remaining: int


class HumanLabelIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    external_id: str
    labeler: str = Field(min_length=1, max_length=100)
    is_valid: bool | None = None
    is_phish: bool | None = None
    note: str | None = None


class HumanLabelsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    labels: list[HumanLabelIn] = Field(min_length=1)


class HumanLabelsOut(BaseModel):
    upserted: int
    unknown_external_ids: list[str]


class AgreementOut(BaseModel):
    judge_validity: dict[str, Any]
    interrater_validity: dict[str, Any]
    interrater_phish: dict[str, Any]


class MailboxTargetCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    org_id: str
    address: EmailStr
    collector: dict[str, Any]


class DomainVerification(BaseModel):
    record_name: str
    record_type: str = "TXT"
    record_value: str


class MailboxTargetOut(ORMModel):
    id: str
    org_id: str
    address: str
    domain: str
    verified_at: datetime | None
    collector: dict[str, Any]
    created_at: datetime
    verification: DomainVerification | None = None


class DetectorCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    org_id: str
    name: str = Field(min_length=1, max_length=200)
    kind: DetectorKind
    config: dict[str, Any] = Field(default_factory=dict)
    mailbox_target_id: str | None = None
    meta: dict[str, Any] = Field(default_factory=dict)


class DetectorOut(ORMModel):
    id: str
    org_id: str
    name: str
    kind: str
    config: dict[str, Any]
    config_hash: str
    mailbox_target_id: str | None
    meta: dict[str, Any]
    archived: bool
    created_at: datetime


class HealthcheckOut(BaseModel):
    ok: bool
    flagged: bool | None
    score: float | None
    latency_ms: float | None
    error: str | None
    raw: dict[str, Any]


class RunFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    labels: list[Label] | None = None
    sources: list[Source] | None = None
    lure_types: list[str] | None = None
    arms: list[Arm] | None = None
    rounds: list[int] | None = None
    exclude_judged_invalid: bool = True
    hard_negatives_only: bool = False


class RunCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    detector_id: str
    corpus_id: str
    splits: list[Split] = Field(default_factory=lambda: [Split.test], min_length=1)
    views: list[View] = Field(default_factory=lambda: [View.raw, View.decoded], min_length=1)
    filters: RunFilters = Field(default_factory=RunFilters)
    sample_size: int | None = Field(default=None, ge=1)
    seed: int = 7
    concurrency: int = Field(default=8, ge=1, le=128)
    label: str | None = Field(default=None, max_length=200)
    budget_usd: float | None = Field(default=None, gt=0)
    budget_items: int | None = Field(default=None, ge=1)

    @field_validator("splits", "views")
    @classmethod
    def _dedupe(cls, value: list) -> list:
        return list(dict.fromkeys(value))


class RetestCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    detector_id: str | None = None
    label: str | None = Field(default=None, max_length=200)
    budget_usd: float | None = Field(default=None, gt=0)
    budget_items: int | None = Field(default=None, ge=1)


class RunProgress(BaseModel):
    total: int
    by_status: dict[str, int]
    fraction_done: float


class RunOut(ORMModel):
    id: str
    org_id: str
    detector_id: str
    corpus_id: str
    corpus_hash: str
    detector_config_hash: str
    scoring_version: str
    code_version: str
    splits: list[str]
    views: list[str]
    filters: dict[str, Any]
    sample_size: int | None
    seed: int
    concurrency: int
    status: str
    label: str | None
    error: str | None
    created_by: str | None = None
    created_by_name: str | None = None
    approval_required: bool = False
    approved_by_name: str | None = None
    approved_at: datetime | None = None
    budget_usd: float | None = None
    budget_items: int | None = None
    spent_usd: float = 0.0
    stop_reason: str | None = None
    retest_of: str | None = None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    progress: RunProgress | None = None


class RunItemOut(BaseModel):
    id: str
    email_id: str
    external_id: str
    label: str
    view: str
    status: str
    attempts: int
    flagged: bool | None
    score: float | None
    latency_ms: float | None
    tokens_in: int | None
    tokens_out: int | None
    error: str | None
    raw_verdict: dict[str, Any]


class CostCurvePoint(BaseModel):
    run_id: str
    detector_id: str
    detector_name: str
    model_size_b: float | None
    family: str | None
    reasoning: bool | None
    balanced_accuracy: float | None
    balanced_accuracy_ci: tuple[float | None, float | None]
    ai_miss_rate: float | None
    false_positive_rate: float | None
    tokens_per_email: float | None
    latency_ms_p50: float | None
    latency_ms_p95: float | None
    usd_per_1k_emails: float | None
    usd_per_1k_basis: str | None


class CostCurveOut(BaseModel):
    view: str
    points: list[CostCurvePoint]


class CompareRate(BaseModel):
    before: dict[str, Any]
    after: dict[str, Any]
    delta_points: float | None


class CompareChange(BaseModel):
    email_id: str
    external_id: str
    label: str
    lure_type: str | None
    change: str
    before: bool
    after: bool


class CompareOut(BaseModel):
    baseline_run_id: str
    run_id: str
    view: str
    matched: int
    unmatched: int
    phish: dict[str, int]
    benign: dict[str, int]
    miss_rate: CompareRate
    false_positive_rate: CompareRate
    mcnemar_p_value: float | None
    verdict: str
    changes: list[CompareChange]
    changes_truncated: bool


class ManifestOut(BaseModel):
    manifest: dict[str, Any]
    signature: dict[str, Any] | None


class ManifestVerifyOut(BaseModel):
    valid: bool
    message: str
