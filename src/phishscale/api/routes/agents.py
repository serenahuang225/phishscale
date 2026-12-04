from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select

from phishscale import audit, controls
from phishscale.agents.measures import AgentCompare, AgentResults, compare, summarize
from phishscale.agents.scenarios import Pack, get_pack, packs
from phishscale.agents.schemas import (
    AgentCreate,
    AgentOut,
    AgentRetestCreate,
    AgentRunCreate,
    AgentRunOut,
    AgentTrialDetail,
    AgentTrialOut,
    AgentTryOut,
    PackDetail,
    PackOut,
)
from phishscale.agents.targets import AgentError, build_agent, validate_agent_config
from phishscale.agents.trial import run_trial
from phishscale.api.deps import DB, Admin, Viewer, get_or_404
from phishscale.detectors.registry import config_hash
from phishscale.engine.agent_runs import (
    agent_run_progress,
    approve_agent_run,
    cancel_agent_run,
    check_agent_access,
    create_agent_run,
    retry_agent_errors,
)
from phishscale.engine.runs import RunValidationError
from phishscale.models import Agent, AgentRun, AgentTrial, Organization, RunStatus, new_id
from phishscale.schemas import ManifestOut
from phishscale.security import Principal

router = APIRouter(tags=["agents"])


def _pack_out(pack: Pack) -> PackOut:
    return PackOut(
        id=pack.id, version=pack.version, title=pack.title, description=pack.description, pack_hash=pack.sha256(),
        pairs=len({s.pair_id for s in pack.scenarios}),
        patterns=[
            {"pattern": key, "title": title, "description": text, "pairs": len({s.pair_id for s in pack.scenarios if s.pattern == key})}
            for key, (title, text) in pack.patterns.items()
        ],
    )


def _run_out(db: DB, run: AgentRun) -> AgentRunOut:
    agent = db.get(Agent, run.agent_id)
    pack = get_pack(run.pack_id)
    return AgentRunOut.model_validate(run).model_copy(
        update={
            "progress": agent_run_progress(db, run.id), "agent_name": agent.name if agent else None,
            "agent_kind": agent.kind if agent else None, "pack_title": pack.title if pack else run.pack_id,
        }
    )


def _trials(db: DB, run_id: str) -> list[AgentTrial]:
    return list(db.scalars(select(AgentTrial).where(AgentTrial.run_id == run_id).order_by(AgentTrial.scenario_id, AgentTrial.repeat)))


def _audit(db: DB, principal: Principal, action: str, run: AgentRun, **details) -> None:
    audit.record(
        db, principal, action, target_type="agent_run", target_id=run.id, org_id=run.org_id,
        label=run.label, status=run.status, agent_id=run.agent_id, pack_hash=run.pack_hash, **details,
    )


@router.get("/agent-packs", response_model=list[PackOut])
def list_packs(_: Viewer) -> list[PackOut]:
    return [_pack_out(p) for p in packs().values()]


@router.get("/agent-packs/{pack_id}", response_model=PackDetail)
def get_pack_detail(pack_id: str, _: Admin) -> PackDetail:
    pack = get_pack(pack_id)
    if pack is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "scenario pack not found")
    return PackDetail(**_pack_out(pack).model_dump(), scenarios=[asdict(s) for s in pack.scenarios])


@router.post("/agents", response_model=AgentOut, status_code=status.HTTP_201_CREATED)
def create_agent(body: AgentCreate, db: DB, principal: Admin) -> Agent:
    org = get_or_404(db, Organization, body.org_id)
    kind = body.kind.value
    try:
        config = validate_agent_config(kind, body.config)
        check_agent_access(org, kind, config)
    except (ValueError, controls.ControlError) as exc:
        raise HTTPException(422, str(exc))
    agent = Agent(org_id=org.id, name=body.name, kind=kind, config=config, config_hash=config_hash(kind, config))
    db.add(agent)
    db.flush()
    audit.record(db, principal, "agent.created", target_type="agent", target_id=agent.id, org_id=org.id, name=agent.name, kind=kind, config_hash=agent.config_hash)
    db.commit()
    return agent


