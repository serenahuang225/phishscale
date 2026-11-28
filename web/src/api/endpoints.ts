import { request } from "./client";
import type {
  Agreement,
  AuditEvent,
  Compare,
  Manifest,
  ManifestVerify,
  RetestCreate,
  ScopeUpdate,
  ApiKeyCreated,
  ApiKeyInfo,
  CostCurve,
  Corpus,
  CorpusStats,
  CorpusStatus,
  Detector,
  DetectorKind,
  EmailDetail,
  EmailSummary,
  EmailViews,
  Healthcheck,
  HumanLabelInput,
  HumanLabelsResult,
  ImportResult,
  ItemStatus,
  Label,
  LabelingQueue,
  MailboxTarget,
  Me,
  MetricsQuery,
  MetricsReport,
  Org,
  OrgKind,
  Page,
  Role,
  Run,
  RunCreate,
  RunItem,
  RunStatus,
  ScorecardResponse,
  Source,
  Split,
} from "./types";

const enc = encodeURIComponent;

export const api = {
  health: () => request<{ status: string; version: string }>("/healthz"),
  me: () => request<Me>("/v1/me"),

  orgs: {
    list: () => request<Org[]>("/v1/orgs"),
    get: (id: string) => request<Org>(`/v1/orgs/${enc(id)}`),
    create: (body: { name: string; kind: OrgKind }) => request<Org>("/v1/orgs", { body }),
    updateScope: (id: string, body: ScopeUpdate) => request<Org>(`/v1/orgs/${enc(id)}/scope`, { method: "PUT", body }),
    keys: (id: string) => request<ApiKeyInfo[]>(`/v1/orgs/${enc(id)}/api-keys`),
    createKey: (id: string, body: { role: Role; label?: string | null }) =>
      request<ApiKeyCreated>(`/v1/orgs/${enc(id)}/api-keys`, { body }),
    revokeKey: (id: string, keyId: string) =>
      request<ApiKeyInfo>(`/v1/orgs/${enc(id)}/api-keys/${enc(keyId)}`, { method: "DELETE" }),
  },

  corpora: {
    list: (status?: CorpusStatus) => request<Corpus[]>("/v1/corpora", { query: { status } }),
    get: (id: string) => request<Corpus>(`/v1/corpora/${enc(id)}`),
    create: (body: { name: string; version: string; description?: string | null; meta?: Record<string, unknown> }) =>
      request<Corpus>("/v1/corpora", { body }),
    remove: (id: string) => request<void>(`/v1/corpora/${enc(id)}`, { method: "DELETE" }),
    stats: (id: string) => request<CorpusStats>(`/v1/corpora/${enc(id)}/stats`),
    importRecords: (id: string, body: { records: Record<string, unknown>[]; default_split?: Split; allowed_link_domains?: string[] }) =>
      request<ImportResult>(`/v1/corpora/${enc(id)}/emails`, { body }),
    upload: (id: string, file: File, format: string, defaultSplit: Split) => {
      const form = new FormData();
      form.append("file", file);
      form.append("format", format);
      form.append("default_split", defaultSplit);
      return request<ImportResult>(`/v1/corpora/${enc(id)}/emails/upload`, { form });
    },
    emails: (
      id: string,
      query: { label?: Label; source?: Source; split?: Split; lure_type?: string; offset?: number; limit?: number },
    ) => request<Page<EmailSummary>>(`/v1/corpora/${enc(id)}/emails`, { query }),
    email: (id: string, emailId: string) => request<EmailDetail>(`/v1/corpora/${enc(id)}/emails/${enc(emailId)}`),
    emailViews: (id: string, emailId: string) =>
      request<EmailViews>(`/v1/corpora/${enc(id)}/emails/${enc(emailId)}/views`),
    freeze: (id: string) => request<Corpus>(`/v1/corpora/${enc(id)}/freeze`, { method: "POST" }),
    labelingQueue: (id: string, query: { labeler: string; label?: Label; source?: Source; limit?: number }) =>
      request<LabelingQueue>(`/v1/corpora/${enc(id)}/labeling-queue`, { query }),
    upsertLabels: (id: string, labels: HumanLabelInput[]) =>
      request<HumanLabelsResult>(`/v1/corpora/${enc(id)}/human-labels`, { body: { labels } }),
    agreement: (id: string) => request<Agreement>(`/v1/corpora/${enc(id)}/agreement`),
    usage: (id: string) => request<{ runs: number }>(`/v1/corpora/${enc(id)}/usage`),
  },

  mailboxTargets: {
    list: (orgId?: string) => request<MailboxTarget[]>("/v1/mailbox-targets", { query: { org_id: orgId } }),
    get: (id: string) => request<MailboxTarget>(`/v1/mailbox-targets/${enc(id)}`),
    create: (body: { org_id: string; address: string; collector: Record<string, unknown> }) =>
      request<MailboxTarget>("/v1/mailbox-targets", { body }),
    verify: (id: string) => request<MailboxTarget>(`/v1/mailbox-targets/${enc(id)}/verify`, { method: "POST" }),
  },

  detectors: {
    list: (query?: { org_id?: string; include_archived?: boolean }) => request<Detector[]>("/v1/detectors", { query }),
    get: (id: string) => request<Detector>(`/v1/detectors/${enc(id)}`),
    create: (body: {
      org_id: string;
      name: string;
      kind: DetectorKind;
      config: Record<string, unknown>;
      mailbox_target_id?: string | null;
      meta?: Record<string, unknown>;
    }) => request<Detector>("/v1/detectors", { body }),
    archive: (id: string) => request<Detector>(`/v1/detectors/${enc(id)}/archive`, { method: "POST" }),
    healthcheck: (id: string) => request<Healthcheck>(`/v1/detectors/${enc(id)}/healthcheck`, { method: "POST" }),
  },

  runs: {
    list: (query?: { org_id?: string; detector_id?: string; corpus_id?: string; status?: RunStatus; limit?: number }) =>
      request<Run[]>("/v1/runs", { query }),
    get: (id: string) => request<Run>(`/v1/runs/${enc(id)}`),
    create: (body: RunCreate) => request<Run>("/v1/runs", { body }),
    cancel: (id: string) => request<Run>(`/v1/runs/${enc(id)}/cancel`, { method: "POST" }),
    approve: (id: string) => request<Run>(`/v1/runs/${enc(id)}/approve`, { method: "POST" }),
    retest: (id: string, body: RetestCreate) => request<Run>(`/v1/runs/${enc(id)}/retest`, { body }),
    compare: (id: string, query?: { baseline?: string; view?: string }) =>
      request<Compare>(`/v1/runs/${enc(id)}/compare`, { query: { ...query } }),
    manifest: (id: string) => request<Manifest>(`/v1/runs/${enc(id)}/manifest`),
    retryErrors: (id: string) => request<{ requeued: number }>(`/v1/runs/${enc(id)}/retry-errors`, { method: "POST" }),
    items: (id: string, query: { status?: ItemStatus; flagged?: boolean; offset?: number; limit?: number }) =>
      request<Page<RunItem>>(`/v1/runs/${enc(id)}/items`, { query }),
    resultsBlob: (id: string) => request<Blob>(`/v1/runs/${enc(id)}/results.jsonl`, { accept: "blob" }),
    metrics: (id: string, query?: MetricsQuery) => request<MetricsReport>(`/v1/runs/${enc(id)}/metrics`, { query: { ...query } }),
    scorecard: (id: string, query?: MetricsQuery) =>
      request<ScorecardResponse>(`/v1/runs/${enc(id)}/scorecard`, { query: { ...query } }),
    reportHtml: (id: string, query?: MetricsQuery) =>
      request<string>(`/v1/runs/${enc(id)}/report`, { query: { ...query }, accept: "text" }),
  },

  verifyManifest: (document: unknown) => request<ManifestVerify>("/v1/manifests/verify", { body: document }),

  audit: {
    list: (query: { org_id?: string; action?: string; target_id?: string; offset?: number; limit?: number }) =>
      request<Page<AuditEvent>>("/v1/audit", { query }),
    actions: () => request<string[]>("/v1/audit/actions"),
  },

  costCurve: (runIds: string[], view = "raw", resamples = 300) =>
    request<CostCurve>("/v1/cost-curve", { query: { run_ids: runIds, view, resamples } }),
};
