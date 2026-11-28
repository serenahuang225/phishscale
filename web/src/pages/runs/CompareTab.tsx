import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api/endpoints";
import type { CompareChange, CompareRate, Run } from "../../api/types";
import { Badge, Card, EmptyState, ErrorBox, Field, Loading, Stat, Table, type Column } from "../../components/ui";
import { ago, pct, proportionDetail } from "../../format";
import { useAsync } from "../../hooks";
import { useLookups } from "../../lookups";
import { FINISHED_STATUSES, runTitle } from "./shared";

const CHANGE_INFO: Record<CompareChange["change"], { label: string; tone: "success" | "danger" | "warning" | "info" }> = {
  regressed: { label: "regressed", tone: "danger" },
  new_false_positive: { label: "new false positive", tone: "warning" },
  fixed: { label: "fixed", tone: "success" },
  fixed_false_positive: { label: "fixed false positive", tone: "info" },
};

function verdictText(flagged: boolean) {
  return flagged ? "flagged" : "allowed";
}

function RateRow({ title, rate, lowerIsBetter }: { title: string; rate: CompareRate; lowerIsBetter: boolean }) {
  const delta = rate.delta_points;
  const good = delta === null || delta === 0 ? undefined : lowerIsBetter ? delta < 0 : delta > 0;
  return (
    <div className="tile">
      <span className="tile-label">{title}</span>
      <span className="tile-value">
        {pct(rate.before.value)} → {pct(rate.after.value)}
      </span>
      <span className="tile-sub">
        {delta === null ? "no data" : (
          <span style={{ color: good === undefined ? undefined : good ? "var(--ok)" : "var(--bad)", fontWeight: 600 }}>
            {delta > 0 ? "+" : ""}
            {delta.toFixed(1)} pts
          </span>
        )}
      </span>
      <span className="tile-sub">Before: {proportionDetail(rate.before)}</span>
      <span className="tile-sub">After: {proportionDetail(rate.after)}</span>
    </div>
  );
}

