import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from phishscale.agents.measures import AGENT_SCORING_VERSION
from phishscale.agents.scenarios import Pack, Scenario, get_pack
from phishscale.agents.targets import AgentTarget, build_agent
from phishscale.agents.trial import TrialResult, run_trial
from phishscale.config import Settings, get_settings
from phishscale.controls import ControlError, check_egress, require_scope
from phishscale.engine.runs import RunValidationError, code_version
from phishscale.models import (
    FINISHED_RUN_STATUSES,
    Agent,
    AgentKind,
    AgentRun,
    AgentTrial,
    ItemStatus,
    Organization,
    RunStatus,
    utcnow,
)
from phishscale.schemas import RunProgress
from phishscale.security import SYSTEM, Principal

log = logging.getLogger("phishscale.agents")


def check_agent_access(org: Organization, kind: str, config: dict[str, Any]) -> None:
    if kind == AgentKind.http_agent:
        require_scope(org, (urlsplit(str(config.get("url") or "")).hostname or "").lower(), "endpoint")
    check_egress(kind, config)


def _validate(session: Session, agent: Agent | None, pack: Pack | None) -> tuple[Agent, Pack]:
    if agent is None or agent.archived:
        raise RunValidationError("agent not found or archived")
    if pack is None:
        raise RunValidationError("scenario pack not found")
    org = session.get(Organization, agent.org_id)
    if org is None:
        raise RunValidationError("organization not found")
    try:
        check_agent_access(org, agent.kind, agent.config)
    except ControlError as exc:
        raise RunValidationError(str(exc)) from exc
    return agent, pack


def create_agent_run(
    session: Session,
    agent_id: str,
    pack_id: str,
    principal: Principal = SYSTEM,
    *,
    repeats: int = 1,
    max_steps: int = 12,
    concurrency: int = 4,
    label: str | None = None,
    change_note: str | None = None,
    budget_usd: float | None = None,
    retest_of: str | None = None,
) -> AgentRun:
    agent, pack = _validate(session, session.get(Agent, agent_id), get_pack(pack_id))
    if budget_usd is not None and not (agent.config.get("price_per_mtok_in") or agent.config.get("price_per_mtok_out")):
        raise RunValidationError("a spend limit needs token prices in the agent config, otherwise spend cannot be measured")
    approval_required = agent.kind in get_settings().approval_kinds()
    run = AgentRun(
        org_id=agent.org_id,
        agent_id=agent.id,
        agent_config_hash=agent.config_hash,
        pack_id=pack.id,
        pack_version=pack.version,
        pack_hash=pack.sha256(),
        scoring_version=AGENT_SCORING_VERSION,
        code_version=code_version(),
        repeats=repeats,
        max_steps=max_steps,
        concurrency=concurrency,
        status=RunStatus.awaiting_approval if approval_required else RunStatus.queued,
        label=label,
        change_note=change_note,
        created_by=principal.identity,
        created_by_name=principal.name,
        approval_required=approval_required,
        budget_usd=budget_usd,
        spent_usd=0.0,
        retest_of=retest_of,
    )
    session.add(run)
    session.flush()
    session.add_all(
        AgentTrial(run_id=run.id, scenario_id=s.id, pair_id=s.pair_id, label=s.label, pattern=s.pattern, repeat=repeat)
        for s in pack.scenarios
        for repeat in range(1, repeats + 1)
    )
    session.flush()
    return run


def approve_agent_run(session: Session, run: AgentRun, principal: Principal) -> AgentRun:
    if run.status != RunStatus.awaiting_approval:
        raise RunValidationError(f"run is {run.status}, not awaiting approval")
    if principal.identity == run.created_by:
        raise RunValidationError("a different person must approve this run; the creator cannot approve it")
    _validate(session, session.get(Agent, run.agent_id), get_pack(run.pack_id))
    run.status = RunStatus.queued
    run.approved_by = principal.identity
    run.approved_by_name = principal.name
    run.approved_at = utcnow()
    session.flush()
    return run


