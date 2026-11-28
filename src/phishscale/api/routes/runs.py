import json
from collections.abc import Iterator
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import BaseModel
from sqlalchemy import func, select

from phishscale import audit, controls
from phishscale.api.deps import DB, Admin, Viewer, get_or_404
from phishscale.engine.results import report_context, run_metrics, run_scorecard, usd_per_1k
from phishscale.engine.runs import (
    RunValidationError,
    approve_run,
    cancel_run,
    compare_runs,
    create_retest,
    create_run,
    retry_errors,
    run_progress,
)
from phishscale.metrics.types import MetricsOptions, MetricsReport, Scorecard
from phishscale.models import Detector, Email, ItemStatus, Run, RunItem, RunStatus
from phishscale.reports.render import render_report_html
from phishscale.schemas import (
    CompareOut,
    CostCurveOut,
    CostCurvePoint,
    ManifestOut,
    ManifestVerifyOut,
    Page,
    RetestCreate,
    RunCreate,
    RunItemOut,
    RunOut,
)

router = APIRouter(tags=["runs"])


class ScorecardOut(BaseModel):
    run: RunOut
    metrics: MetricsReport
    scorecard: Scorecard


class RetryOut(BaseModel):
    requeued: int


def _out(db: DB, run: Run) -> RunOut:
    return RunOut.model_validate(run).model_copy(update={"progress": run_progress(db, run.id)})


def _options(seed: int, prevalence: float | None, legit_emails_per_day: int | None, resamples: int) -> MetricsOptions:
    return MetricsOptions(prevalence=prevalence, legit_emails_per_day=legit_emails_per_day, resamples=resamples, seed=seed)


Prevalence = Annotated[float | None, Query(gt=0, lt=1)]
LegitPerDay = Annotated[int | None, Query(ge=1)]
Resamples = Annotated[int, Query(ge=0, le=10000)]


@router.post("/runs", response_model=RunOut, status_code=status.HTTP_201_CREATED)
def start_run(body: RunCreate, db: DB, principal: Admin) -> RunOut:
    try:
        run = create_run(db, body, principal)
    except RunValidationError as exc:
        db.rollback()
        raise HTTPException(422, str(exc))
    _audit_run(db, principal, "run.created", run)
    db.commit()
    return _out(db, run)


def _audit_run(db: DB, principal, action: str, run: Run, **details) -> None:
    audit.record(
        db, principal, action, target_type="run", target_id=run.id, org_id=run.org_id,
        label=run.label, status=run.status, detector_id=run.detector_id, corpus_hash=run.corpus_hash, **details,
    )


@router.post("/runs/{run_id}/approve", response_model=RunOut)
def approve(run_id: str, db: DB, principal: Admin) -> RunOut:
    run = get_or_404(db, Run, run_id)
    try:
        approve_run(db, run, principal)
    except RunValidationError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc))
    _audit_run(db, principal, "run.approved", run, created_by=run.created_by_name)
    db.commit()
    return _out(db, run)


@router.post("/runs/{run_id}/retest", response_model=RunOut, status_code=status.HTTP_201_CREATED)
def retest(run_id: str, body: RetestCreate, db: DB, principal: Admin) -> RunOut:
    original = get_or_404(db, Run, run_id)
    try:
        run = create_retest(db, original, body, principal)
    except RunValidationError as exc:
        db.rollback()
        raise HTTPException(422, str(exc))
    _audit_run(db, principal, "run.retest_created", run, retest_of=original.id)
    db.commit()
    return _out(db, run)


@router.get("/runs/{run_id}/compare", response_model=CompareOut)
def compare(run_id: str, db: DB, principal: Viewer, baseline: str | None = None, view: str | None = None) -> CompareOut:
    run = get_or_404(db, Run, run_id, principal)
    baseline_id = baseline or run.retest_of
    if not baseline_id:
        raise HTTPException(422, "this run is not a retest; pass ?baseline=<run id> to compare against another run")
    base = get_or_404(db, Run, baseline_id, principal)
    if base.corpus_id != run.corpus_id:
        raise HTTPException(422, "runs on different corpora cannot be compared email by email")
    try:
        return CompareOut(**compare_runs(db, base, run, view))
    except RunValidationError as exc:
        raise HTTPException(422, str(exc))


