import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../../api/endpoints";
import { LABELS, SOURCES, SPLITS, type Corpus, type EmailSummary, type Label, type Source, type Split } from "../../api/types";
import { Card, EmptyState, ErrorBox, Field, Loading, Pagination, Table, type Column } from "../../components/ui";
import { humanize } from "../../format";
import { useAsync } from "../../hooks";
import { EmailFlags, LabelBadge, TechniqueBadges, armRound } from "./corpusUi";

const LIMIT = 50;

export function CorpusEmails({ corpus }: { corpus: Corpus }) {
  const navigate = useNavigate();
  const [label, setLabel] = useState<Label | "">("");
  const [source, setSource] = useState<Source | "">("");
  const [split, setSplit] = useState<Split | "">("");
  const [lure, setLure] = useState("");
  const [offset, setOffset] = useState(0);
  const stats = useAsync(() => api.corpora.stats(corpus.id), [corpus.id]);
  const emails = useAsync(
    () =>
      api.corpora.emails(corpus.id, {
        label: label || undefined,
        source: source || undefined,
        split: split || undefined,
        lure_type: lure || undefined,
        offset,
        limit: LIMIT,
      }),
    [corpus.id, label, source, split, lure, offset],
  );

  const lures = Object.keys(stats.data?.by_lure_type ?? {}).filter((l) => l !== "none").sort();

  function update<T>(setter: (v: T) => void) {
    return (value: T) => {
      setter(value);
      setOffset(0);
    };
  }

  const columns: Column<EmailSummary>[] = [
    { key: "id", header: "External ID", render: (e) => <span className="mono small nowrap">{e.external_id}</span> },
    { key: "label", header: "Label", render: (e) => <LabelBadge label={e.label} /> },
    { key: "source", header: "Source", render: (e) => <span className="nowrap">{humanize(e.source)}</span> },
    { key: "split", header: "Split", render: (e) => e.split },
    { key: "lure", header: "Lure", render: (e) => <span className="nowrap">{humanize(e.lure_type)}</span> },
    { key: "arm", header: "Arm · round", render: (e) => <span className="nowrap small">{armRound(e.arm, e.round)}</span> },
    { key: "tech", header: "Hidden tricks", render: (e) => <TechniqueBadges techniques={e.hidden_techniques} /> },
    { key: "flags", header: "Flags", render: (e) => <EmailFlags email={e} /> },
    {
      key: "subject",
      header: "Subject",
      render: (e) => (
        <span className="truncate" style={{ display: "block", maxWidth: 280 }} title={e.subject}>
          {e.subject || <span className="faint">(no subject)</span>}
        </span>
      ),
    },
  ];

  return (
    <Card flush>
      <div className="card-body">
        <div className="form-grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(160px, 1fr))" }}>
          <Field label="Label">
            {(id) => (
              <select id={id} className="select" value={label} onChange={(e) => update(setLabel)(e.target.value as Label | "")}>
                <option value="">All labels</option>
                {LABELS.map((l) => (
                  <option key={l} value={l}>
                    {l}
                  </option>
                ))}
              </select>
            )}
          </Field>
          <Field label="Source">
            {(id) => (
              <select id={id} className="select" value={source} onChange={(e) => update(setSource)(e.target.value as Source | "")}>
                <option value="">All sources</option>
                {SOURCES.map((s) => (
                  <option key={s} value={s}>
                    {humanize(s)}
                  </option>
                ))}
              </select>
            )}
          </Field>
          <Field label="Split">
            {(id) => (
              <select id={id} className="select" value={split} onChange={(e) => update(setSplit)(e.target.value as Split | "")}>
                <option value="">All splits</option>
                {SPLITS.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            )}
          </Field>
          <Field label="Lure type">
            {(id) => (
              <select id={id} className="select" value={lure} onChange={(e) => update(setLure)(e.target.value)}>
                <option value="">All lure types</option>
                {lures.map((l) => (
                  <option key={l} value={l}>
                    {humanize(l)}
                  </option>
                ))}
              </select>
            )}
          </Field>
        </div>
      </div>
      {emails.loading && !emails.data ? (
        <Loading />
      ) : emails.error ? (
        <div className="card-body">
          <ErrorBox error={emails.error} onRetry={emails.reload} />
        </div>
      ) : (
        <>
          <Table
            columns={columns}
            rows={emails.data?.items ?? []}
            rowKey={(e) => e.id}
            onRowClick={(e) => navigate(`/corpora/${corpus.id}/emails/${e.id}`)}
            empty={<EmptyState title="No emails match" body={corpus.email_count ? "Try clearing a filter." : "Import emails from the Import tab."} />}
          />
          <Pagination offset={offset} limit={LIMIT} total={emails.data?.total ?? 0} onChange={setOffset} />
        </>
      )}
    </Card>
  );
}
