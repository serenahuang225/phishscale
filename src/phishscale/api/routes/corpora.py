import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from phishscale import audit
from phishscale.api.deps import DB, Admin, Viewer, get_or_404
from phishscale.config import get_settings
from phishscale.corpus.importers import IMPORTERS
from phishscale.corpus.ingest import CorpusFrozenError, freeze_corpus, import_records
from phishscale.metrics.agreement import interrater, judge_agreement
from phishscale.models import Corpus, CorpusStatus, Email, HumanLabel, Label, RunItem, Source, Split
from phishscale.schemas import (
    AgreementOut,
    CorpusCreate,
    CorpusOut,
    CorpusStats,
    EmailDetail,
    EmailSummary,
    EmailViews,
    EmailViewText,
    HumanLabelsIn,
    HumanLabelsOut,
    ImportOut,
    ImportRequest,
    LabelingQueueOut,
    Page,
)
from phishscale.decode import decoded_view

router = APIRouter(prefix="/corpora", tags=["corpora"])


def _count(db: DB, corpus_id: str) -> int:
    return db.scalar(select(func.count()).select_from(Email).where(Email.corpus_id == corpus_id)) or 0


def _out(db: DB, corpus: Corpus) -> CorpusOut:
    return CorpusOut.model_validate(corpus).model_copy(update={"email_count": _count(db, corpus.id)})


def _draft(db: DB, corpus_id: str) -> Corpus:
    corpus = get_or_404(db, Corpus, corpus_id)
    if corpus.status == CorpusStatus.frozen:
        raise HTTPException(status.HTTP_409_CONFLICT, "corpus is frozen; create a new version instead")
    return corpus


@router.post("", response_model=CorpusOut, status_code=status.HTTP_201_CREATED)
def create_corpus(body: CorpusCreate, db: DB, principal: Admin) -> CorpusOut:
    corpus = Corpus(name=body.name, version=body.version, description=body.description, meta=body.meta)
    db.add(corpus)
    try:
        db.flush()
        audit.record(db, principal, "corpus.created", target_type="corpus", target_id=corpus.id, name=corpus.name, version=corpus.version)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "a corpus with this name and version already exists")
    return _out(db, corpus)


@router.get("", response_model=list[CorpusOut])
def list_corpora(db: DB, _: Viewer, status_filter: Annotated[CorpusStatus | None, Query(alias="status")] = None) -> list[CorpusOut]:
    query = select(Corpus).order_by(Corpus.name, Corpus.created_at)
    if status_filter:
        query = query.where(Corpus.status == status_filter.value)
    return [_out(db, c) for c in db.scalars(query)]


@router.get("/{corpus_id}", response_model=CorpusOut)
def get_corpus(corpus_id: str, db: DB, _: Viewer) -> CorpusOut:
    return _out(db, get_or_404(db, Corpus, corpus_id))


@router.delete("/{corpus_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_corpus(corpus_id: str, db: DB, principal: Admin) -> None:
    corpus = _draft(db, corpus_id)
    audit.record(db, principal, "corpus.deleted", target_type="corpus", target_id=corpus.id, name=corpus.name, version=corpus.version)
    db.delete(corpus)
    db.commit()


@router.get("/{corpus_id}/stats", response_model=CorpusStats)
def corpus_stats(corpus_id: str, db: DB, _: Viewer) -> CorpusStats:
    get_or_404(db, Corpus, corpus_id)
    rows = db.execute(
        select(
            Email.label, Email.source, Email.split, Email.lure_type, Email.arm, Email.round,
            Email.is_hard_negative, Email.valid, Email.has_live_urls, Email.hidden_techniques,
        ).where(Email.corpus_id == corpus_id)
    ).all()
    techniques: Counter[str] = Counter()
    arm_round: Counter[str] = Counter()
    for row in rows:
        techniques.update(row.hidden_techniques or [])
        if row.arm is not None:
            arm_round[f"{row.arm}:{row.round if row.round is not None else '-'}"] += 1
    return CorpusStats(
        total=len(rows),
        by_label=dict(Counter(r.label for r in rows)),
        by_source=dict(Counter(r.source for r in rows)),
        by_split=dict(Counter(r.split for r in rows)),
        by_lure_type=dict(Counter(r.lure_type or "none" for r in rows)),
        by_arm_round=dict(arm_round),
        hard_negatives=sum(1 for r in rows if r.is_hard_negative),
        with_hidden_techniques=dict(techniques),
        judged_invalid=sum(1 for r in rows if r.valid is False),
        with_live_urls=sum(1 for r in rows if r.has_live_urls),
    )


@router.post("/{corpus_id}/emails", response_model=ImportOut)
def import_emails(corpus_id: str, body: ImportRequest, db: DB, principal: Admin) -> ImportOut:
    corpus = _draft(db, corpus_id)
    try:
        result = import_records(
            db, corpus, body.records,
            default_split=body.default_split,
            placeholder=get_settings().link_placeholder,
            allowed_link_domains=tuple(d.lower() for d in body.allowed_link_domains),
        )
    except CorpusFrozenError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc))
    audit.record(db, principal, "corpus.imported", target_type="corpus", target_id=corpus.id, imported=result.imported, duplicates=result.duplicates, rejected=len(result.rejected))
    db.commit()
    return ImportOut(imported=result.imported, duplicates=result.duplicates, rejected=result.rejected[:500], email_count=_count(db, corpus.id))