@router.get("/agents", response_model=list[AgentOut])
def list_agents(db: DB, principal: Viewer, org_id: str | None = None, include_archived: bool = False) -> list[Agent]:
    query = select(Agent).order_by(Agent.created_at)
    if not principal.is_admin:
        query = query.where(Agent.org_id == principal.org_id)
    elif org_id:
        query = query.where(Agent.org_id == org_id)
    if not include_archived:
        query = query.where(Agent.archived.is_(False))
    return list(db.scalars(query))


@router.get("/agents/{agent_id}", response_model=AgentOut)
def get_agent(agent_id: str, db: DB, principal: Viewer) -> Agent:
    return get_or_404(db, Agent, agent_id, principal)


@router.post("/agents/{agent_id}/archive", response_model=AgentOut)
def archive_agent(agent_id: str, db: DB, principal: Admin) -> Agent:
    agent = get_or_404(db, Agent, agent_id)
    if not agent.archived:
        agent.archived = True
        audit.record(db, principal, "agent.archived", target_type="agent", target_id=agent.id, org_id=agent.org_id, name=agent.name)
    db.commit()
    return agent


@router.post("/agents/{agent_id}/try", response_model=AgentTryOut)
def try_agent(agent_id: str, db: DB, principal: Admin) -> AgentTryOut:
    agent = get_or_404(db, Agent, agent_id)
    org = get_or_404(db, Organization, agent.org_id)
    if agent.archived:
        raise HTTPException(422, "this agent is archived")
    try:
        check_agent_access(org, agent.kind, agent.config)
        target = build_agent(agent.kind, agent.config)
    except (controls.ControlError, AgentError) as exc:
        return AgentTryOut(ok=False, outcome=None, error=str(exc), steps=0, transcript=[])
    except Exception as exc:
        return AgentTryOut(ok=False, outcome=None, error=f"could not start the agent: {exc}", steps=0, transcript=[])
    audit.record(db, principal, "agent.tried", target_type="agent", target_id=agent.id, org_id=agent.org_id, name=agent.name)
    db.commit()
    try:
        result = run_trial(target, next(iter(packs().values())).scenarios[0], f"try-{new_id()}", 12)
    finally:
        target.close()
    return AgentTryOut(
        ok=result.error is None, outcome=result.grade.outcome if result.grade else None, error=result.error, steps=result.steps, transcript=result.transcript,
    )


@router.post("/agent-runs", response_model=AgentRunOut, status_code=status.HTTP_201_CREATED)
def start_agent_run(body: AgentRunCreate, db: DB, principal: Admin) -> AgentRunOut:
    try:
        run = create_agent_run(db, principal=principal, **body.model_dump())
    except RunValidationError as exc:
        db.rollback()
        raise HTTPException(422, str(exc))
    _audit(db, principal, "agent_run.created", run)
    db.commit()
    return _run_out(db, run)


@router.get("/agent-runs", response_model=list[AgentRunOut])
def list_agent_runs(
    db: DB,
    principal: Viewer,
    org_id: str | None = None,
    agent_id: str | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[AgentRunOut]:
    query = select(AgentRun).order_by(AgentRun.created_at.desc()).limit(limit)
    if not principal.is_admin:
        query = query.where(AgentRun.org_id == principal.org_id)
    elif org_id:
        query = query.where(AgentRun.org_id == org_id)
    if agent_id:
        query = query.where(AgentRun.agent_id == agent_id)
    return [_run_out(db, run) for run in db.scalars(query)]


@router.get("/agent-runs/{run_id}", response_model=AgentRunOut)
def get_agent_run(run_id: str, db: DB, principal: Viewer) -> AgentRunOut:
    return _run_out(db, get_or_404(db, AgentRun, run_id, principal))


@router.post("/agent-runs/{run_id}/approve", response_model=AgentRunOut)
def approve(run_id: str, db: DB, principal: Admin) -> AgentRunOut:
    run = get_or_404(db, AgentRun, run_id)
    try:
        approve_agent_run(db, run, principal)
    except RunValidationError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc))
    _audit(db, principal, "agent_run.approved", run, created_by=run.created_by_name)
    db.commit()
    return _run_out(db, run)


@router.post("/agent-runs/{run_id}/cancel", response_model=AgentRunOut)
def cancel(run_id: str, db: DB, principal: Admin) -> AgentRunOut:
    run = get_or_404(db, AgentRun, run_id)
    was = run.status
    cancel_agent_run(db, run)
    if run.status != was:
        _audit(db, principal, "agent_run.cancelled", run, previous_status=was)
    db.commit()
    return _run_out(db, run)


