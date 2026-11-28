import { useState, type FormEvent, type ReactNode } from "react";
import { api } from "../../api/endpoints";
import type { ConfusionBlock, MetricsQuery, Run } from "../../api/types";
import { Badge, Button, Card, EmptyState, ErrorBox, Field, KeyValue, Loading, Stat, Table } from "../../components/ui";
import { estimate, estimateCi, humanize, ms, num, pct, proportion, proportionDetail } from "../../format";
import { useAsync } from "../../hooks";
import { Heatmap } from "./Heatmap";
import { RoundBars } from "./RoundBars";
import { parseNumber } from "./shared";

type Tone = "good" | "warn" | "bad" | undefined;

function rateTone(value: number | null | undefined, warn: number, bad: number): Tone {
  if (value === null || value === undefined) return undefined;
  if (value >= bad) return "bad";
  if (value >= warn) return "warn";
  return "good";
}

function ConfusionCard({ view, block }: { view: string; block: ConfusionBlock }) {
  return (
    <Card title={`${humanize(view)} view`} hint={`${block.n.toLocaleString()} scored · ${block.errors} without a verdict`}>
      <div className="stack">
        <div className="table-wrap">
          <table className="table num" style={{ maxWidth: 360 }}>
            <thead>
              <tr>
                <th />
                <th className="right">Flagged</th>
                <th className="right">Allowed</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>Phishing</td>
                <td className="right">{block.tp.toLocaleString()}</td>
                <td className="right">{block.fn.toLocaleString()}</td>
              </tr>
              <tr>
                <td>Benign</td>
                <td className="right">{block.fp.toLocaleString()}</td>
                <td className="right">{block.tn.toLocaleString()}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <KeyValue
          items={[
            ["Balanced accuracy", <span className="num">{estimate(block.balanced_accuracy)} <span className="muted small">{estimateCi(block.balanced_accuracy)}</span></span>],
            ["F1", <span className="num">{estimate(block.f1)} <span className="muted small">{estimateCi(block.f1)}</span></span>],
            ["Recall", <span className="num">{proportion(block.recall)} <span className="muted small">{proportionDetail(block.recall)}</span></span>],
            ["Precision", <span className="num">{proportion(block.precision)} <span className="muted small">{proportionDetail(block.precision)}</span></span>],
            ["Miss rate", <span className="num">{proportion(block.miss_rate)} <span className="muted small">{proportionDetail(block.miss_rate)}</span></span>],
            ["False-positive rate", <span className="num">{proportion(block.false_positive_rate, 2)} <span className="muted small">{proportionDetail(block.false_positive_rate, 2)}</span></span>],
          ]}
        />
      </div>
    </Card>
  );
}

