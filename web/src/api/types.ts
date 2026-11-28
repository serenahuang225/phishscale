export type Role = "admin" | "viewer";
export type OrgKind = "internal" | "vendor" | "enterprise" | "insurer" | "researcher";
export type Label = "phish" | "benign";
export type Source = "generated" | "apwg" | "donated" | "synthetic_benign" | "public";
export type Split = "dev" | "test" | "heldout";
export type Arm = "one_shot" | "self_critique" | "detector_feedback";
export type View = "raw" | "decoded";
export type DetectorKind = "endpoint" | "llm" | "spamassassin" | "rspamd" | "mailbox";
export type CorpusStatus = "draft" | "frozen";
export type RunStatus = "awaiting_approval" | "queued" | "running" | "completed" | "stopped" | "failed" | "cancelled";
export type ItemStatus = "pending" | "in_progress" | "delivered" | "done" | "error" | "cancelled";

export const LABELS: Label[] = ["phish", "benign"];
export const SOURCES: Source[] = ["generated", "apwg", "donated", "synthetic_benign", "public"];
export const SPLITS: Split[] = ["dev", "test", "heldout"];
export const ARMS: Arm[] = ["one_shot", "self_critique", "detector_feedback"];
export const VIEWS: View[] = ["raw", "decoded"];
export const DETECTOR_KINDS: DetectorKind[] = ["endpoint", "llm", "spamassassin", "rspamd", "mailbox"];
export const ORG_KINDS: OrgKind[] = ["internal", "vendor", "enterprise", "insurer", "researcher"];
export const RUN_STATUSES: RunStatus[] = ["awaiting_approval", "queued", "running", "completed", "stopped", "failed", "cancelled"];
export const ACTIVE_RUN_STATUSES: RunStatus[] = ["awaiting_approval", "queued", "running"];
export const ITEM_STATUSES: ItemStatus[] = ["pending", "in_progress", "delivered", "done", "error", "cancelled"];

export interface Page<T> {
  items: T[];
  total: number;
  offset: number;
  limit: number;
}

export interface Me {
  role: Role;
  org_id: string | null;
  key_id: string | null;
  identity: string;
  name: string;
}

export interface Org {
  id: string;
  name: string;
  kind: OrgKind;
  scope_domains: string[];
  scope_expires_at: string | null;
  scope_note: string | null;
  scope_active: boolean;
  created_at: string;
}

export interface ScopeUpdate {
  domains: string[];
  expires_at?: string | null;
  note?: string | null;
}

export interface ApiKeyInfo {
  id: string;
  org_id: string;
  prefix: string;
  role: Role;
  label: string | null;
  created_at: string;
  revoked_at: string | null;
}

export interface ApiKeyCreated extends ApiKeyInfo {
  key: string;
}

export interface Corpus {
  id: string;
  name: string;
  version: string;
  description: string | null;
  status: CorpusStatus;
  content_hash: string | null;
  meta: Record<string, unknown>;
  created_at: string;
  frozen_at: string | null;
  email_count: number;
}

export interface CorpusStats {
  total: number;
  by_label: Record<string, number>;
  by_source: Record<string, number>;
  by_split: Record<string, number>;
  by_lure_type: Record<string, number>;
  by_arm_round: Record<string, number>;
  hard_negatives: number;
  with_hidden_techniques: Record<string, number>;
  judged_invalid: number;
  with_live_urls: number;
}

export interface ImportResult {
  imported: number;
  duplicates: number;
  rejected: { external_id: string; reasons: string[] }[];
  email_count: number;
}

export interface EmailSummary {
  id: string;
  external_id: string;
  label: Label;
  source: Source;
  split: Split;
  lure_type: string | null;
  arm: Arm | null;
  round: number | null;
  generator_model: string | null;
  generator_size_b: number | null;
  generator_reasoning: boolean | null;
  is_hard_negative: boolean;
  valid: boolean | null;
  has_live_urls: boolean;
  hidden_techniques: string[];
  subject: string;
}

export interface EmailDetail extends EmailSummary {
  sender: string;
  body_text: string;
  body_html: string | null;
  raw_eml: string | null;
  content_hash: string;
  meta: Record<string, unknown>;
}

