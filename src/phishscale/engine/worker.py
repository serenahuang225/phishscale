import logging
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from phishscale.config import Settings, get_settings
from phishscale.detectors.base import (
    DetectionResult,
    Detector,
    DetectorError,
    EmailPayload,
    MailboxDetector,
    MailboxTargetInfo,
)
from phishscale.controls import ControlError, check_egress, payload_sha256, require_scope
from phishscale.engine.agent_runs import AgentRunner
from phishscale.engine.payloads import build_payload
from phishscale.models import (
    Detector as DetectorRow,
)
from phishscale.models import (
    DetectorKind,
    Email,
    ItemStatus,
    MailboxTarget,
    Organization,
    Run,
    RunItem,
    RunStatus,
    utcnow,
)

log = logging.getLogger("phishscale.worker")

DetectorFactory = Callable[..., Detector | MailboxDetector]
NOT_FOUND_COLLECT_LIMIT = 3


def _default_factory(kind: str, config: dict[str, Any], **kwargs: Any) -> Detector | MailboxDetector:
    from phishscale.detectors.registry import build_detector

    return build_detector(kind, config, **kwargs)


def _aware(value: datetime | None) -> datetime | None:
    if value is None or value.tzinfo is not None:
        return value
    return value.replace(tzinfo=utcnow().tzinfo)


def _not_found(result: DetectionResult) -> bool:
    return result.flagged is None and result.error is None and result.raw.get("status") == "not_found"


