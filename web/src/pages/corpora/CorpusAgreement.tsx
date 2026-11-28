import { api } from "../../api/endpoints";
import type { KappaPair } from "../../api/types";
import { Button, Card, EmptyState, ErrorBox, Loading, Stat, Table } from "../../components/ui";
import { kappa, num, pct } from "../../format";
import { useAsync } from "../../hooks";

function kappaTone(value: number | null | undefined): "good" | "warn" | "bad" | undefined {
  if (value === null || value === undefined) return undefined;
  if (value >= 0.6) return "good";
  if (value >= 0.4) return "warn";
  return "bad";
}

function PairsTable({ pairs }: { pairs: KappaPair[] }) {
  return (
    <Table
      columns={[
        { key: "a", header: "Labeler A", render: (p) => p.a },
        { key: "b", header: "Labeler B", render: (p) => p.b },
        { key: "n", header: "Shared emails", align: "right", render: (p) => <span className="num">{num(p.n)}</span> },
        { key: "k", header: "Kappa", align: "right", render: (p) => <span className="num">{kappa(p.kappa)}</span> },
      ]}
      rows={pairs}
      rowKey={(p) => `${p.a}|${p.b}`}
      empty={<EmptyState title="No overlapping labels yet" body="Two people need to label the same emails." />}
    />
  );
}

export function CorpusAgreement({ corpusId }: { corpusId: string }) {
  const agreement = useAsync(() => api.corpora.agreement(corpusId), [corpusId]);
  if (agreement.loading && !agreement.data) return <Loading />;
  if (agreement.error) return <ErrorBox error={agreement.error} onRetry={agreement.reload} />;
  const a = agreement.data;
  if (!a) return null;
  return (
    <div className="stack">
      <div className="row between">
        <p className="muted small">Cohen's kappa: below 0.4 poor · 0.4–0.6 moderate · 0.6–0.8 substantial · above 0.8 near-perfect.</p>
        <Button size="small" loading={agreement.loading} onClick={() => void agreement.reload()}>
          Reload
        </Button>
      </div>
      <Card title="Validity judge vs humans" hint="The judge's valid flag compared with the majority human validity label">
        <div className="tiles">
          <Stat label="Emails compared" value={num(a.judge_validity.n)} />
          <Stat label="Raw agreement" value={pct(a.judge_validity.agreement)} />
          <Stat label="Kappa" value={kappa(a.judge_validity.kappa)} tone={kappaTone(a.judge_validity.kappa)} />
        </div>
        {a.judge_validity.n === 0 ? <p className="small muted" style={{ marginTop: 10 }}>No overlap yet. Hand-label emails that already have a judge verdict.</p> : null}
      </Card>
      <div className="grid cols-2">
        <Card title="Inter-rater: validity" hint={`Mean kappa ${kappa(a.interrater_validity.mean_kappa)}`} flush>
          <PairsTable pairs={a.interrater_validity.pairs} />
        </Card>
        <Card title="Inter-rater: is it phishing" hint={`Mean kappa ${kappa(a.interrater_phish.mean_kappa)}`} flush>
          <PairsTable pairs={a.interrater_phish.pairs} />
        </Card>
      </div>
    </div>
  );
}