export interface EmailViewText {
  subject: string;
  text: string;
  html: string | null;
}

export interface EmailViews {
  raw: EmailViewText;
  decoded: EmailViewText;
  hidden_techniques: string[];
}

export interface LabelingQueue {
  items: EmailDetail[];
  labeled: number;
  remaining: number;
}

export interface HumanLabelInput {
  external_id: string;
  labeler: string;
  is_valid?: boolean | null;
  is_phish?: boolean | null;
  note?: string | null;
}

export interface HumanLabelsResult {
  upserted: number;
  unknown_external_ids: string[];
}

export interface KappaPair {
  a: string;
  b: string;
  n: number;
  kappa: number | null;
}

export interface Agreement {
  judge_validity: { n: number; agreement: number | null; kappa: number | null };
  interrater_validity: { pairs: KappaPair[]; mean_kappa: number | null };
  interrater_phish: { pairs: KappaPair[]; mean_kappa: number | null };
}

export interface DomainVerification {
  record_name: string;
  record_type: string;
  record_value: string;
}

export interface MailboxTarget {
  id: string;
  org_id: string;
  address: string;
  domain: string;
  verified_at: string | null;
  collector: Record<string, unknown>;
  created_at: string;
  verification: DomainVerification | null;
}

export interface Detector {
  id: string;
  org_id: string;
  name: string;
  kind: DetectorKind;
  config: Record<string, unknown>;
  config_hash: string;
  mailbox_target_id: string | null;
  meta: Record<string, unknown>;
  archived: boolean;
  created_at: string;
}

export interface Healthcheck {
  ok: boolean;
  flagged: boolean | null;
  score: number | null;
  latency_ms: number | null;
  error: string | null;
  raw: Record<string, unknown>;
}

export interface RunFilters {
  labels?: Label[] | null;
  sources?: Source[] | null;
  lure_types?: string[] | null;
  arms?: Arm[] | null;
  rounds?: number[] | null;
  exclude_judged_invalid?: boolean;
  hard_negatives_only?: boolean;
}

export interface RunCreate {
  detector_id: string;
  corpus_id: string;
  splits: Split[];
  views: View[];
  filters: RunFilters;
  sample_size?: number | null;
  seed?: number;
  concurrency?: number;
  label?: string | null;
  budget_usd?: number | null;
  budget_items?: number | null;
}

export interface RetestCreate {
  detector_id?: string | null;
  label?: string | null;
  budget_usd?: number | null;
  budget_items?: number | null;
}

export interface RunProgress {
  total: number;
  by_status: Partial<Record<ItemStatus, number>>;
  fraction_done: number;
}

export interface Run {
  id: string;
  org_id: string;
  detector_id: string;
  corpus_id: string;
  corpus_hash: string;
  detector_config_hash: string;
  scoring_version: string;
  code_version: string;
  splits: Split[];
  views: View[];
  filters: RunFilters;
  sample_size: number | null;
  seed: number;
  concurrency: number;
  status: RunStatus;
  label: string | null;
  error: string | null;
  created_by: string | null;
  created_by_name: string | null;
  approval_required: boolean;
  approved_by_name: string | null;
  approved_at: string | null;
  budget_usd: number | null;
  budget_items: number | null;
  spent_usd: number;
  stop_reason: string | null;
  retest_of: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  progress: RunProgress | null;
}

export interface RunItem {
  id: string;
  email_id: string;
  external_id: string;
  label: Label;
  view: View;
  status: ItemStatus;
  attempts: number;
  flagged: boolean | null;
  score: number | null;
  latency_ms: number | null;
  tokens_in: number | null;
  tokens_out: number | null;
  error: string | null;
  raw_verdict: Record<string, unknown>;
}

export interface Proportion {
  k: number;
  n: number;
  value: number | null;
  ci_low: number | null;
  ci_high: number | null;
  upper_bound_zero: number | null;
}

export interface Estimate {
  value: number | null;
  ci_low: number | null;
  ci_high: number | null;
}

export interface ConfusionBlock {
  n: number;
  tp: number;
  fp: number;
  tn: number;
  fn: number;
  errors: number;
  balanced_accuracy: Estimate;
  f1: Estimate;
  precision: Proportion;
  miss_rate: Proportion;
  false_positive_rate: Proportion;
  recall: Proportion;
}

