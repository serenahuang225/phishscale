import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../../api/endpoints";
import type { CostCurve, CostCurvePoint, View } from "../../api/types";
import { Button, Card, EmptyState, ErrorBox, Field, Loading, PageHeader, Table, type Column } from "../../components/ui";
import { ago, humanize, ms, num, pct, usd } from "../../format";
import { useAsync } from "../../hooks";
import { useLookups } from "../../lookups";
import { CostCurveChart } from "./CostCurveChart";
import { runTitle } from "./shared";

const TOLERANCE = 0.02;

function sweetSpot(points: CostCurvePoint[]): CostCurvePoint | undefined {
  const scored = points.filter((p) => p.balanced_accuracy !== null);
  if (!scored.length) return undefined;
  const best = Math.max(...scored.map((p) => p.balanced_accuracy as number));
  const near = scored.filter((p) => (p.balanced_accuracy as number) >= best - TOLERANCE);
  const priced = near.filter((p) => p.usd_per_1k_emails !== null);
  if (priced.length) return priced.sort((a, b) => (a.usd_per_1k_emails as number) - (b.usd_per_1k_emails as number))[0];
  const sized = near.filter((p) => p.model_size_b !== null);
  if (sized.length) return sized.sort((a, b) => (a.model_size_b as number) - (b.model_size_b as number))[0];
  return undefined;
}

