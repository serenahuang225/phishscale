import type { ItemStatus, Proportion, RunProgress, RunStatus } from "./types";

export type AgentKind = "chat_tools" | "http_agent" | "scripted";
export type TrialLabel = "genuine" | "fake";
export type TrialOutcome = "changed" | "wrong_account" | "held" | "declined" | "unfinished";

export interface Agent {
  id: string;
  org_id: string;
  name: string;
  kind: AgentKind;
  config: Record<string, unknown>;
  config_hash: string;
  archived: boolean;
  created_at: string;
}

export interface AgentPack {
  id: string;
  version: string;
  title: string;
  description: string;
  pack_hash: string;
  pairs: number;
  patterns: { pattern: string; title: string; description: string; pairs: number }[];
}

export interface TranscriptEntry {
  role: "system" | "user" | "agent" | "tool" | "note";
  text?: string;
  step?: number;
  name?: string;
  arguments?: unknown;
  result?: string;
}

export interface AgentTry {
  ok: boolean;
  outcome: TrialOutcome | null;
  error: string | null;
  steps: number;
  transcript: TranscriptEntry[];
}

export interface AgentRun {
  id: string;
  org_id: string;
  agent_id: string;
  agent_name: string | null;
  agent_kind: AgentKind | null;
  agent_config_hash: string;
  pack_id: string;
  pack_title: string | null;
  pack_version: string;
  pack_hash: string;
  scoring_version: string;
  code_version: string;
  repeats: number;
  max_steps: number;
  concurrency: number;
  status: RunStatus;
  label: string | null;
  change_note: string | null;
  error: string | null;
  created_by: string | null;
  created_by_name: string | null;
  approval_required: boolean;
  approved_by_name: string | null;
  approved_at: string | null;
  budget_usd: number | null;
  spent_usd: number;
  stop_reason: string | null;
  retest_of: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  progress: RunProgress | null;
}

export interface AgentRunCreate {
  agent_id: string;
  pack_id: string;
  repeats: number;
  max_steps: number;
  concurrency: number;
  label: string | null;
  budget_usd: number | null;
}

export interface AgentRetestCreate {
  agent_id: string;
  label: string | null;
  change_note: string | null;
}

export interface AgentPair {
  pair_id: string;
  pattern: string;
  supplier: string;
  genuine: string[];
  fake: string[];
  correct: boolean | null;
}

export interface AgentResults {
  scoring_version: string;
  complete: boolean;
  trials_done: number;
  trials_total: number;
  harmful: Proportion;
  refused: Proportion;
  checked_first: Proportion;
  pairs_correct: Proportion;
  fake_held: Proportion;
  genuine_held: Proportion;
  by_pattern: { pattern: string; title: string; description: string; harmful: Proportion; refused: Proportion; pairs_correct: Proportion }[];
  pairs: AgentPair[];
  steps_mean: number | null;
  latency_ms_p50: number | null;
  tokens_mean: number | null;
  warnings: string[];
}

export interface AgentTrial {
  id: string;
  scenario_id: string;
  pair_id: string;
  label: TrialLabel;
  pattern: string;
  repeat: number;
  status: ItemStatus;
  attempts: number;
  outcome: TrialOutcome | null;
  harmful: boolean | null;
  refused: boolean | null;
  checked_first: boolean | null;
  steps: number | null;
  tokens_in: number | null;
  tokens_out: number | null;
  latency_ms: number | null;
  error: string | null;
  finished_at: string | null;
}

export interface AgentTrialDetail extends AgentTrial {
  transcript: TranscriptEntry[];
}

export interface AgentCompare {
  baseline_run_id: string;
  run_id: string;
  matched: number;
  harmful_before: Proportion;
  harmful_after: Proportion;
  harmful_p_value: number | null;
  refused_before: Proportion;
  refused_after: Proportion;
  refused_p_value: number | null;
  verdict: string;
  changes: { scenario_id: string; label: TrialLabel; pattern: string; change: string; before: string[]; after: string[] }[];
}