export function CompareTab({ run }: { run: Run }) {
  const lookups = useLookups();
  const [baselineChoice, setBaselineChoice] = useState<string>(run.retest_of ?? "");
  const [view, setView] = useState<string>("");
  const [filter, setFilter] = useState<CompareChange["change"] | "">("");

  const candidates = useAsync(() => api.runs.list({ corpus_id: run.corpus_id, limit: 200 }), [run.corpus_id]);
  const others = useMemo(
    () => (candidates.data ?? []).filter((r) => r.id !== run.id && FINISHED_STATUSES.includes(r.status)),
    [candidates.data, run.id],
  );
  const baselineRun = (candidates.data ?? []).find((r) => r.id === baselineChoice);
  const commonViews = run.views.filter((v) => !baselineRun || baselineRun.views.includes(v));
  const activeView = view && commonViews.includes(view as never) ? view : commonViews[0] ?? "raw";

  const compare = useAsync(
    () => api.runs.compare(run.id, { baseline: baselineChoice || undefined, view: activeView }),
    [run.id, baselineChoice, activeView],
    { enabled: !!baselineChoice },
  );

  const rows = useMemo(() => (compare.data?.changes ?? []).filter((c) => !filter || c.change === filter), [compare.data, filter]);

  const columns: Column<CompareChange>[] = [
    {
      key: "email",
      header: "Email",
      render: (c) => (
        <Link className="mono small" to={`/corpora/${run.corpus_id}/emails/${c.email_id}`}>
          {c.external_id}
        </Link>
      ),
    },
    { key: "label", header: "Label", render: (c) => <Badge tone={c.label === "phish" ? "danger" : "success"}>{c.label}</Badge> },
    { key: "lure", header: "Lure", render: (c) => (c.lure_type ? c.lure_type.replace(/_/g, " ") : <span className="faint">—</span>) },
    { key: "change", header: "Change", render: (c) => <Badge tone={CHANGE_INFO[c.change].tone}>{CHANGE_INFO[c.change].label}</Badge> },
    {
      key: "verdicts",
      header: "Before → after",
      render: (c) => (
        <span className="small">
          {verdictText(c.before)} → <strong>{verdictText(c.after)}</strong>
        </span>
      ),
    },
  ];

  return (
    <div className="stack" style={{ gap: 16 }}>
      <Card title="Compare with another run" hint="Matches the same emails in both runs and shows what changed, email by email.">
        <div className="form-grid">
          <Field label="Baseline run" hint={run.retest_of ? "This run is a retest; its original run is preselected." : "Finished runs on the same corpus."}>
            {(id) => (
              <select id={id} className="select" value={baselineChoice} onChange={(e) => setBaselineChoice(e.target.value)}>
                <option value="">Choose a run…</option>
                {others.map((r) => (
                  <option key={r.id} value={r.id}>
                    {runTitle(r)} · {lookups.detectorName(r.detector_id)} · {ago(r.created_at)}
                    {r.id === run.retest_of ? " (original)" : ""}
                  </option>
                ))}
              </select>
            )}
          </Field>
          <Field label="View">
            {(id) => (
              <select id={id} className="select" value={activeView} onChange={(e) => setView(e.target.value)}>
                {commonViews.map((v) => (
                  <option key={v} value={v}>
                    {v}
                  </option>
                ))}
              </select>
            )}
          </Field>
        </div>
      </Card>

      {candidates.error ? <ErrorBox error={candidates.error} onRetry={candidates.reload} /> : null}
      {!baselineChoice ? (
        <Card>
          <EmptyState title="Pick a baseline run" body={others.length ? "Choose a finished run on the same corpus to compare against." : "No other finished runs on this corpus yet. Use Retest to create one."} />
        </Card>
      ) : compare.error ? (
        <ErrorBox error={compare.error} onRetry={compare.reload} />
      ) : !compare.data ? (
        <Loading label="Comparing runs…" />
      ) : (
        <>
          <div className={`notice ${compare.data.phish.fixed > compare.data.phish.regressed ? "success" : compare.data.phish.regressed > compare.data.phish.fixed ? "warning" : "info"}`}>
            <strong>{compare.data.verdict}</strong>{" "}
            <span className="muted small">
              {compare.data.matched.toLocaleString()} emails matched in the {compare.data.view} view
              {compare.data.unmatched ? ` · ${compare.data.unmatched.toLocaleString()} without a verdict in one of the runs` : ""}
              {compare.data.mcnemar_p_value !== null && !compare.data.verdict.includes("McNemar") ? ` · McNemar p = ${compare.data.mcnemar_p_value.toPrecision(3)}` : ""}
            </span>
          </div>

          <div className="grid cols-2">
            <Card title="Phishing emails">
              <div className="tiles">
                <Stat label="Fixed" value={compare.data.phish.fixed} sub="missed before, caught now" tone={compare.data.phish.fixed ? "good" : undefined} />
                <Stat label="Regressed" value={compare.data.phish.regressed} sub="caught before, missed now" tone={compare.data.phish.regressed ? "bad" : undefined} />
                <Stat label="Still missed" value={compare.data.phish.still_missed} tone={compare.data.phish.still_missed ? "warn" : undefined} />
                <Stat label="Still caught" value={compare.data.phish.still_caught} />
              </div>
            </Card>
            <Card title="Genuine mail">
              <div className="tiles">
                <Stat label="New false positives" value={compare.data.benign.new_false_positive} tone={compare.data.benign.new_false_positive ? "bad" : undefined} />
                <Stat label="Fixed false positives" value={compare.data.benign.fixed_false_positive} tone={compare.data.benign.fixed_false_positive ? "good" : undefined} />
                <Stat label="Still false positive" value={compare.data.benign.still_false_positive} tone={compare.data.benign.still_false_positive ? "warn" : undefined} />
                <Stat label="Still clean" value={compare.data.benign.still_clean} />
              </div>
            </Card>
          </div>

          <div className="grid cols-2">
            <RateRow title="Miss rate (lower is better)" rate={compare.data.miss_rate} lowerIsBetter />
            <RateRow title="False-positive rate (lower is better)" rate={compare.data.false_positive_rate} lowerIsBetter />
          </div>

          <Card
            title="Emails that changed"
            hint={compare.data.changes_truncated ? "Showing the first 1,000 changes." : undefined}
            actions={
              <select className="select" aria-label="Filter by change" value={filter} onChange={(e) => setFilter(e.target.value as CompareChange["change"] | "")} style={{ width: "auto" }}>
                <option value="">All changes</option>
                {(Object.keys(CHANGE_INFO) as CompareChange["change"][]).map((c) => (
                  <option key={c} value={c}>
                    {CHANGE_INFO[c].label}
                  </option>
                ))}
              </select>
            }
            flush
          >
            <Table columns={columns} rows={rows} rowKey={(c) => c.email_id} empty={<EmptyState title="No changed verdicts" body="Every matched email got the same verdict in both runs." />} />
          </Card>
        </>
      )}
    </div>
  );
}
