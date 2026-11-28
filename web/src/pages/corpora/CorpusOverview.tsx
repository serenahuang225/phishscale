import { api } from "../../api/endpoints";
import type { Corpus } from "../../api/types";
import { Card, ErrorBox, Loading, Stat } from "../../components/ui";
import { num } from "../../format";
import { useAsync } from "../../hooks";
import { BarList } from "./corpusUi";

export function CorpusOverview({ corpus, isAdmin }: { corpus: Corpus; isAdmin: boolean }) {
  const stats = useAsync(() => api.corpora.stats(corpus.id), [corpus.id, corpus.email_count, corpus.status]);
  const usage = useAsync(() => api.corpora.usage(corpus.id), [corpus.id], { enabled: isAdmin });

  if (stats.loading && !stats.data) return <Loading />;
  if (stats.error) return <ErrorBox error={stats.error} onRetry={stats.reload} />;
  const s = stats.data;
  if (!s) return null;
  const heldout = s.by_split.heldout ?? 0;

  return (
    <div className="stack">
      <div className="tiles">
        <Stat label="Emails" value={num(s.total)} sub={isAdmin && usage.data ? `used by ${num(usage.data.runs)} run${usage.data.runs === 1 ? "" : "s"}` : undefined} />
        <Stat label="Phishing" value={num(s.by_label.phish ?? 0)} />
        <Stat label="Benign" value={num(s.by_label.benign ?? 0)} />
        <Stat label="Hard negatives" value={num(s.hard_negatives)} sub="benign look-alikes" />
        <Stat label="Judged invalid" value={num(s.judged_invalid)} tone={s.judged_invalid ? "warn" : undefined} sub="excluded from runs by default" />
        <Stat label="Live-URL emails" value={num(s.with_live_urls)} tone={s.with_live_urls ? "warn" : undefined} sub="links replaced before external detectors" />
      </div>
      {heldout > 0 ? (
        <div className="notice info">
          {num(heldout)} email{heldout === 1 ? " is" : "s are"} in the heldout split. The heldout split is never sent to external detectors (partner endpoints or test mailboxes), so it stays usable for certification.
        </div>
      ) : null}
      {s.total === 0 ? <div className="notice warning">This corpus is empty. Import emails before freezing it.</div> : null}
      <div className="grid cols-2">
        <Card title="By source">
          <BarList data={s.by_source} total={s.total} />
        </Card>
        <Card title="By split">
          <BarList data={s.by_split} total={s.total} />
        </Card>
        <Card title="By lure type">
          <BarList data={s.by_lure_type} total={s.total} />
        </Card>
        <Card title="By arm and round" hint="Generated phishing only">
          <BarList data={s.by_arm_round} total={s.total} empty="No arm or round metadata" />
        </Card>
        <Card title="Hidden techniques" hint="Detected on import or supplied in the record">
          <BarList data={s.with_hidden_techniques} total={s.total} empty="No hidden techniques detected" />
        </Card>
      </div>
    </div>
  );
}
