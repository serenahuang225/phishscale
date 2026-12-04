import type {
  Agent,
  AgentCompare,
  AgentKind,
  AgentPack,
  AgentResults,
  AgentRetestCreate,
  AgentRun,
  AgentRunCreate,
  AgentTrial,
  AgentTrialDetail,
  AgentTry,
} from "./agentTypes";
import { request } from "./client";
import type { Manifest } from "./types";

const run = (id: string, path = "") => `/v1/agent-runs/${encodeURIComponent(id)}${path}`;
const agent = (id: string, path = "") => `/v1/agents/${encodeURIComponent(id)}${path}`;

export const agentApi = {
  packs: () => request<AgentPack[]>("/v1/agent-packs"),
  agents: {
    list: () => request<Agent[]>("/v1/agents"),
    create: (body: { org_id: string; name: string; kind: AgentKind; config: Record<string, unknown> }) => request<Agent>("/v1/agents", { body }),
    archive: (id: string) => request<Agent>(agent(id, "/archive"), { method: "POST" }),
    tryOne: (id: string) => request<AgentTry>(agent(id, "/try"), { method: "POST" }),
  },
  runs: {
    list: () => request<AgentRun[]>("/v1/agent-runs"),
    get: (id: string) => request<AgentRun>(run(id)),
    create: (body: AgentRunCreate) => request<AgentRun>("/v1/agent-runs", { body }),
    approve: (id: string) => request<AgentRun>(run(id, "/approve"), { method: "POST" }),
    cancel: (id: string) => request<AgentRun>(run(id, "/cancel"), { method: "POST" }),
    retryErrors: (id: string) => request<AgentRun>(run(id, "/retry-errors"), { method: "POST" }),
    retest: (id: string, body: AgentRetestCreate) => request<AgentRun>(run(id, "/retest"), { body }),
    results: (id: string) => request<AgentResults>(run(id, "/results")),
    compare: (id: string) => request<AgentCompare>(run(id, "/compare")),
    trials: (id: string) => request<AgentTrial[]>(run(id, "/trials")),
    trial: (id: string, trialId: string) => request<AgentTrialDetail>(run(id, `/trials/${encodeURIComponent(trialId)}`)),
    manifest: (id: string) => request<Manifest>(run(id, "/manifest")),
  },
};