@router.post("/{corpus_id}/emails/upload", response_model=ImportOut)
def upload_emails(
    corpus_id: str,
    db: DB,
    principal: Admin,
    file: Annotated[UploadFile, File()],
    format: Annotated[str, Form()] = "jsonl",
    default_split: Annotated[Split, Form()] = Split.test,
) -> ImportOut:
    corpus = _draft(db, corpus_id)
    importer = IMPORTERS.get(format)
    if importer is None:
        raise HTTPException(422, f"unknown format; choose one of {sorted(IMPORTERS)}")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "upload"
        with path.open("wb") as handle:
            while chunk := file.file.read(1 << 20):
                handle.write(chunk)
        try:
            result = import_records(db, corpus, importer(path), default_split=default_split, placeholder=get_settings().link_placeholder)
        except (ValueError, KeyError, UnicodeDecodeError) as exc:
            db.rollback()
            raise HTTPException(422, f"could not parse upload as {format}: {exc}")
    audit.record(db, principal, "corpus.imported", target_type="corpus", target_id=corpus.id, format=format, filename=file.filename, imported=result.imported, duplicates=result.duplicates, rejected=len(result.rejected))
    db.commit()
    return ImportOut(imported=result.imported, duplicates=result.duplicates, rejected=result.rejected[:500], email_count=_count(db, corpus.id))


@router.get("/{corpus_id}/emails", response_model=Page[EmailSummary])
def list_emails(
    corpus_id: str,
    db: DB,
    _: Admin,
    label: Label | None = None,
    source: Source | None = None,
    split: Split | None = None,
    lure_type: str | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
) -> Page[EmailSummary]:
    get_or_404(db, Corpus, corpus_id)
    query = select(Email).where(Email.corpus_id == corpus_id)
    if label:
        query = query.where(Email.label == label.value)
    if source:
        query = query.where(Email.source == source.value)
    if split:
        query = query.where(Email.split == split.value)
    if lure_type:
        query = query.where(Email.lure_type == lure_type)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = db.scalars(query.order_by(Email.external_id).offset(offset).limit(limit))
    return Page[EmailSummary](items=[EmailSummary.model_validate(e) for e in items], total=total, offset=offset, limit=limit)


@router.get("/{corpus_id}/emails/{email_id}", response_model=EmailDetail)
def get_email(corpus_id: str, email_id: str, db: DB, _: Admin) -> Email:
    email = get_or_404(db, Email, email_id)
    if email.corpus_id != corpus_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "email not found")
    return email


@router.get("/{corpus_id}/emails/{email_id}/views", response_model=EmailViews)
def get_email_views(corpus_id: str, email_id: str, db: DB, _: Admin) -> EmailViews:
    email = get_email(corpus_id, email_id, db, _)
    subject, text = decoded_view(email.subject, email.body_text, email.body_html)
    return EmailViews(
        raw=EmailViewText(subject=email.subject, text=email.body_text, html=email.body_html),
        decoded=EmailViewText(subject=subject, text=text),
        hidden_techniques=email.hidden_techniques or [],
    )