class Worker:
    def __init__(
        self,
        factory: sessionmaker[Session],
        settings: Settings | None = None,
        detector_factory: DetectorFactory | None = None,
        clock: Callable[[], datetime] = utcnow,
        transport: Any = None,
    ) -> None:
        self.factory = factory
        self.settings = settings or get_settings()
        self.detector_factory = detector_factory or _default_factory
        self.clock = clock
        self.transport = transport
        self._detectors: dict[str, Detector | MailboxDetector] = {}
        self._pools: dict[str, ThreadPoolExecutor] = {}
        self.agents = AgentRunner(factory, self.settings, transport)

    def run_forever(self, stop: threading.Event | None = None) -> None:
        stop = stop or threading.Event()
        log.info("worker started")
        while not stop.is_set():
            try:
                processed = self.tick()
            except Exception:
                log.exception("worker tick failed")
                processed = 0
            if processed == 0:
                stop.wait(self.settings.worker_poll_seconds)
        self.close()

    def close(self) -> None:
        for run_id in list(self._detectors):
            self._release(run_id)

    def tick(self) -> int:
        processed = 0
        with self.factory() as session:
            self._recover_leases(session)
            self._activate_queued(session)
            session.commit()
            runs = list(session.scalars(select(Run).where(Run.status == RunStatus.running).order_by(Run.created_at)))
            for run in runs:
                try:
                    processed += self._tick_run(session, run)
                except DetectorError as exc:
                    session.rollback()
                    self._fail_run(session, run.id, str(exc))
                session.commit()
            active = {run.id for run in runs}
            for run_id in list(self._detectors):
                if run_id not in active:
                    self._release(run_id)
        return processed + self.agents.tick(self.clock)

    def _recover_leases(self, session: Session) -> None:
        now = self.clock()
        session.execute(
            RunItem.__table__.update()
            .where(RunItem.status == ItemStatus.in_progress, RunItem.lease_until < now)
            .values(status=ItemStatus.pending, lease_until=None, updated_at=now)
        )

    def _activate_queued(self, session: Session) -> None:
        for run in session.scalars(select(Run).where(Run.status == RunStatus.queued)):
            run.status = RunStatus.running
            run.started_at = run.started_at or self.clock()

    def _fail_run(self, session: Session, run_id: str, message: str) -> None:
        run = session.get(Run, run_id)
        if run is None:
            return
        run.status = RunStatus.failed
        run.error = message
        run.finished_at = self.clock()
        self._release(run_id)
        log.error("run %s failed: %s", run_id, message)

    def _release(self, run_id: str) -> None:
        detector = self._detectors.pop(run_id, None)
        if detector is not None:
            try:
                detector.close()
            except Exception:
                log.exception("closing detector for run %s failed", run_id)
        pool = self._pools.pop(run_id, None)
        if pool is not None:
            pool.shutdown(wait=False)

    def _detector_for(self, session: Session, run: Run) -> tuple[DetectorRow, Detector | MailboxDetector]:
        row = session.get(DetectorRow, run.detector_id)
        if row is None:
            raise DetectorError("detector row missing")
        if row.config_hash != run.detector_config_hash:
            raise DetectorError("detector config changed after the run was created")
        target_row = session.get(MailboxTarget, row.mailbox_target_id) if row.mailbox_target_id else None
        try:
            check_egress(row.kind, row.config, target_row.collector if target_row else None)
        except ControlError as exc:
            raise DetectorError(str(exc)) from exc
        if run.id not in self._detectors:
            kwargs: dict[str, Any] = {}
            if self.transport is not None:
                kwargs["transport"] = self.transport
            if row.kind == DetectorKind.mailbox:
                target = session.get(MailboxTarget, row.mailbox_target_id) if row.mailbox_target_id else None
                if target is None:
                    raise DetectorError("mailbox target missing")
                kwargs["mailbox_target"] = MailboxTargetInfo(
                    id=target.id,
                    address=target.address,
                    domain=target.domain,
                    verified=target.verified_at is not None,
                    collector=target.collector,
                )
            self._detectors[run.id] = self.detector_factory(row.kind, row.config, **kwargs)
        return row, self._detectors[run.id]

    def _tick_run(self, session: Session, run: Run) -> int:
        row, detector = self._detector_for(session, run)
        if isinstance(detector, MailboxDetector):
            processed = self._tick_mailbox(session, run, row, detector)
        else:
            processed = self._tick_sync(session, run, row, detector)
        self._maybe_complete(session, run, row)
        return processed

    def _payload(self, item: RunItem, email: Email, row: DetectorRow) -> EmailPayload:
        payload = build_payload(email, item.view, item.token, row.kind, row.config, self.settings.link_placeholder)
        if item.sent_at is None:
            item.payload_sha256 = payload_sha256(payload)
            item.sent_at = self.clock()
        return payload

    def _stop(self, session: Session, run: Run, reason: str) -> None:
        if run.stop_reason:
            return
        run.stop_reason = reason
        session.execute(
            RunItem.__table__.update()
            .where(RunItem.run_id == run.id, RunItem.status == ItemStatus.pending)
            .values(status=ItemStatus.cancelled, updated_at=self.clock())
        )
        log.warning("run %s stopped: %s", run.id, reason)

    def _items_left(self, session: Session, run: Run) -> int | None:
        if run.budget_usd is not None and (run.spent_usd or 0.0) >= run.budget_usd:
            self._stop(session, run, f"Stopped: spend budget of ${run.budget_usd:.2f} reached (${run.spent_usd or 0.0:.2f} spent)")
            return 0
        if run.budget_items is None:
            return None
        used = session.scalar(
            select(func.count())
            .select_from(RunItem)
            .where(RunItem.run_id == run.id, RunItem.status.not_in([ItemStatus.pending, ItemStatus.cancelled]))
        ) or 0
        left = run.budget_items - used
        if left <= 0:
            pending = session.scalar(
                select(func.count()).select_from(RunItem).where(RunItem.run_id == run.id, RunItem.status == ItemStatus.pending)
            )
            if pending:
                self._stop(session, run, f"Stopped: item budget of {run.budget_items} reached")
            return 0
        return left

    def _claim(self, session: Session, run: Run, limit: int, statuses: tuple[str, ...]) -> list[tuple[RunItem, Email]]:
        now = self.clock()
        query = (
            select(RunItem, Email)
            .join(Email, Email.id == RunItem.email_id)
            .where(
                RunItem.run_id == run.id,
                RunItem.status.in_(statuses),
                (RunItem.next_action_at.is_(None)) | (RunItem.next_action_at <= now),
            )
            .order_by(RunItem.next_action_at.is_(None).desc(), RunItem.next_action_at, Email.external_id, RunItem.view)
            .limit(limit)
        )
        if session.get_bind().dialect.name == "postgresql":
            query = query.with_for_update(skip_locked=True, of=RunItem)
        return list(session.execute(query).all())

    def _record(self, item: RunItem, result: DetectionResult, now: datetime) -> None:
        item.attempts += 1
        item.latency_ms = result.latency_ms
        item.tokens_in = result.tokens_in
        item.tokens_out = result.tokens_out
        item.raw_verdict = result.raw or {}
        item.lease_until = None
        cost = (result.raw or {}).get("cost_usd")
        if isinstance(cost, (int, float)) and item.run is not None:
            item.run.spent_usd = (item.run.spent_usd or 0.0) + float(cost)
        if result.flagged is None:
            item.error = result.error or "detector returned no verdict"
            if item.attempts < self.settings.max_attempts:
                item.status = ItemStatus.pending
                item.next_action_at = now + timedelta(seconds=min(300, 5 * 2 ** item.attempts))
            else:
                item.status = ItemStatus.error
                item.next_action_at = None
            return
        item.flagged = result.flagged
        item.score = result.score
        item.error = None
        item.status = ItemStatus.done
        item.next_action_at = None

    def _tick_sync(self, session: Session, run: Run, row: DetectorRow, detector: Detector) -> int:
        left = self._items_left(session, run)
        limit = max(1, run.concurrency) * 4
        if left is not None:
            limit = min(limit, left)
        if limit <= 0:
            return 0
        batch = self._claim(session, run, limit, (ItemStatus.pending,))
        if not batch:
            return 0
        now = self.clock()
        for item, _ in batch:
            item.status = ItemStatus.in_progress
            item.lease_until = now + timedelta(seconds=self.settings.lease_seconds)
        session.commit()
        payloads = [self._payload(item, email, row) for item, email in batch]
        pool = self._pools.get(run.id)
        if pool is None:
            pool = ThreadPoolExecutor(max_workers=max(1, run.concurrency), thread_name_prefix=f"run-{run.id[:6]}")
            self._pools[run.id] = pool
        results = list(pool.map(self._safe_classify(detector), payloads))
        finished = self.clock()
        for (item, _), result in zip(batch, results, strict=True):
            self._record(item, result, finished)
        return len(batch)

    @staticmethod
    def _safe_classify(detector: Detector) -> Callable[[EmailPayload], DetectionResult]:
        def call(payload: EmailPayload) -> DetectionResult:
            started = time.perf_counter()
            try:
                result = detector.classify(payload)
            except Exception as exc:
                return DetectionResult(flagged=None, error=f"{type(exc).__name__}: {exc}")
            if result.latency_ms is None:
                result.latency_ms = (time.perf_counter() - started) * 1000
            return result

        return call

    def _tick_mailbox(self, session: Session, run: Run, row: DetectorRow, detector: MailboxDetector) -> int:
        processed = self._mailbox_collect(session, run, row, detector)
        processed += self._mailbox_deliver(session, run, row, detector)
        return processed

    def _mailbox_deliver(self, session: Session, run: Run, row: DetectorRow, detector: MailboxDetector) -> int:
        now = self.clock()
        interval = 3600.0 / float(row.config.get("messages_per_hour", 300))
        last = _aware(session.scalar(select(func.max(RunItem.delivered_at)).where(RunItem.run_id == run.id)))
        if last is not None and (now - last).total_seconds() < interval:
            return 0
        org = session.get(Organization, run.org_id)
        target = session.get(MailboxTarget, row.mailbox_target_id) if row.mailbox_target_id else None
        if org is not None and target is not None:
            try:
                require_scope(org, target.domain, "test mailbox")
            except ControlError as exc:
                self._stop(session, run, f"Stopped: {exc}")
                return 0
        left = self._items_left(session, run)
        if left is not None and left <= 0:
            return 0
        batch = self._claim(session, run, 1, (ItemStatus.pending,))
        if not batch:
            return 0
        item, email = batch[0]
        item.attempts += 1
        try:
            delivery = detector.deliver(self._payload(item, email, row))
        except DetectorError as exc:
            item.status = ItemStatus.error
            item.error = f"compose refused: {exc}"
            return 1
        except Exception as exc:
            delivery = None
            item.error = f"{type(exc).__name__}: {exc}"
        if delivery is not None and (delivery.raw or {}).get("status") == "policy_refused":
            item.status = ItemStatus.error
            item.error = f"compose refused: {delivery.error}"
            item.raw_verdict = {"outcome": "policy_refused"}
            return 1
        item.delivered_at = now
        if delivery is not None and delivery.rejected:
            item.status = ItemStatus.done
            item.flagged = True
            item.raw_verdict = {"outcome": "rejected_at_smtp", **(delivery.raw or {})}
            item.recheck_done = True
        elif delivery is not None and delivery.delivered:
            item.status = ItemStatus.delivered
            item.error = None
            item.raw_verdict = {"delivery": delivery.raw or {}}
            item.next_action_at = now + timedelta(minutes=float(row.config.get("collect_after_minutes", 10)))
        else:
            item.error = item.error or (delivery.error if delivery else None) or "delivery failed"
            if item.attempts < self.settings.max_attempts:
                item.status = ItemStatus.pending
                item.next_action_at = now + timedelta(minutes=5 * item.attempts)
            else:
                item.status = ItemStatus.error
        return 1

    def _mailbox_collect(self, session: Session, run: Run, row: DetectorRow, detector: MailboxDetector) -> int:
        now = self.clock()
        collect_after = timedelta(minutes=float(row.config.get("collect_after_minutes", 10)))
        recheck_after = timedelta(hours=float(row.config.get("recheck_after_hours", 48)))
        first = self._claim(session, run, 20, (ItemStatus.delivered,))
        rechecks = [
            pair
            for pair in self._claim(session, run, 20, (ItemStatus.done,))
            if not pair[0].recheck_done and pair[0].next_action_at is not None
        ]
        for item, email in first:
            result = self._collect_one(detector, item, email, row)
            collects = int(item.raw_verdict.get("collect_attempts", 0)) + 1
            verdict = {**item.raw_verdict, "collect_attempts": collects}
            if result.error is not None:
                item.error = result.error
                item.next_action_at = now + collect_after
                item.raw_verdict = verdict
                continue
            if _not_found(result):
                if collects < NOT_FOUND_COLLECT_LIMIT:
                    item.next_action_at = now + collect_after
                    item.raw_verdict = verdict
                    continue
                item.flagged = True
                verdict["outcome"] = "not_in_mailbox"
            else:
                item.flagged = result.flagged
                item.score = result.score
                verdict["outcome"] = "junk" if result.flagged else "inbox"
            verdict["collector"] = result.raw
            item.raw_verdict = verdict
            item.status = ItemStatus.done
            item.collected_at = now
            item.error = None
            if recheck_after.total_seconds() <= 0 or item.flagged:
                item.recheck_done = True
                item.next_action_at = None
            else:
                item.next_action_at = _aware(item.delivered_at) + recheck_after
        for item, email in rechecks:
            result = self._collect_one(detector, item, email, row)
            if result.error is not None:
                item.next_action_at = now + collect_after
                continue
            verdict = dict(item.raw_verdict)
            if _not_found(result) or result.flagged:
                item.flagged = True
                verdict["post_delivery_action"] = "removed" if _not_found(result) else "moved_to_junk"
            verdict["recheck"] = result.raw
            item.raw_verdict = verdict
            item.recheck_done = True
            item.next_action_at = None
        return len(first) + len(rechecks)

    def _collect_one(self, detector: MailboxDetector, item: RunItem, email: Email, row: DetectorRow) -> DetectionResult:
        try:
            return detector.collect(self._payload(item, email, row))
        except Exception as exc:
            return DetectionResult(flagged=None, error=f"{type(exc).__name__}: {exc}")

    def _maybe_complete(self, session: Session, run: Run, row: DetectorRow) -> None:
        session.flush()
        open_items = session.scalar(
            select(func.count())
            .select_from(RunItem)
            .where(
                RunItem.run_id == run.id,
                RunItem.status.in_([ItemStatus.pending, ItemStatus.in_progress, ItemStatus.delivered]),
            )
        )
        if open_items:
            return
        if row.kind == DetectorKind.mailbox:
            waiting = session.scalar(
                select(func.count())
                .select_from(RunItem)
                .where(RunItem.run_id == run.id, RunItem.status == ItemStatus.done, RunItem.recheck_done.is_(False))
            )
            if waiting:
                return
        run.status = RunStatus.stopped if run.stop_reason else RunStatus.completed
        run.finished_at = self.clock()
        self._release(run.id)
        log.info("run %s %s", run.id, run.status)
