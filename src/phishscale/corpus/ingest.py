import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from phishscale.corpus.safety import all_urls, check_generated_phish
from phishscale.decode import detect_hidden_techniques, parse_mime
from phishscale.models import Arm, Corpus, CorpusStatus, Email, Label, Source, Split


class EmailRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    external_id: str = Field(min_length=1, max_length=200)
    label: Label
    source: Source
    split: Split | None = None
    lure_type: str | None = Field(default=None, max_length=64)
    arm: Arm | None = None
    round: int | None = Field(default=None, ge=0, le=10)
    generator_model: str | None = None
    generator_size_b: float | None = Field(default=None, gt=0)
    generator_reasoning: bool | None = None
    is_hard_negative: bool = False
    valid: bool | None = None
    hidden_techniques: list[str] | None = None
    subject: str = ""
    sender: str = ""
    body_text: str = ""
    body_html: str | None = None
    raw_eml: str | None = None
    meta: dict[str, Any] = Field(default_factory=dict)

    @field_validator("lure_type")
    @classmethod
    def _normalize_lure(cls, value: str | None) -> str | None:
        return value.strip().lower().replace(" ", "_") if value else value

    @model_validator(mode="after")
    def _check(self) -> "EmailRecord":
        if self.raw_eml and not (self.body_text or self.body_html):
            parsed = parse_mime(self.raw_eml)
            self.subject = self.subject or parsed.subject
            self.sender = self.sender or parsed.sender
            self.body_text = parsed.body_text
            self.body_html = parsed.body_html
        if not (self.body_text or self.body_html):
            raise ValueError("email needs body_text, body_html or raw_eml")
        if self.is_hard_negative and self.label != Label.benign:
            raise ValueError("is_hard_negative only applies to benign emails")
        return self


@dataclass
class ImportResult:
    imported: int = 0
    duplicates: int = 0
    rejected: list[dict[str, Any]] = field(default_factory=list)


class CorpusFrozenError(Exception):
    pass


def content_hash(record: EmailRecord) -> str:
    canonical = json.dumps(
        [record.label.value, record.subject, record.sender, record.body_text, record.body_html, record.raw_eml],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def import_records(
    session: Session,
    corpus: Corpus,
    records: Iterable[dict[str, Any]],
    *,
    default_split: Split = Split.test,
    placeholder: str = "[LINK]",
    allowed_link_domains: tuple[str, ...] = (),
) -> ImportResult:
    if corpus.status == CorpusStatus.frozen:
        raise CorpusFrozenError(f"corpus {corpus.name}@{corpus.version} is frozen")
    result = ImportResult()
    existing = set(session.scalars(select(Email.external_id).where(Email.corpus_id == corpus.id)))
    for index, raw in enumerate(records):
        external_id = str(raw.get("external_id", f"#{index}")) if isinstance(raw, dict) else f"#{index}"
        try:
            record = EmailRecord.model_validate(raw)
        except ValidationError as exc:
            result.rejected.append({"external_id": external_id, "reasons": [e["msg"] for e in exc.errors()]})
            continue
        if record.external_id in existing:
            result.duplicates += 1
            continue
        live_urls = all_urls(record.body_text, record.body_html)
        if record.source == Source.generated and record.label == Label.phish:
            report = check_generated_phish(
                record.body_text, record.body_html, record.raw_eml, placeholder, allowed_link_domains
            )
            if not report.ok:
                result.rejected.append({"external_id": record.external_id, "reasons": report.violations})
                continue
            live_urls = []
        techniques = record.hidden_techniques
        if techniques is None:
            techniques = detect_hidden_techniques(record.body_text, record.body_html)
        session.add(
            Email(
                corpus_id=corpus.id,
                external_id=record.external_id,
                label=record.label.value,
                source=record.source.value,
                split=(record.split or default_split).value,
                lure_type=record.lure_type,
                arm=record.arm.value if record.arm else None,
                round=record.round,
                generator_model=record.generator_model,
                generator_size_b=record.generator_size_b,
                generator_reasoning=record.generator_reasoning,
                is_hard_negative=record.is_hard_negative,
                valid=record.valid,
                has_live_urls=bool(live_urls),
                hidden_techniques=sorted(set(techniques)),
                subject=record.subject,
                sender=record.sender,
                body_text=record.body_text,
                body_html=record.body_html,
                raw_eml=record.raw_eml,
                content_hash=content_hash(record),
                meta=record.meta,
            )
        )
        existing.add(record.external_id)
        result.imported += 1
    session.flush()
    return result


def corpus_fingerprint(session: Session, corpus_id: str) -> str:
    rows = session.execute(
        select(
            Email.external_id,
            Email.content_hash,
            Email.label,
            Email.source,
            Email.split,
            Email.lure_type,
            Email.arm,
            Email.round,
            Email.valid,
            Email.is_hard_negative,
        )
        .where(Email.corpus_id == corpus_id)
        .order_by(Email.external_id)
    ).all()
    digest = hashlib.sha256()
    for row in rows:
        digest.update(json.dumps(list(row), separators=(",", ":"), default=str).encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()


def freeze_corpus(session: Session, corpus: Corpus) -> Corpus:
    if corpus.status == CorpusStatus.frozen:
        return corpus
    corpus.content_hash = corpus_fingerprint(session, corpus.id)
    corpus.status = CorpusStatus.frozen
    corpus.frozen_at = datetime.now(UTC)
    session.flush()
    return corpus
