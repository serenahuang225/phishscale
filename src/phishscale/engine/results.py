from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from phishscale.metrics.compute import compute_metrics
from phishscale.metrics.rows import ResultRow
from phishscale.metrics.scoring import score_run
from phishscale.metrics.types import MetricsOptions, MetricsReport, Scorecard
from phishscale.models import Corpus, Detector, Email, ItemStatus, Organization, Run, RunItem


def load_rows(session: Session, run_id: str) -> list[ResultRow]:
    query = (
        select(RunItem, Email)
        .join(Email, Email.id == RunItem.email_id)
        .where(RunItem.run_id == run_id, RunItem.status.in_([ItemStatus.done, ItemStatus.error]))
        .order_by(Email.external_id, RunItem.view)
    )
    rows: list[ResultRow] = []
    for item, email in session.execute(query).all():
        rows.append(
            ResultRow(
                email_id=email.id,
                view=item.view,
                label=email.label,
                source=email.source,
                lure_type=email.lure_type,
                arm=email.arm,
                round=email.round,
                is_hard_negative=email.is_hard_negative,
                valid=email.valid,
                hidden_techniques=tuple(email.hidden_techniques or ()),
                flagged=item.flagged if item.status == ItemStatus.done else None,
                score=item.score,
                latency_ms=item.latency_ms,
                tokens_in=item.tokens_in,
                tokens_out=item.tokens_out,
            )
        )
    return rows


def run_metrics(session: Session, run: Run, options: MetricsOptions | None = None) -> MetricsReport:
    return compute_metrics(load_rows(session, run.id), options or MetricsOptions(seed=run.seed))


def run_scorecard(session: Session, run: Run, options: MetricsOptions | None = None) -> tuple[MetricsReport, Scorecard]:
    report = run_metrics(session, run, options)
    return report, score_run(report)


def report_context(session: Session, run: Run, report: MetricsReport, card: Scorecard) -> dict[str, Any]:
    org = session.get(Organization, run.org_id)
    detector = session.get(Detector, run.detector_id)
    corpus = session.get(Corpus, run.corpus_id)
    return {
        "org_name": org.name if org else None,
        "run": {
            "id": run.id,
            "label": run.label,
            "created_at": run.created_at.isoformat() if run.created_at else None,
            "finished_at": run.finished_at.isoformat() if run.finished_at else None,
            "detector_name": detector.name if detector else None,
            "detector_kind": detector.kind if detector else None,
            "corpus_name": corpus.name if corpus else None,
            "corpus_version": corpus.version if corpus else None,
            "corpus_hash": run.corpus_hash,
            "detector_config_hash": run.detector_config_hash,
            "scoring_version": run.scoring_version,
            "code_version": run.code_version,
            "splits": run.splits,
            "views": run.views,
        },
        "metrics": report.model_dump(mode="json"),
        "scorecard": card.model_dump(mode="json"),
    }


def usd_per_1k(session: Session, run: Run, detector: Detector, primary_view: str) -> tuple[float | None, str | None]:
    items = list(
        session.scalars(
            select(RunItem).where(RunItem.run_id == run.id, RunItem.view == primary_view, RunItem.status == ItemStatus.done)
        )
    )
    costs = [float(i.raw_verdict["cost_usd"]) for i in items if isinstance(i.raw_verdict, dict) and i.raw_verdict.get("cost_usd") is not None]
    if items and len(costs) == len(items):
        return 1000 * sum(costs) / len(costs), "token_price"
    hourly = detector.meta.get("gpu_usd_per_hour") if detector.meta else None
    if hourly and run.started_at and run.finished_at:
        total_items = session.query(RunItem).filter(RunItem.run_id == run.id, RunItem.status == ItemStatus.done).count()
        if total_items:
            gpus = float(detector.meta.get("gpus", 1))
            hours = (run.finished_at - run.started_at).total_seconds() / 3600
            return 1000 * float(hourly) * gpus * hours / total_items, "gpu_wall_clock"
    return None, None
