import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api/endpoints";
import { ITEM_STATUSES, type ItemStatus, type Run, type RunItem } from "../../api/types";
import { Badge, Card, ErrorBox, Field, Loading, Modal, Pagination, StatusBadge, Table, VerdictBadge, type Column } from "../../components/ui";
import { ms, num } from "../../format";
import { useAsync } from "../../hooks";

const LIMIT = 100;

export function ItemsTab({ run }: { run: Run }) {
  const [status, setStatus] = useState<ItemStatus | "">("");
  const [flagged, setFlagged] = useState<"" | "true" | "false">("");
  const [offset, setOffset] = useState(0);
  const [open, setOpen] = useState<RunItem | null>(null);

  const items = useAsync(
    () =>
      api.runs.items(run.id, {
        status: status || undefined,
        flagged: flagged === "" ? undefined : flagged === "true",
        offset,
        limit: LIMIT,
      }),
    [run.id, status, flagged, offset],
  );

  const columns: Column<RunItem>[] = [
    {
      key: "id",
      header: "Email",
      render: (i) => (
        <Link className="mono small" to={`/corpora/${run.corpus_id}/emails/${i.email_id}`} onClick={(e) => e.stopPropagation()}>
          {i.external_id}
        </Link>
      ),
    },
    { key: "label", header: "Label", render: (i) => <Badge tone={i.label === "phish" ? "danger" : "success"}>{i.label}</Badge> },
    { key: "view", header: "View", render: (i) => i.view },
    { key: "status", header: "Status", render: (i) => <StatusBadge status={i.status} /> },
    { key: "verdict", header: "Verdict", render: (i) => <VerdictBadge flagged={i.flagged} /> },
    { key: "score", header: "Score", align: "right", render: (i) => <span className="num">{i.score === null ? "—" : num(i.score, 3)}</span> },
    { key: "lat", header: "Latency", align: "right", render: (i) => <span className="num nowrap">{ms(i.latency_ms)}</span> },
    {
      key: "tok",
      header: "Tokens",
      align: "right",
      render: (i) => <span className="num">{i.tokens_in === null && i.tokens_out === null ? "—" : `${num(i.tokens_in)} / ${num(i.tokens_out)}`}</span>,
    },
    { key: "att", header: "Tries", align: "right", render: (i) => <span className="num">{i.attempts}</span> },
    {
      key: "err",
      header: "Error",
      render: (i) =>
        i.error ? (
          <span className="small truncate" style={{ display: "inline-block", maxWidth: 220, color: "var(--bad)" }} title={i.error}>
            {i.error}
          </span>
        ) : null,
    },
  ];

  return (
    <Card flush>
      <div className="card-body">
        <div className="row">
          <Field label="Status">
            {(id) => (
              <select
                id={id}
                className="select"
                value={status}
                onChange={(e) => {
                  setStatus(e.target.value as ItemStatus | "");
                  setOffset(0);
                }}
              >
                <option value="">Any status</option>
                {ITEM_STATUSES.map((s) => (
                  <option key={s} value={s}>
                    {s.replace(/_/g, " ")}
                  </option>
                ))}
              </select>
            )}
          </Field>
          <Field label="Verdict">
            {(id) => (
              <select
                id={id}
                className="select"
                value={flagged}
                onChange={(e) => {
                  setFlagged(e.target.value as "" | "true" | "false");
                  setOffset(0);
                }}
              >
                <option value="">Any verdict</option>
                <option value="true">Flagged</option>
                <option value="false">Allowed</option>
              </select>
            )}
          </Field>
          <span className="spacer" />
          <span className="small muted">Click a row to see the detector's raw response.</span>
        </div>
      </div>
      {items.error ? (
        <div className="card-body">
          <ErrorBox error={items.error} onRetry={items.reload} />
        </div>
      ) : !items.data ? (
        <Loading />
      ) : (
        <>
          <Table
            columns={columns}
            rows={items.data.items}
            rowKey={(i) => i.id}
            onRowClick={setOpen}
            empty={<div className="card-body muted">No items match these filters.</div>}
          />
          <Pagination offset={offset} limit={LIMIT} total={items.data.total} onChange={setOffset} />
        </>
      )}
      <Modal open={!!open} title={open ? `${open.external_id} · ${open.view}` : ""} onClose={() => setOpen(null)} wide>
        {open ? (
          <div className="stack">
            <div className="row">
              <StatusBadge status={open.status} />
              <VerdictBadge flagged={open.flagged} />
              <span className="small muted">
                {open.attempts} attempt{open.attempts === 1 ? "" : "s"}
              </span>
            </div>
            {open.error ? <div className="error-box">{open.error}</div> : null}
            <pre className="code-block">{JSON.stringify(open.raw_verdict, null, 2)}</pre>
          </div>
        ) : null}
      </Modal>
    </Card>
  );
}
