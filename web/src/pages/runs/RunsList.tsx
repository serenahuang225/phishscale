import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../../api/endpoints";
import { RUN_STATUSES, type Run, type RunStatus } from "../../api/types";
import { useAuth } from "../../auth";
import { Badge, Button, Card, EmptyState, ErrorBox, Field, Loading, PageHeader, StatusBadge, Table, type Column } from "../../components/ui";
import { ago, duration } from "../../format";
import { useAsync } from "../../hooks";
import { useLookups } from "../../lookups";
import { finishedCount, isActive, RunProgressBar, runTitle, statusLabel } from "./shared";

export function RunsList() {
  const { isAdmin } = useAuth();
  const lookups = useLookups();
  const navigate = useNavigate();
  const [status, setStatus] = useState<RunStatus | "">("");
  const [detectorId, setDetectorId] = useState("");
  const [corpusId, setCorpusId] = useState("");
  const [selected, setSelected] = useState<string[]>([]);

  const runs = useAsync(
    () =>
      api.runs.list({
        status: status || undefined,
        detector_id: detectorId || undefined,
        corpus_id: corpusId || undefined,
        limit: 200,
      }),
    [status, detectorId, corpusId],
    { pollMs: 5000, pollWhile: (data) => !!data?.some((r) => isActive(r)) },
  );

  const awaiting = (runs.data ?? []).filter((r) => r.status === "awaiting_approval").length;

  function toggle(id: string, on: boolean) {
    setSelected((all) => (on ? [...all, id] : all.filter((x) => x !== id)));
  }

  const columns: Column<Run>[] = [
    {
      key: "select",
      header: "",
      width: 32,
      render: (run) =>
        run.status === "completed" ? (
          <input
            type="checkbox"
            aria-label={`Select ${runTitle(run)} for the cost curve`}
            checked={selected.includes(run.id)}
            onClick={(e) => e.stopPropagation()}
            onChange={(e) => toggle(run.id, e.target.checked)}
          />
        ) : null,
    },
    {
      key: "label",
      header: "Run",
      render: (run) => (
        <div className="stack tight">
          <Link to={`/runs/${run.id}`} onClick={(e) => e.stopPropagation()}>
            {runTitle(run)}
          </Link>
          <span className="row">
            <span className="faint small mono">{run.id.slice(0, 8)}</span>
            {run.retest_of ? <Badge tone="info">retest</Badge> : null}
          </span>
        </div>
      ),
    },
    { key: "detector", header: "Detector", render: (run) => lookups.detectorName(run.detector_id) },
    { key: "corpus", header: "Corpus", render: (run) => <span className="mono small">{lookups.corpusLabel(run.corpus_id)}</span> },
    { key: "status", header: "Status", render: (run) => <StatusBadge status={run.status} /> },
    {
      key: "progress",
      header: "Progress",
      width: 180,
      render: (run) => (
        <div className="stack tight">
          <RunProgressBar progress={run.progress} />
          <span className="small muted num">
            {finishedCount(run.progress).toLocaleString()}/{(run.progress?.total ?? 0).toLocaleString()}
            {run.progress?.by_status.error ? ` · ${run.progress.by_status.error} errors` : ""}
          </span>
        </div>
      ),
    },
    { key: "views", header: "Views", render: (run) => run.views.join(", ") },
    { key: "created", header: "Created", render: (run) => <span className="nowrap">{ago(run.created_at)}</span> },
    { key: "duration", header: "Duration", render: (run) => <span className="nowrap num">{run.started_at ? duration(run.started_at, run.finished_at) : "—"}</span> },
  ];

  return (
    <div className="page">
      <PageHeader
        title="Runs"
        subtitle="Each run scores one detector against one frozen corpus."
        actions={
          <>
            <Button disabled={!selected.length} onClick={() => navigate(`/cost-curve?runs=${selected.join(",")}`)}>
              Compare on cost curve{selected.length ? ` (${selected.length})` : ""}
            </Button>
            {isAdmin ? (
              <Button variant="primary" onClick={() => navigate("/runs/new")}>
                New run
              </Button>
            ) : null}
          </>
        }
      />
      {awaiting > 0 && status !== "awaiting_approval" ? (
        <div className="notice warning">
          <div className="row between">
            <span>
              <strong>
                {awaiting} run{awaiting === 1 ? "" : "s"} waiting for approval.
              </strong>{" "}
              A different admin than the person who created the run has to approve it before anything is sent.
            </span>
            <Button size="small" onClick={() => setStatus("awaiting_approval")}>
              Show them
            </Button>
          </div>
        </div>
      ) : null}
      <Card flush>
        <div className="card-body">
          <div className="grid cols-3">
            <Field label="Status">
              {(id) => (
                <select id={id} className="select" value={status} onChange={(e) => setStatus(e.target.value as RunStatus | "")}>
                  <option value="">All statuses</option>
                  {RUN_STATUSES.map((s) => (
                    <option key={s} value={s}>
                      {statusLabel(s)}
                    </option>
                  ))}
                </select>
              )}
            </Field>
            <Field label="Detector">
              {(id) => (
                <select id={id} className="select" value={detectorId} onChange={(e) => setDetectorId(e.target.value)}>
                  <option value="">All detectors</option>
                  {lookups.detectors.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.name}
                    </option>
                  ))}
                </select>
              )}
            </Field>
            <Field label="Corpus">
              {(id) => (
                <select id={id} className="select" value={corpusId} onChange={(e) => setCorpusId(e.target.value)}>
                  <option value="">All corpora</option>
                  {lookups.corpora.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}@{c.version}
                    </option>
                  ))}
                </select>
              )}
            </Field>
          </div>
        </div>
        {runs.error ? (
          <div className="card-body">
            <ErrorBox error={runs.error} onRetry={runs.reload} />
          </div>
        ) : !runs.data ? (
          <Loading />
        ) : (
          <Table
            columns={columns}
            rows={runs.data}
            rowKey={(r) => r.id}
            onRowClick={(r) => navigate(`/runs/${r.id}`)}
            empty={
              <EmptyState
                title="No runs yet"
                body={isAdmin ? "Start a run once you have a frozen corpus and a detector." : "Runs shared with your organization will appear here."}
                action={
                  isAdmin ? (
                    <Button variant="primary" onClick={() => navigate("/runs/new")}>
                      New run
                    </Button>
                  ) : undefined
                }
              />
            }
          />
        )}
      </Card>
    </div>
  );
}
