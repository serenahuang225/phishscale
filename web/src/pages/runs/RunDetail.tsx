import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ApiError, saveBlob } from "../../api/client";
import { api } from "../../api/endpoints";
import { useAuth } from "../../auth";
import { Badge, Button, Card, ErrorBox, KeyValue, Loading, Modal, PageHeader, ProgressBar, StatusBadge, Tabs } from "../../components/ui";
import { useToast } from "../../components/toast";
import { date, duration, num, shortHash, shortId, usd } from "../../format";
import { useAction, useAsync } from "../../hooks";
import { useLookups } from "../../lookups";
import { TestingPermissionNotice } from "../detectors/TestingPermissionNotice";
import { CompareTab } from "./CompareTab";
import { EvidenceTab } from "./EvidenceTab";
import { ItemsTab } from "./ItemsTab";
import { ReportTab } from "./ReportTab";
import { RetestModal } from "./RetestModal";
import { ScorecardTab } from "./ScorecardTab";
import { finishedCount, isActive, isFinished, RunProgressBar, runTitle } from "./shared";

type TabId = "scorecard" | "compare" | "items" | "evidence" | "report";

export function RunDetail() {
  const { runId = "" } = useParams();
  const { isAdmin, me } = useAuth();
  const lookups = useLookups();
  const toast = useToast();
  const navigate = useNavigate();
  const [tab, setTab] = useState<TabId>("scorecard");
  const [confirmCancel, setConfirmCancel] = useState(false);
  const [retestOpen, setRetestOpen] = useState(false);

  const run = useAsync(() => api.runs.get(runId), [runId], { pollMs: 3000, pollWhile: isActive });
  const baseline = useAsync(() => api.runs.get(run.data?.retest_of ?? ""), [run.data?.retest_of], { enabled: !!run.data?.retest_of });

  const cancel = useAction(async () => {
    const updated = await api.runs.cancel(runId);
    run.setData(updated);
    setConfirmCancel(false);
    toast.success("Run cancelled.");
  });
  const retry = useAction(async () => {
    const result = await api.runs.retryErrors(runId);
    toast.success(`${result.requeued} item${result.requeued === 1 ? "" : "s"} requeued.`);
    await run.reload();
  });
  const download = useAction(async () => {
    const blob = await api.runs.resultsBlob(runId);
    saveBlob(blob, `run-${shortId(runId)}.jsonl`);
  });
  const [approving, setApproving] = useState(false);
  async function approve() {
    setApproving(true);
    try {
      const updated = await api.runs.approve(runId);
      run.setData(updated);
      toast.success("Run approved. The worker will start it.");
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        toast.error(new Error(`${err.message}. Sign in with a different admin key (create one under Organizations with role “admin”).`));
      } else {
        toast.error(err);
      }
    } finally {
      setApproving(false);
    }
  }

  if (run.error && !run.data) {
    return (
      <div className="page">
        <PageHeader title="Run" crumbs={[{ label: "Runs", to: "/runs" }]} />
        <ErrorBox error={run.error} onRetry={run.reload} />
      </div>
    );
  }
  if (!run.data) return <Loading />;

  const r = run.data;
  const s = r.progress?.by_status ?? {};
  const errors = s.error ?? 0;
  const actionError = cancel.error ?? retry.error ?? download.error;
  const isOwnRun = !!me && r.created_by === me.identity;
  const used = (r.progress?.total ?? 0) - (s.pending ?? 0) - (s.cancelled ?? 0);
  const tabs: { id: TabId; label: string }[] = [
    { id: "scorecard", label: "Scorecard" },
    { id: "compare", label: r.retest_of ? "Compare with original" : "Compare" },
    ...(isAdmin ? [{ id: "items" as TabId, label: "Items" }] : []),
    { id: "evidence", label: "Evidence" },
    { id: "report", label: "Report" },
  ];

  return (
    <div className="page">
      <PageHeader
        crumbs={[{ label: "Runs", to: "/runs" }, { label: shortId(r.id) }]}
        title={
          <span className="row">
            {runTitle(r)} <StatusBadge status={r.status} />
            {r.retest_of ? <Badge tone="info">retest</Badge> : null}
          </span>
        }
        subtitle={
          <span>
            {lookups.detectorName(r.detector_id)} on {lookups.corpusLabel(r.corpus_id)}
            {r.retest_of ? (
              <>
                {" · Retest of "}
                <Link to={`/runs/${r.retest_of}`}>{baseline.data ? runTitle(baseline.data) : shortId(r.retest_of)}</Link>
              </>
            ) : null}
          </span>
        }
        actions={
          <>
            {r.status === "completed" ? <Button onClick={() => navigate(`/cost-curve?runs=${r.id}`)}>Add to cost curve</Button> : null}
            {isAdmin ? (
              <>
                {isFinished(r) ? <Button onClick={() => setRetestOpen(true)}>Retest</Button> : null}
                <Button onClick={() => void download.run()} loading={download.busy}>
                  Download results
                </Button>
                {errors > 0 && r.status !== "cancelled" ? (
                  <Button onClick={() => void retry.run()} loading={retry.busy}>
                    Retry {errors} error{errors === 1 ? "" : "s"}
                  </Button>
                ) : null}
                {isActive(r) ? (
                  <Button variant="danger" onClick={() => setConfirmCancel(true)}>
                    Cancel run
                  </Button>
                ) : null}
              </>
            ) : null}
          </>
        }
      />
      <ErrorBox error={actionError} />

      {r.status === "awaiting_approval" && lookups.detector(r.detector_id)?.kind === "mailbox" ? <TestingPermissionNotice /> : null}
      {r.status === "awaiting_approval" ? (
        <div className="notice warning">
          <div className="row between">
            <div className="stack tight">
              <strong>This run needs a second person's approval before any email is sent or scored.</strong>
              <span className="small">
                Created by {r.created_by_name ?? "unknown"} on {date(r.created_at)} ·{" "}
                {isOwnRun ? "You created it, so a different admin has to approve it." : "Check the detector, corpus and budget below, then approve."}
              </span>
            </div>
            {isAdmin ? (
              <Button variant="primary" onClick={() => void approve()} loading={approving} disabled={isOwnRun} title={isOwnRun ? "The creator cannot approve their own run" : undefined}>
                Approve run
              </Button>
            ) : null}
          </div>
        </div>
      ) : null}
      {r.status === "stopped" ? (
        <div className="notice warning">
          <strong>Stopped early.</strong> {r.stop_reason ?? "A budget or scope limit was reached."} Results collected before the stop are kept and
          scored below.
        </div>
      ) : null}

      <div className="grid cols-2">
        <Card title="Progress" hint={isActive(r) && r.status !== "awaiting_approval" ? "Updates every 3 seconds" : undefined}>
          <div className="stack">
            <RunProgressBar progress={r.progress} />
            <div className="row small num">
              <strong>
                {finishedCount(r.progress).toLocaleString()} / {(r.progress?.total ?? 0).toLocaleString()}
              </strong>
              <span className="muted">items finished</span>
            </div>
            <div className="row small">
              {Object.entries(s).map(([status, count]) => (
                <span key={status} className="muted num">
                  {status.replace(/_/g, " ")} {count?.toLocaleString()}
                </span>
              ))}
            </div>
            <KeyValue
              items={[
                ["Created", date(r.created_at)],
                ["Started", date(r.started_at)],
                ["Finished", date(r.finished_at)],
                ["Duration", r.started_at ? duration(r.started_at, r.finished_at) : "—"],
              ]}
            />
            {r.error ? <div className="error-box">{r.error}</div> : null}
            {r.status === "queued" ? <div className="notice info">Waiting for the worker. Start it with “uv run phishscale worker”.</div> : null}
          </div>
        </Card>
        <Card title="Controls" hint="Who started this run, who approved it, and the limits it runs under.">
          <div className="stack">
            <KeyValue
              items={[
                ["Created by", r.created_by_name ?? "—"],
                [
                  "Approval",
                  r.approval_required ? (
                    r.approved_by_name ? (
                      <span>
                        Approved by {r.approved_by_name} · {date(r.approved_at)}
                      </span>
                    ) : r.status === "awaiting_approval" ? (
                      <Badge tone="warning">waiting</Badge>
                    ) : (
                      <span className="muted">not approved</span>
                    )
                  ) : (
                    <span className="muted">not required for this detector kind</span>
                  ),
                ],
                ["Item budget", r.budget_items ? `${num(used)} of ${num(r.budget_items)} used` : "no limit"],
                ["Spend budget", r.budget_usd ? `${usd(r.spent_usd)} of ${usd(r.budget_usd)}` : r.spent_usd ? `${usd(r.spent_usd)} spent · no limit` : "no limit"],
              ]}
            />
            {r.budget_items ? (
              <ProgressBar
                label="Item budget used"
                segments={[
                  { value: Math.min(used, r.budget_items), color: "var(--accent)", title: `${used} used` },
                  { value: Math.max(0, r.budget_items - used), color: "var(--line)", title: "remaining" },
                ]}
              />
            ) : null}
            {r.budget_usd ? (
              <ProgressBar
                label="Spend budget used"
                segments={[
                  { value: Math.min(r.spent_usd, r.budget_usd), color: "var(--warn)", title: usd(r.spent_usd) },
                  { value: Math.max(0, r.budget_usd - r.spent_usd), color: "var(--line)", title: "remaining" },
                ]}
              />
            ) : null}
          </div>
        </Card>
      </div>

      <Card title="Provenance" hint="Everything needed to reproduce this score.">
        <KeyValue
          items={[
            ["Detector", <Link to={`/detectors/${r.detector_id}`}>{lookups.detectorName(r.detector_id)}</Link>],
            ["Corpus", <Link to={`/corpora/${r.corpus_id}`}>{lookups.corpusLabel(r.corpus_id)}</Link>],
            ["Organization", lookups.orgName(r.org_id)],
            ["Corpus hash", <code title={r.corpus_hash}>{shortHash(r.corpus_hash)}</code>],
            ["Detector config hash", <code title={r.detector_config_hash}>{shortHash(r.detector_config_hash)}</code>],
            ["Scoring version", <code>{r.scoring_version}</code>],
            ["Code version", <code>{r.code_version}</code>],
            ["Splits / views", `${r.splits.join(", ")} · ${r.views.join(", ")}`],
            ["Sample size / seed", `${r.sample_size ?? "all"} · ${r.seed}`],
            ["Concurrency", String(r.concurrency)],
            ["Filters", <code className="small">{JSON.stringify(r.filters)}</code>],
          ]}
        />
      </Card>

      <Tabs tabs={tabs} value={tab} onChange={setTab} />
      {tab === "scorecard" ? <ScorecardTab run={r} /> : null}
      {tab === "compare" ? <CompareTab run={r} /> : null}
      {tab === "items" && isAdmin ? <ItemsTab run={r} /> : null}
      {tab === "evidence" ? <EvidenceTab run={r} /> : null}
      {tab === "report" ? <ReportTab run={r} /> : null}

      {retestOpen ? <RetestModal run={r} open={retestOpen} onClose={() => setRetestOpen(false)} /> : null}

      <Modal
        open={confirmCancel}
        title="Cancel this run?"
        onClose={() => setConfirmCancel(false)}
        footer={
          <>
            <Button onClick={() => setConfirmCancel(false)}>Keep it</Button>
            <Button variant="danger" loading={cancel.busy} onClick={() => void cancel.run()}>
              Cancel run
            </Button>
          </>
        }
      >
        <p>
          {r.status === "awaiting_approval"
            ? "The run hasn't started, so nothing has been sent. Cancelling withdraws it."
            : "Items not yet scored will be marked cancelled. Results already collected stay available. A cancelled run can't be resumed; start a new run instead."}
        </p>
      </Modal>
    </div>
  );
}
