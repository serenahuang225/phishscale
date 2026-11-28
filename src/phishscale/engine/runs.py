import math
import random
import subprocess
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from phishscale import __version__
from phishscale.config import get_settings
from phishscale.controls import ControlError, check_egress, require_scope
from phishscale.models import (
    EXTERNAL_DETECTOR_KINDS,
    FINISHED_RUN_STATUSES,
    Label,
    Organization,
    Corpus,
    CorpusStatus,
    Detector,
    DetectorKind,
    Email,
    ItemStatus,
    MailboxTarget,
    Run,
    RunItem,
    RunStatus,
    Split,
    View,
    utcnow,
)
from phishscale.schemas import RetestCreate, RunCreate, RunFilters, RunProgress
from phishscale.security import SYSTEM, Principal


class RunValidationError(ValueError):
    pass


@lru_cache
def code_version() -> str:
    root = Path(__file__).resolve().parents[3]
    try:
        sha = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--short=12", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "-C", str(root), "status", "--porcelain", "--untracked-files=no"],
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        ).stdout.strip()
        return f"{__version__}+{sha}{'.dirty' if dirty else ''}"
    except (OSError, subprocess.SubprocessError):
        return __version__


def _select_emails(session: Session, corpus: Corpus, request: RunCreate) -> list[Email]:
    filters = request.filters
    query = select(Email).where(Email.corpus_id == corpus.id, Email.split.in_([s.value for s in request.splits]))
    if filters.labels:
        query = query.where(Email.label.in_([v.value for v in filters.labels]))
    if filters.sources:
        query = query.where(Email.source.in_([v.value for v in filters.sources]))
    if filters.lure_types:
        query = query.where(Email.lure_type.in_(filters.lure_types))
    if filters.arms:
        query = query.where(Email.arm.in_([v.value for v in filters.arms]))
    if filters.rounds:
        query = query.where(Email.round.in_(filters.rounds))
    if filters.exclude_judged_invalid:
        query = query.where((Email.valid.is_(None)) | (Email.valid.is_(True)))
    if filters.hard_negatives_only:
        query = query.where(Email.is_hard_negative.is_(True))
    emails = list(session.scalars(query.order_by(Email.external_id)))
    if request.sample_size is None or request.sample_size >= len(emails):
        return emails
    rng = random.Random(request.seed)
    by_label: dict[str, list[Email]] = defaultdict(list)
    for email in emails:
        by_label[email.label].append(email)
    chosen: list[Email] = []
    remaining = request.sample_size
    labels = sorted(by_label)
    for i, label in enumerate(labels):
        group = by_label[label]
        take = remaining if i == len(labels) - 1 else round(request.sample_size * len(group) / len(emails))
        take = max(0, min(take, len(group), remaining))
        chosen.extend(rng.sample(group, take))
        remaining -= take
    return sorted(chosen, key=lambda e: e.external_id)


def _validate_target(session: Session, detector: Detector, corpus: Corpus, splits: list[Split], views: list[str]) -> MailboxTarget | None:
    if corpus.status != CorpusStatus.frozen or not corpus.content_hash:
        raise RunValidationError("corpus must be frozen before it can be benchmarked")
    kind = DetectorKind(detector.kind)
    if kind in EXTERNAL_DETECTOR_KINDS and Split.heldout in splits:
        raise RunValidationError("the heldout split is never sent to external detectors")
    target = None
    if kind == DetectorKind.mailbox:
        if views != [View.raw.value]:
            raise RunValidationError("mailbox runs support only the raw view")
        target = session.get(MailboxTarget, detector.mailbox_target_id) if detector.mailbox_target_id else None
        if target is None or target.verified_at is None:
            raise RunValidationError("mailbox target must exist and have a verified domain")
    org = session.get(Organization, detector.org_id)
    try:
        if org is not None and kind == DetectorKind.endpoint:
            require_scope(org, _url_host(detector.config.get("url")), "endpoint")
        if org is not None and target is not None:
            require_scope(org, target.domain, "test mailbox")
        check_egress(detector.kind, detector.config, target.collector if target else None)
    except ControlError as exc:
        raise RunValidationError(str(exc)) from exc
    return target


def _url_host(url: object) -> str:
    from urllib.parse import urlsplit

    return (urlsplit(str(url or "")).hostname or "").lower()


def _budget_items(kind: DetectorKind, requested: int | None) -> int | None:
    if kind != DetectorKind.mailbox:
        return requested
    cap = get_settings().max_mailbox_deliveries_per_run
    if requested is not None and requested > cap:
        raise RunValidationError(f"mailbox runs are capped at {cap} deliveries (PHISHSCALE_MAX_MAILBOX_DELIVERIES_PER_RUN)")
    return requested or cap