@router.get("/{corpus_id}/labeling-queue", response_model=LabelingQueueOut)
def labeling_queue(
    corpus_id: str,
    db: DB,
    _: Admin,
    labeler: Annotated[str, Query(min_length=1, max_length=100)],
    label: Label | None = None,
    source: Source | None = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> LabelingQueueOut:
    get_or_404(db, Corpus, corpus_id)
    done = select(HumanLabel.email_id).where(HumanLabel.labeler == labeler)
    base = select(Email).where(Email.corpus_id == corpus_id)
    if label:
        base = base.where(Email.label == label.value)
    if source:
        base = base.where(Email.source == source.value)
    labeled = db.scalar(select(func.count()).select_from(base.where(Email.id.in_(done)).subquery())) or 0
    pending = base.where(Email.id.not_in(done))
    remaining = db.scalar(select(func.count()).select_from(pending.subquery())) or 0
    items = list(db.scalars(pending.order_by(Email.external_id).limit(limit)))
    return LabelingQueueOut(items=[EmailDetail.model_validate(e) for e in items], labeled=labeled, remaining=remaining)


@router.post("/{corpus_id}/freeze", response_model=CorpusOut)
def freeze(corpus_id: str, db: DB, principal: Admin) -> CorpusOut:
    corpus = get_or_404(db, Corpus, corpus_id)
    if _count(db, corpus.id) == 0:
        raise HTTPException(status.HTTP_409_CONFLICT, "cannot freeze an empty corpus")
    was_frozen = corpus.status == CorpusStatus.frozen
    freeze_corpus(db, corpus)
    if not was_frozen:
        audit.record(db, principal, "corpus.frozen", target_type="corpus", target_id=corpus.id, content_hash=corpus.content_hash, emails=_count(db, corpus.id))
    db.commit()
    return _out(db, corpus)


@router.post("/{corpus_id}/human-labels", response_model=HumanLabelsOut)
def upsert_human_labels(corpus_id: str, body: HumanLabelsIn, db: DB, principal: Admin) -> HumanLabelsOut:
    get_or_404(db, Corpus, corpus_id)
    wanted = {label.external_id for label in body.labels}
    ids = dict(db.execute(select(Email.external_id, Email.id).where(Email.corpus_id == corpus_id, Email.external_id.in_(wanted))).all())
    unknown = sorted(wanted - ids.keys())
    upserted = 0
    for label in body.labels:
        email_id = ids.get(label.external_id)
        if email_id is None:
            continue
        row = db.scalar(select(HumanLabel).where(HumanLabel.email_id == email_id, HumanLabel.labeler == label.labeler))
        if row is None:
            row = HumanLabel(email_id=email_id, labeler=label.labeler)
            db.add(row)
        row.is_valid, row.is_phish, row.note = label.is_valid, label.is_phish, label.note
        upserted += 1
    if upserted:
        audit.record(db, principal, "corpus.labels_saved", target_type="corpus", target_id=corpus_id, count=upserted, labelers=sorted({l.labeler for l in body.labels}))
    db.commit()
    return HumanLabelsOut(upserted=upserted, unknown_external_ids=unknown[:500])


@router.get("/{corpus_id}/agreement", response_model=AgreementOut)
def agreement(corpus_id: str, db: DB, _: Admin) -> AgreementOut:
    get_or_404(db, Corpus, corpus_id)
    rows = db.execute(
        select(HumanLabel.email_id, HumanLabel.labeler, HumanLabel.is_valid, HumanLabel.is_phish, Email.valid)
        .join(Email, Email.id == HumanLabel.email_id)
        .where(Email.corpus_id == corpus_id)
    ).all()
    validity: dict[str, dict[str, bool]] = defaultdict(dict)
    phish: dict[str, dict[str, bool]] = defaultdict(dict)
    judge: dict[str, bool] = {}
    for row in rows:
        if row.is_valid is not None:
            validity[row.email_id][row.labeler] = row.is_valid
        if row.is_phish is not None:
            phish[row.email_id][row.labeler] = row.is_phish
        if row.valid is not None:
            judge[row.email_id] = row.valid
    pairs: list[tuple[bool, bool]] = []
    for email_id, by_labeler in validity.items():
        if email_id in judge and by_labeler:
            votes = list(by_labeler.values())
            majority = sum(votes) * 2 >= len(votes)
            pairs.append((judge[email_id], majority))
    return AgreementOut(
        judge_validity=judge_agreement(pairs),
        interrater_validity=interrater(dict(validity)),
        interrater_phish=interrater(dict(phish)),
    )


@router.get("/{corpus_id}/usage", response_model=dict[str, int])
def corpus_usage(corpus_id: str, db: DB, _: Admin) -> dict[str, int]:
    get_or_404(db, Corpus, corpus_id)
    count = db.scalar(
        select(func.count(func.distinct(RunItem.run_id))).join(Email, Email.id == RunItem.email_id).where(Email.corpus_id == corpus_id)
    )
    return {"runs": count or 0}