export function CostCurvePage() {
  const lookups = useLookups();
  const [params, setParams] = useSearchParams();
  const initial = useMemo(() => (params.get("runs") ?? "").split(",").filter(Boolean), []);
  const [selected, setSelected] = useState<string[]>(initial);
  const [view, setView] = useState<View>("raw");
  const [curve, setCurve] = useState<CostCurve | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const runs = useAsync(() => api.runs.list({ status: "completed", limit: 200 }), []);

  async function load(ids = selected) {
    if (!ids.length) return;
    setLoading(true);
    setError(null);
    try {
      setCurve(await api.costCurve(ids, view, 300));
      setParams({ runs: ids.join(",") }, { replace: true });
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (initial.length) void load(initial);
  }, []);

  const spot = curve ? sweetSpot(curve.points) : undefined;
  const unsized = curve ? curve.points.filter((p) => p.model_size_b === null) : [];

  const columns: Column<CostCurvePoint>[] = [
    {
      key: "det",
      header: "Detector",
      render: (p) => (
        <div className="stack tight">
          <Link to={`/runs/${p.run_id}`}>{p.detector_name}</Link>
          {p.run_id === spot?.run_id ? <span className="small" style={{ color: "var(--ok)", fontWeight: 600 }}>sweet spot</span> : null}
        </div>
      ),
    },
    { key: "fam", header: "Family", render: (p) => p.family ?? "—" },
    { key: "size", header: "Size", align: "right", render: (p) => <span className="num">{p.model_size_b === null ? "—" : `${p.model_size_b}B`}</span> },
    { key: "reason", header: "Reasoning", render: (p) => (p.reasoning === null ? "—" : p.reasoning ? "on" : "off") },
    {
      key: "ba",
      header: "Balanced acc.",
      align: "right",
      render: (p) => (
        <span className="num nowrap">
          {p.balanced_accuracy === null ? "—" : p.balanced_accuracy.toFixed(3)}
          {p.balanced_accuracy_ci[0] !== null && p.balanced_accuracy_ci[1] !== null ? (
            <span className="muted small">
              {" "}
              {p.balanced_accuracy_ci[0].toFixed(3)}–{p.balanced_accuracy_ci[1].toFixed(3)}
            </span>
          ) : null}
        </span>
      ),
    },
    { key: "miss", header: "AI miss", align: "right", render: (p) => <span className="num">{pct(p.ai_miss_rate)}</span> },
    { key: "fpr", header: "FPR", align: "right", render: (p) => <span className="num">{pct(p.false_positive_rate, 2)}</span> },
    { key: "tok", header: "Tokens/email", align: "right", render: (p) => <span className="num">{num(p.tokens_per_email)}</span> },
    { key: "lat", header: "Latency p50 / p95", align: "right", render: (p) => <span className="num nowrap">{ms(p.latency_ms_p50)} / {ms(p.latency_ms_p95)}</span> },
    {
      key: "usd",
      header: "$ / 1k emails",
      align: "right",
      render: (p) => (
        <span className="num nowrap">
          {usd(p.usd_per_1k_emails)}
          {p.usd_per_1k_basis ? <span className="muted small"> {humanize(p.usd_per_1k_basis)}</span> : null}
        </span>
      ),
    },
  ];

  return (
    <div className="page">
      <PageHeader title="Cost curve" subtitle="Accuracy against model size and cost, to find the cheapest detector that is good enough." />
      <div className="grid cols-3" style={{ alignItems: "start" }}>
        <Card title="Runs to compare" hint="Completed runs only" flush>
          {runs.error ? (
            <div className="card-body">
              <ErrorBox error={runs.error} onRetry={runs.reload} />
            </div>
          ) : !runs.data ? (
            <Loading />
          ) : !runs.data.length ? (
            <EmptyState title="No completed runs" body="Finish a run first, then compare it here." />
          ) : (
            <div className="stack" style={{ padding: 12, maxHeight: 420, overflow: "auto" }}>
              {runs.data.map((r) => (
                <label key={r.id} className="check" style={{ alignItems: "flex-start" }}>
                  <input
                    type="checkbox"
                    checked={selected.includes(r.id)}
                    onChange={(e) => setSelected((all) => (e.target.checked ? [...all, r.id] : all.filter((x) => x !== r.id)))}
                  />
                  <span className="stack tight" style={{ minWidth: 0 }}>
                    <span>{runTitle(r)}</span>
                    <span className="small muted">
                      {lookups.detectorName(r.detector_id)} · {lookups.corpusLabel(r.corpus_id)} · {ago(r.finished_at)}
                    </span>
                  </span>
                </label>
              ))}
            </div>
          )}
          <div className="pagination">
            <Field label="View">
              {(id) => (
                <select id={id} className="select" value={view} onChange={(e) => setView(e.target.value as View)}>
                  <option value="raw">raw</option>
                  <option value="decoded">decoded</option>
                </select>
              )}
            </Field>
            <Button variant="primary" disabled={!selected.length} loading={loading} onClick={() => void load()}>
              Plot {selected.length || ""} run{selected.length === 1 ? "" : "s"}
            </Button>
          </div>
        </Card>
        <div style={{ gridColumn: "span 2", minWidth: 0 }} className="stack">
          <ErrorBox error={error} />
          <Card title="Balanced accuracy vs model size">
            {loading && !curve ? (
              <Loading label="Computing…" />
            ) : curve ? (
              <CostCurveChart points={curve.points} sweetSpotId={spot?.run_id} />
            ) : (
              <EmptyState title="Pick runs and plot them" body="Use one run per model size, ideally on the same corpus and view." />
            )}
          </Card>
          {spot ? (
            <div className="notice success">
              <strong>Sweet spot: {spot.detector_name}</strong>
              {spot.model_size_b !== null ? ` (${spot.model_size_b}B)` : ""}, balanced accuracy {spot.balanced_accuracy?.toFixed(3)}
              {spot.usd_per_1k_emails !== null ? ` at ${usd(spot.usd_per_1k_emails)} per 1,000 emails` : ""}. Rule: the cheapest point within{" "}
              {TOLERANCE.toFixed(2)} balanced accuracy of the best one (smallest model when no cost is known).
            </div>
          ) : null}
          {unsized.length ? (
            <div className="notice warning">
              Not plotted because the detector has no model size: {unsized.map((p) => p.detector_name).join(", ")}. Set{" "}
              <code>meta.model_size_b</code> on the detector.
            </div>
          ) : null}
        </div>
      </div>
      {curve ? (
        <Card title="All points" flush>
          <Table columns={columns} rows={curve.points} rowKey={(p) => p.run_id} />
        </Card>
      ) : null}
      <p className="small muted">
        Cost per 1,000 emails uses the token prices in the LLM detector config when they are set. Otherwise it uses the detector's{" "}
        <code>meta.gpu_usd_per_hour</code> × <code>meta.gpus</code> × the run's wall-clock time, divided by the items scored. Wall-clock cost depends on
        concurrency and hardware, so compare runs made with the same settings.
      </p>
    </div>
  );
}