def create_run(
    session: Session,
    request: RunCreate,
    principal: Principal = SYSTEM,
    *,
    emails: list[Email] | None = None,
    retest_of: str | None = None,
) -> Run:
    from phishscale.metrics.scoring import SCORING_VERSION

    detector = session.get(Detector, request.detector_id)
    if detector is None or detector.archived:
        raise RunValidationError("detector not found or archived")
    corpus = session.get(Corpus, request.corpus_id)
    if corpus is None:
        raise RunValidationError("corpus not found")
    kind = DetectorKind(detector.kind)
    views = [v.value for v in request.views]
    _validate_target(session, detector, corpus, list(request.splits), views)
    budget_items = _budget_items(kind, request.budget_items)
    if emails is None:
        emails = _select_emails(session, corpus, request)
    if not emails:
        raise RunValidationError("no emails match the requested splits and filters")
    approval_required = detector.kind in get_settings().approval_kinds()
    run = Run(
        org_id=detector.org_id,
        detector_id=detector.id,
        corpus_id=corpus.id,
        corpus_hash=corpus.content_hash,
        detector_config_hash=detector.config_hash,
        scoring_version=SCORING_VERSION,
        code_version=code_version(),
        splits=[s.value for s in request.splits],
        views=views,
        filters=request.filters.model_dump(mode="json"),
        sample_size=request.sample_size,
        seed=request.seed,
        concurrency=1 if kind == DetectorKind.mailbox else request.concurrency,
        status=RunStatus.awaiting_approval if approval_required else RunStatus.queued,
        label=request.label,
        created_by=principal.identity,
        created_by_name=principal.name,
        approval_required=approval_required,
        budget_usd=request.budget_usd,
        budget_items=budget_items,
        spent_usd=0.0,
        retest_of=retest_of,
    )
    session.add(run)
    session.flush()
    session.add_all(RunItem(run_id=run.id, email_id=email.id, view=view) for email in emails for view in views)
    session.flush()
    return run


def approve_run(session: Session, run: Run, principal: Principal) -> Run:
    if run.status != RunStatus.awaiting_approval:
        raise RunValidationError(f"run is {run.status}, not awaiting approval")
    if principal.identity == run.created_by:
        raise RunValidationError("a different person must approve this run; the creator cannot approve it")
    detector = session.get(Detector, run.detector_id)
    corpus = session.get(Corpus, run.corpus_id)
    if detector is None or corpus is None or detector.archived:
        raise RunValidationError("detector or corpus no longer available")
    if detector.config_hash != run.detector_config_hash:
        raise RunValidationError("detector config changed after the run was created")
    _validate_target(session, detector, corpus, [Split(s) for s in run.splits], run.views)
    run.status = RunStatus.queued
    run.approved_by = principal.identity
    run.approved_by_name = principal.name
    run.approved_at = utcnow()
    session.flush()
    return run


def create_retest(session: Session, original: Run, request: RetestCreate, principal: Principal) -> Run:
    detector_id = request.detector_id or original.detector_id
    detector = session.get(Detector, detector_id)
    if detector is None:
        raise RunValidationError("detector not found")
    if detector.org_id != original.org_id:
        raise RunValidationError("a retest must use a detector from the same organization")
    email_ids = list(dict.fromkeys(session.scalars(select(RunItem.email_id).where(RunItem.run_id == original.id))))
    emails = sorted(session.scalars(select(Email).where(Email.id.in_(email_ids))), key=lambda e: e.external_id)
    views = original.views
    if detector.kind == DetectorKind.mailbox:
        views = [View.raw.value]
    base = RunCreate(
        detector_id=detector_id,
        corpus_id=original.corpus_id,
        splits=[Split(s) for s in original.splits],
        views=[View(v) for v in views],
        filters=RunFilters.model_validate(original.filters or {}),
        sample_size=original.sample_size,
        seed=original.seed,
        concurrency=original.concurrency,
        label=request.label or f"Retest of {original.label or original.id[:8]}",
        budget_usd=request.budget_usd if request.budget_usd is not None else original.budget_usd,
        budget_items=request.budget_items if request.budget_items is not None else original.budget_items,
    )
    return create_run(session, base, principal, emails=emails, retest_of=original.id)


def _verdicts(session: Session, run_id: str, view: str) -> dict[str, tuple[bool, Email]]:
    rows = session.execute(
        select(RunItem.flagged, Email)
        .join(Email, Email.id == RunItem.email_id)
        .where(RunItem.run_id == run_id, RunItem.view == view, RunItem.status == ItemStatus.done, RunItem.flagged.is_not(None))
    ).all()
    return {email.id: (bool(flagged), email) for flagged, email in rows}


def _mcnemar(b: int, c: int) -> float | None:
    n = b + c
    if n == 0:
        return None
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / (2**n)
    return min(1.0, 2 * tail)