@router.get("/runs/{run_id}/manifest", response_model=ManifestOut)
def manifest(run_id: str, db: DB, principal: Viewer) -> ManifestOut:
    run = get_or_404(db, Run, run_id, principal)
    body = controls.build_manifest(db, run)
    return ManifestOut(manifest=body, signature=controls.sign(body))


@router.post("/manifests/verify", response_model=ManifestVerifyOut)
def verify_manifest(document: dict, _: Viewer) -> ManifestVerifyOut:
    valid, message = controls.verify(document)
    return ManifestVerifyOut(valid=valid, message=message)


@router.get("/runs", response_model=list[RunOut])
def list_runs(
    db: DB,
    principal: Viewer,
    org_id: str | None = None,
    detector_id: str | None = None,
    corpus_id: str | None = None,
    status_filter: Annotated[RunStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[RunOut]:
    query = select(Run).order_by(Run.created_at.desc()).limit(limit)
    if not principal.is_admin:
        query = query.where(Run.org_id == principal.org_id)
    elif org_id:
        query = query.where(Run.org_id == org_id)
    if detector_id:
        query = query.where(Run.detector_id == detector_id)
    if corpus_id:
        query = query.where(Run.corpus_id == corpus_id)
    if status_filter:
        query = query.where(Run.status == status_filter.value)
    return [_out(db, run) for run in db.scalars(query)]


@router.get("/runs/{run_id}", response_model=RunOut)
def get_run(run_id: str, db: DB, principal: Viewer) -> RunOut:
    return _out(db, get_or_404(db, Run, run_id, principal))


@router.post("/runs/{run_id}/cancel", response_model=RunOut)
def cancel(run_id: str, db: DB, principal: Admin) -> RunOut:
    run = get_or_404(db, Run, run_id)
    was = run.status
    cancel_run(db, run)
    if run.status != was:
        _audit_run(db, principal, "run.cancelled", run, previous_status=was)
    db.commit()
    return _out(db, run)


@router.post("/runs/{run_id}/retry-errors", response_model=RetryOut)
def retry(run_id: str, db: DB, principal: Admin) -> RetryOut:
    run = get_or_404(db, Run, run_id)
    if run.status == RunStatus.cancelled:
        raise HTTPException(status.HTTP_409_CONFLICT, "cancelled runs cannot be retried")
    count = retry_errors(db, run)
    if count:
        _audit_run(db, principal, "run.errors_retried", run, requeued=count)
    db.commit()
    return RetryOut(requeued=count)


@router.get("/runs/{run_id}/items", response_model=Page[RunItemOut])
def list_items(
    run_id: str,
    db: DB,
    _: Admin,
    item_status: Annotated[ItemStatus | None, Query(alias="status")] = None,
    flagged: bool | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
) -> Page[RunItemOut]:
    get_or_404(db, Run, run_id)
    query = select(RunItem, Email).join(Email, Email.id == RunItem.email_id).where(RunItem.run_id == run_id)
    if item_status:
        query = query.where(RunItem.status == item_status.value)
    if flagged is not None:
        query = query.where(RunItem.flagged.is_(flagged))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.execute(query.order_by(Email.external_id, RunItem.view).offset(offset).limit(limit)).all()
    items = [
        RunItemOut(
            id=item.id, email_id=email.id, external_id=email.external_id, label=email.label, view=item.view,
            status=item.status, attempts=item.attempts, flagged=item.flagged, score=item.score,
            latency_ms=item.latency_ms, tokens_in=item.tokens_in, tokens_out=item.tokens_out,
            error=item.error, raw_verdict=item.raw_verdict or {},
        )
        for item, email in rows
    ]
    return Page[RunItemOut](items=items, total=total, offset=offset, limit=limit)


@router.get("/runs/{run_id}/results.jsonl")
def export_results(run_id: str, db: DB, _: Admin) -> StreamingResponse:
    get_or_404(db, Run, run_id)
    query = (
        select(RunItem, Email)
        .join(Email, Email.id == RunItem.email_id)
        .where(RunItem.run_id == run_id)
        .order_by(Email.external_id, RunItem.view)
    )
    rows = list(db.execute(query).all())

    def lines() -> Iterator[str]:
        for item, email in rows:
            record: dict[str, Any] = {
                "run_id": run_id, "external_id": email.external_id, "view": item.view, "label": email.label,
                "source": email.source, "split": email.split, "lure_type": email.lure_type, "arm": email.arm,
                "round": email.round, "generator_model": email.generator_model, "generator_size_b": email.generator_size_b,
                "is_hard_negative": email.is_hard_negative, "valid": email.valid, "hidden_techniques": email.hidden_techniques,
                "status": item.status, "flagged": item.flagged, "score": item.score, "latency_ms": item.latency_ms,
                "tokens_in": item.tokens_in, "tokens_out": item.tokens_out, "error": item.error,
            }
            yield json.dumps(record) + "\n"

    return StreamingResponse(lines(), media_type="application/x-ndjson", headers={"Content-Disposition": f'attachment; filename="run-{run_id}.jsonl"'})


@router.get("/runs/{run_id}/metrics", response_model=MetricsReport)
def get_metrics(
    run_id: str, db: DB, principal: Viewer,
    prevalence: Prevalence = None, legit_emails_per_day: LegitPerDay = None, resamples: Resamples = 1000,
) -> MetricsReport:
    run = get_or_404(db, Run, run_id, principal)
    return run_metrics(db, run, _options(run.seed, prevalence, legit_emails_per_day, resamples))


@router.get("/runs/{run_id}/scorecard", response_model=ScorecardOut)
def get_scorecard(
    run_id: str, db: DB, principal: Viewer,
    prevalence: Prevalence = None, legit_emails_per_day: LegitPerDay = None, resamples: Resamples = 1000,
) -> ScorecardOut:
    run = get_or_404(db, Run, run_id, principal)
    report, card = run_scorecard(db, run, _options(run.seed, prevalence, legit_emails_per_day, resamples))
    return ScorecardOut(run=_out(db, run), metrics=report, scorecard=card)


@router.get("/runs/{run_id}/report", response_class=HTMLResponse)
def get_report(
    run_id: str, db: DB, principal: Viewer,
    prevalence: Prevalence = None, legit_emails_per_day: LegitPerDay = None, resamples: Resamples = 1000,
) -> HTMLResponse:
    run = get_or_404(db, Run, run_id, principal)
    report, card = run_scorecard(db, run, _options(run.seed, prevalence, legit_emails_per_day, resamples))
    return HTMLResponse(render_report_html(report_context(db, run, report, card)))


@router.get("/cost-curve", response_model=CostCurveOut)
def cost_curve(
    db: DB, principal: Viewer,
    run_ids: Annotated[list[str], Query(min_length=1, max_length=100)],
    view: str = "raw",
    resamples: Resamples = 1000,
) -> CostCurveOut:
    points: list[CostCurvePoint] = []
    for run_id in run_ids:
        run = get_or_404(db, Run, run_id, principal)
        detector = get_or_404(db, Detector, run.detector_id)
        report = run_metrics(db, run, MetricsOptions(seed=run.seed, resamples=resamples))
        block = report.views.get(view)
        if block is None:
            raise HTTPException(422, f"run {run_id} has no {view} view")
        usd, basis = usd_per_1k(db, run, detector, view)
        meta = detector.meta or {}
        points.append(
            CostCurvePoint(
                run_id=run.id, detector_id=detector.id, detector_name=detector.name,
                model_size_b=meta.get("model_size_b"), family=meta.get("family"), reasoning=meta.get("reasoning"),
                balanced_accuracy=block.balanced_accuracy.value,
                balanced_accuracy_ci=(block.balanced_accuracy.ci_low, block.balanced_accuracy.ci_high),
                ai_miss_rate=report.ai_phish_miss_rate.value if view == report.primary_view else None,
                false_positive_rate=block.false_positive_rate.value,
                tokens_per_email=report.cost_latency.tokens_per_email_mean,
                latency_ms_p50=report.cost_latency.latency_ms_p50,
                latency_ms_p95=report.cost_latency.latency_ms_p95,
                usd_per_1k_emails=usd, usd_per_1k_basis=basis,
            )
        )
    points.sort(key=lambda p: (p.model_size_b is None, p.model_size_b or 0.0, p.detector_name))
    return CostCurveOut(view=view, points=points)