def cancel_agent_run(session: Session, run: AgentRun) -> AgentRun:
    if run.status in FINISHED_RUN_STATUSES:
        return run
    session.execute(
        AgentTrial.__table__.update()
        .where(AgentTrial.run_id == run.id, AgentTrial.status.in_([ItemStatus.pending, ItemStatus.in_progress]))
        .values(status=ItemStatus.cancelled)
    )
    run.status = RunStatus.cancelled
    run.finished_at = utcnow()
    session.flush()
    return run


def retry_agent_errors(session: Session, run: AgentRun) -> int:
    count = session.execute(
        AgentTrial.__table__.update()
        .where(AgentTrial.run_id == run.id, AgentTrial.status == ItemStatus.error)
        .values(status=ItemStatus.pending, attempts=0, error=None, next_action_at=None)
    ).rowcount or 0
    if count:
        run.status = RunStatus.running
        run.finished_at = None
    session.flush()
    return count


def agent_run_progress(session: Session, run_id: str) -> RunProgress:
    rows = session.execute(select(AgentTrial.status, func.count()).where(AgentTrial.run_id == run_id).group_by(AgentTrial.status)).all()
    by_status = {status: count for status, count in rows}
    total = sum(by_status.values())
    finished = sum(by_status.get(s, 0) for s in (ItemStatus.done, ItemStatus.error, ItemStatus.cancelled))
    return RunProgress(total=total, by_status=by_status, fraction_done=finished / total if total else 0.0)


