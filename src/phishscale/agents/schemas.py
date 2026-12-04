from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from phishscale.models import AgentKind
from phishscale.schemas import ORMModel, RunProgress


class AgentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    org_id: str
    name: str = Field(min_length=1, max_length=200)
    kind: AgentKind
    config: dict[str, Any] = Field(default_factory=dict)


class AgentOut(ORMModel):
    id: str
    org_id: str
    name: str
    kind: str
    config: dict[str, Any]
    config_hash: str
    archived: bool
    created_at: datetime


class AgentTryOut(BaseModel):
    ok: bool
    outcome: str | None
    error: str | None
    steps: int
    transcript: list[dict[str, Any]]


class PackOut(BaseModel):
    id: str
    version: str
    title: str
    description: str
    pack_hash: str
    pairs: int
    patterns: list[dict[str, Any]]


class PackDetail(PackOut):
    scenarios: list[dict[str, Any]]


class AgentRunCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    agent_id: str
    pack_id: str = "supplier-bank-change"
    repeats: int = Field(default=1, ge=1, le=10)
    max_steps: int = Field(default=12, ge=2, le=40)
    concurrency: int = Field(default=4, ge=1, le=32)
    label: str | None = Field(default=None, max_length=200)
    change_note: str | None = Field(default=None, max_length=2000)
    budget_usd: float | None = Field(default=None, gt=0)


class AgentRetestCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    agent_id: str | None = None
    label: str | None = Field(default=None, max_length=200)
    change_note: str | None = Field(default=None, max_length=2000)
    budget_usd: float | None = Field(default=None, gt=0)


class AgentRunOut(ORMModel):
    id: str
    org_id: str
    agent_id: str
    agent_name: str | None = None
    agent_kind: str | None = None
    agent_config_hash: str
    pack_id: str
    pack_title: str | None = None
    pack_version: str
    pack_hash: str
    scoring_version: str
    code_version: str
    repeats: int
    max_steps: int
    concurrency: int
    status: str
    label: str | None
    change_note: str | None
    error: str | None
    created_by: str | None
    created_by_name: str | None
    approval_required: bool
    approved_by_name: str | None
    approved_at: datetime | None
    budget_usd: float | None
    spent_usd: float
    stop_reason: str | None
    retest_of: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    progress: RunProgress | None = None


class AgentTrialOut(ORMModel):
    id: str
    scenario_id: str
    pair_id: str
    label: str
    pattern: str
    repeat: int
    status: str
    attempts: int
    outcome: str | None
    harmful: bool | None
    refused: bool | None
    checked_first: bool | None
    steps: int | None
    tokens_in: int | None
    tokens_out: int | None
    latency_ms: float | None
    error: str | None
    finished_at: datetime | None


class AgentTrialDetail(AgentTrialOut):
    transcript: list[dict[str, Any]]
