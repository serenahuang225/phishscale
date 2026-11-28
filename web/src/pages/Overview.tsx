import { Link, useNavigate } from "react-router-dom";
import { api } from "../api/endpoints";
import { ACTIVE_RUN_STATUSES, type Run } from "../api/types";
import { useAuth } from "../auth";
import { Badge, Button, Card, EmptyState, ErrorBox, Loading, PageHeader, ProgressBar, Stat, StatusBadge, Table } from "../components/ui";
import { ago, duration, shortId } from "../format";
import { useAsync } from "../hooks";
import { useLookups } from "../lookups";

export function progressSegments(run: Run) {
  const s = run.progress?.by_status ?? {};
  return [
    { value: s.done ?? 0, color: "var(--ok)", title: `done ${s.done ?? 0}` },
    { value: s.error ?? 0, color: "var(--bad)", title: `error ${s.error ?? 0}` },
    { value: s.delivered ?? 0, color: "var(--violet)", title: `delivered ${s.delivered ?? 0}` },
    { value: s.in_progress ?? 0, color: "var(--info)", title: `in progress ${s.in_progress ?? 0}` },
    { value: (s.pending ?? 0) + (s.cancelled ?? 0), color: "var(--line)", title: `pending ${s.pending ?? 0}` },
  ];
}

function isActive(run: Run) {
  return ACTIVE_RUN_STATUSES.includes(run.status);
}

export function Overview() {
  const { isAdmin } = useAuth();
  const lookups = useLookups();
  const navigate = useNavigate();
  const runs = useAsync(() => api.runs.list({ limit: 50 }), [], { pollMs: 5000, pollWhile: (d) => !!d?.some(isActive) });

  const all = runs.data ?? [];
  const active = all.filter(isActive).length;
  const awaiting = all.filter((r) => r.status === "awaiting_approval").length;
  const stopped = all.filter((r) => r.status === "stopped").length;
  const completed = all.filter((r) => r.status === "completed").length;
  const failed = all.filter((r) => r.status === "failed").length;
  const frozen = lookups.corpora.filter((c) => c.status === "frozen").length;
  const liveDetectors = lookups.detectors.filter((d) => !d.archived).length;
  const steps = [
    { done: lookups.orgs.length > 0, label: "Create an organization for each design partner (and one internal org for your own baselines)", to: "/orgs" },
    { done: lookups.corpora.length > 0, label: "Create a corpus and import emails", to: "/corpora" },
    { done: frozen > 0, label: "Freeze the corpus so runs are reproducible", to: "/corpora" },
    { done: liveDetectors > 0, label: "Register a detector (LLM, endpoint, Rspamd, SpamAssassin or test mailbox)", to: "/detectors" },
    { done: all.length > 0, label: "Start a run and keep the worker running", to: "/runs/new" },
  ];

  return (
    <div className="page">
      <PageHeader
        title="Overview"
        subtitle="Benchmark runs, data and connections at a glance."
        actions={
          isAdmin ? (
            <>
              <Button onClick={() => navigate("/corpora")}>Corpora</Button>
              <Button onClick={() => navigate("/detectors/new")}>New detector</Button>
              <Button variant="primary" onClick={() => navigate("/runs/new")}>
                New run
              </Button>
            </>
          ) : null
        }
      />
      <div className="tiles">
        <Stat
          label="Active runs"
          value={active}
          sub={awaiting ? `${awaiting} awaiting approval` : active ? "worker must be running" : "none in progress"}
          tone={awaiting ? "warn" : undefined}
        />
        <Stat
          label="Completed runs"
          value={completed}
          sub={[failed ? `${failed} failed` : "", stopped ? `${stopped} stopped by budget` : ""].filter(Boolean).join(" · ") || "of the last 50"}
          tone={failed ? "warn" : undefined}
        />
        <Stat label="Frozen corpora" value={frozen} sub={`${lookups.corpora.length - frozen} draft`} />
        <Stat label="Detectors" value={liveDetectors} sub={`${lookups.orgs.length} organizations`} />
      </div>
      {isAdmin && awaiting ? (
        <div className="notice warning">
          <strong>
            {awaiting} run{awaiting === 1 ? " is" : "s are"} waiting for a second admin's approval.
          </strong>{" "}
          <Link to="/runs">Review them under Runs</Link>. The person who created a run can't approve it.
        </div>
      ) : null}
      {isAdmin && steps.some((s) => !s.done) ? (
        <Card title="Getting started" hint="The concierge pilot in five steps">
          <ol className="stack tight" style={{ margin: 0, paddingLeft: 20 }}>
            {steps.map((s) => (
              <li key={s.label}>
                <span className="row">
                  {s.done ? <Badge tone="success">done</Badge> : <Badge>to do</Badge>}
                  <Link to={s.to}>{s.label}</Link>
                </span>
              </li>
            ))}
          </ol>
        </Card>
      ) : null}
      <Card title="Recent runs" actions={<Link to="/runs">All runs</Link>} flush>
        {runs.error ? (
          <div className="card-body">
            <ErrorBox error={runs.error} onRetry={runs.reload} />
          </div>
        ) : runs.data === undefined ? (
          <Loading />
        ) : (
          <Table
            rows={all.slice(0, 10)}
            rowKey={(r) => r.id}
            onRowClick={(r) => navigate(`/runs/${r.id}`)}
            empty={<EmptyState title="No runs yet" body="Start one after you have a frozen corpus and a detector." />}
            columns={[
              { key: "label", header: "Run", render: (r) => <span>{r.label ?? <span className="mono">{shortId(r.id)}</span>}</span> },
              { key: "detector", header: "Detector", render: (r) => lookups.detectorName(r.detector_id) },
              { key: "corpus", header: "Corpus", render: (r) => <span className="mono small">{lookups.corpusLabel(r.corpus_id)}</span> },
              { key: "status", header: "Status", render: (r) => <StatusBadge status={r.status} /> },
              {
                key: "progress",
                header: "Progress",
                width: 200,
                render: (r) => (
                  <div className="stack tight">
                    <ProgressBar segments={progressSegments(r)} label="run progress" />
                    <span className="small muted num">{Math.round((r.progress?.fraction_done ?? 0) * 100)}% of {r.progress?.total ?? 0}</span>
                  </div>
                ),
              },
              { key: "created", header: "Created", render: (r) => <span className="nowrap">{ago(r.created_at)}</span> },
              { key: "duration", header: "Duration", render: (r) => duration(r.started_at, r.finished_at) },
            ]}
          />
        )}
      </Card>
    </div>
  );
}