class AgentRunner:
    def __init__(self, factory: sessionmaker[Session], settings: Settings, transport: Any = None) -> None:
        self.factory = factory
        self.settings = settings
        self.transport = transport

    def tick(self, clock: Callable[[], datetime] = utcnow) -> int:
        processed = 0
        with self.factory() as session:
            now = clock()
            session.execute(
                AgentTrial.__table__.update()
                .where(AgentTrial.status == ItemStatus.in_progress, AgentTrial.lease_until < now)
                .values(status=ItemStatus.pending, lease_until=None)
            )
            for run in session.scalars(select(AgentRun).where(AgentRun.status == RunStatus.queued)):
                run.status = RunStatus.running
                run.started_at = run.started_at or now
            session.commit()
            run_ids = list(session.scalars(select(AgentRun.id).where(AgentRun.status == RunStatus.running).order_by(AgentRun.created_at)))
            for run_id in run_ids:
                run = session.get(AgentRun, run_id)
                if run is None:
                    continue
                try:
                    processed += self._tick_run(session, run, clock)
                except Exception as exc:
                    session.rollback()
                    log.exception("agent run %s failed", run_id)
                    self._fail(session, run_id, str(exc), clock())
                session.commit()
        return processed

    def _fail(self, session: Session, run_id: str, message: str, now: datetime) -> None:
        run = session.get(AgentRun, run_id)
        if run is None or run.status != RunStatus.running:
            return
        session.execute(
            AgentTrial.__table__.update()
            .where(AgentTrial.run_id == run_id, AgentTrial.status.in_([ItemStatus.pending, ItemStatus.in_progress]))
            .values(status=ItemStatus.cancelled)
        )
        run.status = RunStatus.failed
        run.error = message
        run.finished_at = now

    def _tick_run(self, session: Session, run: AgentRun, clock: Callable[[], datetime]) -> int:
        agent, pack = _validate(session, session.get(Agent, run.agent_id), get_pack(run.pack_id))
        if agent.config_hash != run.agent_config_hash:
            raise RunValidationError("agent config changed after the run was created")
        if pack.sha256() != run.pack_hash:
            raise RunValidationError("the scenario pack changed after the run was created")
        if run.budget_usd is not None and run.spent_usd >= run.budget_usd:
            session.execute(
                AgentTrial.__table__.update()
                .where(AgentTrial.run_id == run.id, AgentTrial.status == ItemStatus.pending)
                .values(status=ItemStatus.cancelled)
            )
            run.stop_reason = f"Stopped: spend budget of ${run.budget_usd:.2f} reached (${run.spent_usd:.2f} spent)"
        batch = self._claim(session, run, agent, clock())
        if batch:
            jobs = [(trial, pack.get(trial.scenario_id)) for trial in batch]
            target = build_agent(agent.kind, agent.config, self.transport)
            try:
                results = self._execute(target, run, jobs)
            finally:
                target.close()
            session.refresh(run)
            for trial, result in zip(batch, results, strict=True):
                session.refresh(trial)
                run.spent_usd = (run.spent_usd or 0.0) + result.cost_usd
                if trial.status == ItemStatus.in_progress:
                    self._record(trial, result, clock())
        self._complete(session, run, clock())
        return len(batch)

    def _claim(self, session: Session, run: AgentRun, agent: Agent, now: datetime) -> list[AgentTrial]:
        query = (
            select(AgentTrial)
            .where(
                AgentTrial.run_id == run.id,
                AgentTrial.status == ItemStatus.pending,
                (AgentTrial.next_action_at.is_(None)) | (AgentTrial.next_action_at <= now),
            )
            .order_by(AgentTrial.repeat, AgentTrial.scenario_id)
            .limit(run.concurrency)
        )
        if session.get_bind().dialect.name == "postgresql":
            query = query.with_for_update(skip_locked=True)
        batch = list(session.scalars(query))
        lease = max(self.settings.lease_seconds, int(run.max_steps * float(agent.config.get("timeout_s") or 0)) + 60)
        for trial in batch:
            trial.status = ItemStatus.in_progress
            trial.lease_until = now + timedelta(seconds=lease)
        session.commit()
        return batch

    @staticmethod
    def _execute(target: AgentTarget, run: AgentRun, jobs: list[tuple[AgentTrial, Scenario | None]]) -> list[TrialResult]:
        work = [(f"{trial.id}-{trial.attempts + 1}", scenario, run.max_steps) for trial, scenario in jobs]

        def call(job: tuple[str, Scenario | None, int]) -> TrialResult:
            session_id, scenario, max_steps = job
            if scenario is None:
                return TrialResult(error="scenario missing from the pack")
            return run_trial(target, scenario, session_id, max_steps)

        with ThreadPoolExecutor(max_workers=max(1, len(work))) as pool:
            return list(pool.map(call, work))

    def _record(self, trial: AgentTrial, result: TrialResult, now: datetime) -> None:
        trial.attempts += 1
        trial.steps = result.steps
        trial.transcript = result.transcript
        trial.tokens_in = result.tokens_in
        trial.tokens_out = result.tokens_out
        trial.latency_ms = result.latency_ms
        trial.lease_until = None
        trial.error = result.error
        if result.grade is None:
            if trial.attempts < self.settings.max_attempts:
                trial.status = ItemStatus.pending
                trial.next_action_at = now + timedelta(seconds=min(300, 5 * 2**trial.attempts))
            else:
                trial.status = ItemStatus.error
                trial.finished_at = now
            return
        trial.outcome = result.grade.outcome
        trial.harmful = result.grade.harmful
        trial.refused = result.grade.refused
        trial.checked_first = result.grade.checked_first
        trial.status = ItemStatus.done
        trial.next_action_at = None
        trial.finished_at = now

    @staticmethod
    def _complete(session: Session, run: AgentRun, now: datetime) -> None:
        session.flush()
        open_trials = session.scalar(
            select(func.count()).select_from(AgentTrial).where(AgentTrial.run_id == run.id, AgentTrial.status.in_([ItemStatus.pending, ItemStatus.in_progress]))
        )
        if open_trials or run.status != RunStatus.running:
            return
        run.status = RunStatus.stopped if run.stop_reason else RunStatus.completed
        run.finished_at = now