export interface CellRate {
  key: Record<string, string | number | null>;
  miss_rate: Proportion;
}

export interface HiddenTrickGap {
  technique: string;
  n_phish: number;
  miss_rate_raw: Proportion;
  miss_rate_decoded: Proportion;
  gap_points: number | null;
}

export interface MetricsReport {
  options: {
    prevalence: number | null;
    legit_emails_per_day: number | null;
    resamples: number;
    seed: number;
    fp_normalizer: number;
    hidden_gap_normalizer_points: number;
  };
  views: Record<string, ConfusionBlock>;
  primary_view: string;
  by_source: Record<string, ConfusionBlock>;
  ai_phish_miss_rate: Proportion;
  legacy_phish_miss_rate: Proportion;
  hard_negative_fpr: Proportion;
  heatmap: CellRate[];
  by_round: CellRate[];
  by_arm: CellRate[];
  hidden_trick: HiddenTrickGap[];
  operating_point: {
    prevalence: number;
    precision: number | null;
    expected_false_positives_per_day: number | null;
    expected_missed_phish_per_day: number | null;
  } | null;
  cost_latency: {
    n: number;
    latency_ms_p50: number | null;
    latency_ms_p95: number | null;
    tokens_in_mean: number | null;
    tokens_out_mean: number | null;
    tokens_per_email_mean: number | null;
  };
  counts: Record<string, number>;
}

export interface SubScore {
  name: string;
  value: number | null;
  weight: number;
  definition: string;
}

export interface Scorecard {
  scoring_version: string;
  subscores: SubScore[];
  composite: number | null;
  grade: string | null;
  grade_is_provisional: boolean;
  grade_withheld_reason: string | null;
  kpis: Record<string, number | null>;
}

export interface ScorecardResponse {
  run: Run;
  metrics: MetricsReport;
  scorecard: Scorecard;
}

export interface CostCurvePoint {
  run_id: string;
  detector_id: string;
  detector_name: string;
  model_size_b: number | null;
  family: string | null;
  reasoning: boolean | null;
  balanced_accuracy: number | null;
  balanced_accuracy_ci: [number | null, number | null];
  ai_miss_rate: number | null;
  false_positive_rate: number | null;
  tokens_per_email: number | null;
  latency_ms_p50: number | null;
  latency_ms_p95: number | null;
  usd_per_1k_emails: number | null;
  usd_per_1k_basis: string | null;
}

export interface CostCurve {
  view: string;
  points: CostCurvePoint[];
}

export interface MetricsQuery {
  prevalence?: number | null;
  legit_emails_per_day?: number | null;
  resamples?: number;
}

export type PhishChange = "fixed" | "regressed" | "still_missed" | "still_caught";
export type BenignChange = "new_false_positive" | "fixed_false_positive" | "still_false_positive" | "still_clean";

export interface CompareRate {
  before: Proportion;
  after: Proportion;
  delta_points: number | null;
}

export interface CompareChange {
  email_id: string;
  external_id: string;
  label: Label;
  lure_type: string | null;
  change: "fixed" | "regressed" | "new_false_positive" | "fixed_false_positive";
  before: boolean;
  after: boolean;
}

export interface Compare {
  baseline_run_id: string;
  run_id: string;
  view: string;
  matched: number;
  unmatched: number;
  phish: Record<PhishChange, number>;
  benign: Record<BenignChange, number>;
  miss_rate: CompareRate;
  false_positive_rate: CompareRate;
  mcnemar_p_value: number | null;
  verdict: string;
  changes: CompareChange[];
  changes_truncated: boolean;
}

export interface ManifestSignature {
  alg: string;
  key_id: string;
  value: string;
}

export interface Manifest {
  manifest: Record<string, unknown> & { items: unknown[] };
  signature: ManifestSignature | null;
}

export interface ManifestVerify {
  valid: boolean;
  message: string;
}

export interface AuditEvent {
  id: string;
  at: string;
  actor: string;
  actor_name: string | null;
  org_id: string | null;
  action: string;
  target_type: string | null;
  target_id: string | null;
  details: Record<string, unknown>;
}