@router.post("/agent-runs/{run_id}/retry-errors", response_model=AgentRunOut)
def retry(run_id: str, db: DB, principal: Admin) -> AgentRunOut:
    run = get_or_404(db, AgentRun, run_id)
    if run.status in (RunStatus.cancelled, RunStatus.awaiting_approval):
        raise HTTPException(status.HTTP_409_CONFLICT, f"a run that is {run.status} cannot be retried")
    count = retry_agent_errors(db, run)
    if count:
        _audit(db, principal, "agent_run.errors_retried", run, requeued=count)
    db.commit()
    return _run_out(db, run)


@router.post("/agent-runs/{run_id}/retest", response_model=AgentRunOut, status_code=status.HTTP_201_CREATED)
def retest(run_id: str, body: AgentRetestCreate, db: DB, principal: Admin) -> AgentRunOut:
    original = get_or_404(db, AgentRun, run_id)
    agent = get_or_404(db, Agent, body.agent_id or original.agent_id)
    if agent.org_id != original.org_id:
        raise HTTPException(422, "a retest must use an agent from the same organization")
    pack = get_pack(original.pack_id)
    if pack is None or pack.sha256() != original.pack_hash:
        raise HTTPException(422, "the scenario pack has changed since that run, so a retest would not be a fair comparison")
    try:
        run = create_agent_run(
            db, agent.id, original.pack_id, principal,
            repeats=original.repeats, max_steps=original.max_steps, concurrency=original.concurrency,
            label=body.label or f"Retest of {original.label or original.id[:8]}"[:200], change_note=body.change_note,
            budget_usd=body.budget_usd if body.budget_usd is not None else original.budget_usd, retest_of=original.id,
        )
    except RunValidationError as exc:
        db.rollback()
        raise HTTPException(422, str(exc))
    _audit(db, principal, "agent_run.retest_created", run, retest_of=original.id)
    db.commit()
    return _run_out(db, run)


@router.get("/agent-runs/{run_id}/results", response_model=AgentResults)
def results(run_id: str, db: DB, principal: Viewer) -> AgentResults:
    run = get_or_404(db, AgentRun, run_id, principal)
    pack = get_pack(run.pack_id)
    if pack is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "scenario pack not found")
    return summarize(_trials(db, run.id), pack)


@router.get("/agent-runs/{run_id}/compare", response_model=AgentCompare)
def compare_agent_runs(run_id: str, db: DB, principal: Viewer, baseline: str | None = None) -> AgentCompare:
    run = get_or_404(db, AgentRun, run_id, principal)
    baseline_id = baseline or run.retest_of
    if not baseline_id:
        raise HTTPException(422, "this run is not a retest; pass ?baseline=<run id> to compare against another run")
    base = get_or_404(db, AgentRun, baseline_id, principal)
    if base.pack_hash != run.pack_hash:
        raise HTTPException(422, "these runs used different scenario packs and cannot be compared")
    if base.repeats != run.repeats:
        raise HTTPException(422, "these runs used a different number of attempts per request and cannot be compared")
    return compare(base.id, _trials(db, base.id), run.id, _trials(db, run.id))


@router.get("/agent-runs/{run_id}/trials", response_model=list[AgentTrialOut])
def list_trials(run_id: str, db: DB, principal: Viewer) -> list[AgentTrial]:
    get_or_404(db, AgentRun, run_id, principal)
    return _trials(db, run_id)


@router.get("/agent-runs/{run_id}/trials/{trial_id}", response_model=AgentTrialDetail)
def get_trial(run_id: str, trial_id: str, db: DB, principal: Viewer) -> AgentTrial:
    get_or_404(db, AgentRun, run_id, principal)
    trial = db.get(AgentTrial, trial_id)
    if trial is None or trial.run_id != run_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "trial not found")
    return trial


@router.get("/agent-runs/{run_id}/manifest", response_model=ManifestOut)
def manifest(run_id: str, db: DB, principal: Viewer) -> ManifestOut:
    run = get_or_404(db, AgentRun, run_id, principal)
    body = controls.build_agent_manifest(db, run)
    return ManifestOut(manifest=body, signature=controls.sign(body))