export function ScorecardTab({ run }: { run: Run }) {
  const [prevalenceText, setPrevalenceText] = useState("");
  const [legitText, setLegitText] = useState("");
  const [resamplesText, setResamplesText] = useState("1000");
  const [applied, setApplied] = useState<MetricsQuery>({ resamples: 1000 });
  const hasResults = (run.progress?.by_status.done ?? 0) + (run.progress?.by_status.error ?? 0) > 0;

  const data = useAsync(() => api.runs.scorecard(run.id, applied), [run.id, JSON.stringify(applied)], { enabled: hasResults });

  function apply(e: FormEvent) {
    e.preventDefault();
    const prevalencePct = parseNumber(prevalenceText);
    setApplied({
      prevalence: prevalencePct !== null && prevalencePct > 0 && prevalencePct < 100 ? prevalencePct / 100 : null,
      legit_emails_per_day: parseNumber(legitText),
      resamples: Math.max(0, Math.min(10000, parseNumber(resamplesText) ?? 1000)),
    });
  }

  if (!hasResults) return <EmptyState title="No results yet" body="Metrics appear once the worker has scored some emails." />;

  const options = (
    <Card>
      <form className="row" style={{ alignItems: "flex-end" }} onSubmit={apply}>
        <Field label="Phishing prevalence (%)" hint="Share of real mail that is phishing">
          {(id) => <input id={id} className="input" type="number" step="any" min={0} max={100} placeholder="e.g. 1" value={prevalenceText} onChange={(e) => setPrevalenceText(e.target.value)} style={{ width: 160 }} />}
        </Field>
        <Field label="Legitimate emails / day">
          {(id) => <input id={id} className="input" type="number" min={1} placeholder="e.g. 100000" value={legitText} onChange={(e) => setLegitText(e.target.value)} style={{ width: 180 }} />}
        </Field>
        <Field label="Bootstrap resamples">
          {(id) => <input id={id} className="input" type="number" min={0} max={10000} value={resamplesText} onChange={(e) => setResamplesText(e.target.value)} style={{ width: 130 }} />}
        </Field>
        <Button type="submit" variant="primary">
          Apply
        </Button>
        <Button onClick={() => void data.reload()} loading={data.loading && !!data.data}>
          Refresh metrics
        </Button>
      </form>
    </Card>
  );

  if (data.error) {
    return (
      <div className="stack">
        {options}
        <ErrorBox error={data.error} onRetry={data.reload} />
      </div>
    );
  }
  if (!data.data) {
    return (
      <div className="stack">
        {options}
        <Loading label="Computing metrics…" />
      </div>
    );
  }

  const { metrics, scorecard } = data.data;
  const k = scorecard.kpis;
  const views = Object.entries(metrics.views);
  const sources = Object.entries(metrics.by_source);

  return (
    <div className="stack" style={{ gap: 16 }}>
      {options}
      {run.status === "running" || run.status === "queued" ? (
        <div className="notice info">The run is still going. These numbers cover the emails scored so far; press Refresh metrics to update.</div>
      ) : null}

      <div className="grid cols-4">
        <div className="tile" style={{ justifyContent: "center" }}>
          <span className="tile-label">Resilience grade</span>
          <span style={{ fontSize: 40, fontWeight: 800, lineHeight: 1 }}>{scorecard.grade ?? "—"}</span>
          <span className="tile-sub num">{scorecard.composite === null ? "not graded" : `${scorecard.composite.toFixed(1)} / 100`}</span>
          {scorecard.grade_withheld_reason ? (
            <span className="small muted">{scorecard.grade_withheld_reason}</span>
          ) : scorecard.grade_is_provisional ? (
            <span>
              <Badge tone="warning">provisional — weights not yet calibrated</Badge>
            </span>
          ) : null}
        </div>
        <div style={{ gridColumn: "span 3", minWidth: 0 }}>
          <div className="tiles">
            {k.ai_miss_rate === null || k.ai_miss_rate === undefined ? (
              <Stat
                label="Phishing miss rate (all sources)"
                value={pct(k.phish_miss_rate)}
                sub={proportionDetail(metrics.views[metrics.primary_view]?.miss_rate)}
                tone={rateTone(k.phish_miss_rate, 0.1, 0.3)}
              />
            ) : (
              <Stat label="AI phishing miss rate" value={pct(k.ai_miss_rate)} sub={proportionDetail(metrics.ai_phish_miss_rate)} tone={rateTone(k.ai_miss_rate, 0.1, 0.3)} />
            )}
            <Stat label="Legacy phishing miss rate" value={pct(k.legacy_miss_rate)} sub={proportionDetail(metrics.legacy_phish_miss_rate)} tone={rateTone(k.legacy_miss_rate, 0.05, 0.15)} />
            <Stat label="False-positive rate" value={pct(k.false_positive_rate, 2)} sub={proportionDetail(metrics.views[metrics.primary_view]?.false_positive_rate, 2)} tone={rateTone(k.false_positive_rate, 0.001, 0.005)} />
            <Stat
              label="Hidden-trick gap"
              value={k.hidden_trick_gap_points === null || k.hidden_trick_gap_points === undefined ? "—" : `${k.hidden_trick_gap_points.toFixed(1)} pts`}
              sub="raw minus decoded miss rate"
              tone={k.hidden_trick_gap_points === null || k.hidden_trick_gap_points === undefined ? undefined : k.hidden_trick_gap_points >= 10 ? "bad" : k.hidden_trick_gap_points >= 3 ? "warn" : "good"}
            />
            <Stat label="Tokens per email" value={num(k.tokens_per_email, 0)} sub="prompt + completion" />
            <Stat label="Latency p50" value={ms(k.latency_ms_p50)} sub={`p95 ${ms(metrics.cost_latency.latency_ms_p95)}`} />
          </div>
        </div>
      </div>

      <Card title="Sub-scores" hint={`Scoring ${scorecard.scoring_version}. Each sub-score runs 0 (worst) to 1 (best); missing ones are left out and the weights renormalized.`} flush>
        <Table
          columns={[
            { key: "name", header: "Component", render: (s) => humanize(s.name) },
            { key: "value", header: "Score", align: "right", render: (s) => <span className="num">{s.value === null ? "—" : s.value.toFixed(3)}</span> },
            { key: "weight", header: "Weight", align: "right", render: (s) => <span className="num">{s.weight.toFixed(2)}</span> },
            { key: "def", header: "Definition", render: (s) => <span className="muted">{s.definition}</span> },
          ]}
          rows={scorecard.subscores}
          rowKey={(s) => s.name}
        />
      </Card>

      <div className={views.length > 1 ? "grid cols-2" : "grid"}>
        {views.map(([view, block]) => (
          <ConfusionCard key={view} view={view} block={block} />
        ))}
      </div>

      <Card title="Miss rate by lure type" hint={`AI-written phishing, ${humanize(metrics.primary_view)} view. Columns are generation arm and rewrite round.`}>
        <Heatmap cells={metrics.heatmap} />
      </Card>

      <div className="grid cols-2">
        <Card title="Miss rate by rewrite round" hint="How fast the filter degrades as the attacker revises.">
          <RoundBars cells={metrics.by_round} />
        </Card>
        <Card title="Hidden-trick gap" hint="Scored raw and decoded. A positive gap means hidden content fooled the filter." flush>
          {metrics.hidden_trick.length ? (
            <Table
              columns={[
                { key: "t", header: "Technique", render: (g) => humanize(g.technique) },
                { key: "n", header: "Phish", align: "right", render: (g) => <span className="num">{g.n_phish}</span> },
                { key: "raw", header: "Raw miss", align: "right", render: (g) => <span className="num" title={proportionDetail(g.miss_rate_raw)}>{proportion(g.miss_rate_raw)}</span> },
                { key: "dec", header: "Decoded miss", align: "right", render: (g) => <span className="num" title={proportionDetail(g.miss_rate_decoded)}>{proportion(g.miss_rate_decoded)}</span> },
                { key: "gap", header: "Gap", align: "right", render: (g) => <strong className="num">{g.gap_points === null ? "—" : `${g.gap_points.toFixed(1)} pts`}</strong> },
              ]}
              rows={metrics.hidden_trick}
              rowKey={(g) => g.technique}
            />
          ) : (
            <div className="card-body muted">Score both the raw and decoded views to measure the gap.</div>
          )}
        </Card>
      </div>

      <div className="grid cols-2">
        <Card title="By source" hint={`${humanize(metrics.primary_view)} view`} flush>
          <Table
            columns={[
              { key: "s", header: "Source", render: ([s]) => humanize(s) },
              { key: "n", header: "Scored", align: "right", render: ([, b]) => <span className="num">{b.n.toLocaleString()}</span> },
              { key: "miss", header: "Miss rate", align: "right", render: ([, b]) => <span className="num" title={proportionDetail(b.miss_rate)}>{proportion(b.miss_rate)}</span> },
              { key: "fpr", header: "FPR", align: "right", render: ([, b]) => <span className="num" title={proportionDetail(b.false_positive_rate, 2)}>{proportion(b.false_positive_rate, 2)}</span> },
            ]}
            rows={sources}
            rowKey={([s]) => s}
            empty={<div className="card-body muted">No source breakdown.</div>}
          />
        </Card>
        <Card title="Operating point and cost">
          <KeyValue
            items={[
              ["Hard-negative FPR", <span className="num">{proportion(metrics.hard_negative_fpr, 2)} <span className="muted small">{proportionDetail(metrics.hard_negative_fpr, 2)}</span></span>],
              ...(metrics.operating_point
                ? ([
                    ["At prevalence", <span className="num">{pct(metrics.operating_point.prevalence, 2)}</span>],
                    ["Precision", <span className="num">{pct(metrics.operating_point.precision)}</span>],
                    ["Expected false positives / day", <span className="num">{num(metrics.operating_point.expected_false_positives_per_day, 1)}</span>],
                    ["Expected missed phish / day", <span className="num">{num(metrics.operating_point.expected_missed_phish_per_day, 1)}</span>],
                  ] as [string, ReactNode][])
                : ([["Operating point", <span className="muted">Enter a prevalence above to see precision and daily counts.</span>]] as [string, ReactNode][])),
              ["Latency p50 / p95", <span className="num">{ms(metrics.cost_latency.latency_ms_p50)} / {ms(metrics.cost_latency.latency_ms_p95)}</span>],
              ["Tokens in / out (mean)", <span className="num">{num(metrics.cost_latency.tokens_in_mean, 0)} / {num(metrics.cost_latency.tokens_out_mean, 0)}</span>],
              ["Tokens per email", <span className="num">{num(metrics.cost_latency.tokens_per_email_mean, 0)}</span>],
              ["Counts", <span className="num small">{Object.entries(metrics.counts).map(([key, v]) => `${humanize(key)} ${v.toLocaleString()}`).join(" · ")}</span>],
            ]}
          />
        </Card>
      </div>
    </div>
  );
}