def compare_runs(session: Session, baseline: Run, run: Run, view: str | None = None, limit: int = 1000) -> dict:
    from phishscale.metrics.compute import make_proportion

    common = [v for v in ("raw", "decoded") if v in baseline.views and v in run.views]
    if not common:
        raise RunValidationError("the two runs share no view")
    view = view or common[0]
    if view not in common:
        raise RunValidationError(f"view {view} is not in both runs")
    before = _verdicts(session, baseline.id, view)
    after = _verdicts(session, run.id, view)
    matched_ids = sorted(set(before) & set(after), key=lambda i: before[i][1].external_id)
    phish = {"fixed": 0, "regressed": 0, "still_missed": 0, "still_caught": 0}
    benign = {"new_false_positive": 0, "fixed_false_positive": 0, "still_false_positive": 0, "still_clean": 0}
    changes = []
    counts = {"phish_before_missed": 0, "phish_after_missed": 0, "phish_n": 0, "benign_before_fp": 0, "benign_after_fp": 0, "benign_n": 0}
    for email_id in matched_ids:
        was, email = before[email_id]
        now = after[email_id][0]
        if email.label == Label.phish:
            counts["phish_n"] += 1
            counts["phish_before_missed"] += 0 if was else 1
            counts["phish_after_missed"] += 0 if now else 1
            change = {(True, True): "still_caught", (False, True): "fixed", (True, False): "regressed", (False, False): "still_missed"}[(was, now)]
            phish[change] += 1
        else:
            counts["benign_n"] += 1
            counts["benign_before_fp"] += 1 if was else 0
            counts["benign_after_fp"] += 1 if now else 0
            change = {(False, False): "still_clean", (False, True): "new_false_positive", (True, False): "fixed_false_positive", (True, True): "still_false_positive"}[(was, now)]
            benign[change] += 1
        if change in ("fixed", "regressed", "new_false_positive", "fixed_false_positive"):
            changes.append(
                {"email_id": email_id, "external_id": email.external_id, "label": email.label, "lure_type": email.lure_type, "change": change, "before": was, "after": now}
            )
    order = {"regressed": 0, "new_false_positive": 1, "fixed": 2, "fixed_false_positive": 3}
    changes.sort(key=lambda c: (order[c["change"]], c["external_id"]))

    def rate(k_before: int, k_after: int, n: int) -> dict:
        b = make_proportion(k_before, n).model_dump()
        a = make_proportion(k_after, n).model_dump()
        delta = None if not n else round((k_after - k_before) * 100.0 / n, 2)
        return {"before": b, "after": a, "delta_points": delta}

    p_value = _mcnemar(phish["fixed"], phish["regressed"])
    if not counts["phish_n"]:
        verdict = "No matched phishing emails to compare."
    elif p_value is not None and p_value < 0.05:
        better = phish["fixed"] > phish["regressed"]
        verdict = f"Detection {'improved' if better else 'got worse'} (McNemar p = {p_value:.3g})."
    else:
        verdict = "No statistically significant change in phishing detection." if p_value is not None else "Phishing verdicts did not change."
    return {
        "baseline_run_id": baseline.id,
        "run_id": run.id,
        "view": view,
        "matched": len(matched_ids),
        "unmatched": len(set(before) ^ set(after)),
        "phish": phish,
        "benign": benign,
        "miss_rate": rate(counts["phish_before_missed"], counts["phish_after_missed"], counts["phish_n"]),
        "false_positive_rate": rate(counts["benign_before_fp"], counts["benign_after_fp"], counts["benign_n"]),
        "mcnemar_p_value": p_value,
        "verdict": verdict,
        "changes": changes[:limit],
        "changes_truncated": len(changes) > limit,
    }


def run_progress(session: Session, run_id: str) -> RunProgress:
    rows = session.execute(
        select(RunItem.status, func.count()).where(RunItem.run_id == run_id).group_by(RunItem.status)
    ).all()
    by_status = {status: count for status, count in rows}
    total = sum(by_status.values())
    finished = by_status.get(ItemStatus.done, 0) + by_status.get(ItemStatus.error, 0) + by_status.get(ItemStatus.cancelled, 0)
    return RunProgress(total=total, by_status=by_status, fraction_done=(finished / total) if total else 0.0)


def cancel_run(session: Session, run: Run) -> Run:
    if run.status in FINISHED_RUN_STATUSES:
        return run
    session.execute(
        RunItem.__table__.update()
        .where(
            RunItem.run_id == run.id,
            RunItem.status.in_([ItemStatus.pending, ItemStatus.in_progress, ItemStatus.delivered]),
        )
        .values(status=ItemStatus.cancelled, updated_at=utcnow())
    )
    run.status = RunStatus.cancelled
    run.finished_at = utcnow()
    session.flush()
    return run


def retry_errors(session: Session, run: Run) -> int:
    result = session.execute(
        RunItem.__table__.update()
        .where(RunItem.run_id == run.id, RunItem.status == ItemStatus.error)
        .values(status=ItemStatus.pending, attempts=0, error=None, next_action_at=None, updated_at=utcnow())
    )
    if result.rowcount:
        run.status = RunStatus.running if run.started_at else RunStatus.queued
        run.finished_at = None
    session.flush()
    return result.rowcount or 0
