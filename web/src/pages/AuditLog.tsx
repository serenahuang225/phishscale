import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api/endpoints";
import type { AuditEvent } from "../api/types";
import { useAuth } from "../auth";
import { Badge, Card, EmptyState, ErrorBox, Field, Loading, PageHeader, Pagination, Table, type Column } from "../components/ui";
import { ago, date } from "../format";
import { useAsync } from "../hooks";
import { useLookups } from "../lookups";

const PREFIXES = ["run.", "org.", "key.", "corpus.", "detector.", "mailbox."];
const LIMIT = 50;

type Tone = "info" | "accent" | "warning" | "success" | "violet" | "neutral" | "danger";

function actionTone(action: string): Tone {
  if (action.endsWith("cancelled") || action.endsWith("revoked") || action.endsWith("deleted") || action.endsWith("archived")) return "danger";
  if (action.startsWith("run.approved")) return "success";
  if (action.startsWith("run.")) return "info";
  if (action.startsWith("key.")) return "warning";
  if (action.startsWith("org.")) return "accent";
  if (action.startsWith("mailbox.")) return "violet";
  return "neutral";
}

function targetPath(event: AuditEvent): string | null {
  if (!event.target_id) return null;
  switch (event.target_type) {
    case "agent":
      return "/agents";
    case "agent_run":
      return event.target_id ? `/agents/runs/${event.target_id}` : null;
    case "run":
      return `/runs/${event.target_id}`;
    case "detector":
      return `/detectors/${event.target_id}`;
    case "corpus":
      return `/corpora/${event.target_id}`;
    case "org":
      return `/orgs/${event.target_id}`;
    case "mailbox_target":
      return "/mailboxes";
    case "api_key":
      return event.org_id ? `/orgs/${event.org_id}` : null;
    default:
      return null;
  }
}

function formatValue(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (Array.isArray(value)) return value.length ? value.map((v) => String(v)).join(", ") : "none";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

function Details({ details }: { details: Record<string, unknown> }) {
  const entries = Object.entries(details);
  if (!entries.length) return <span className="faint">—</span>;
  return (
    <div className="row" style={{ gap: 4 }}>
      {entries.map(([key, value]) => {
        const text = formatValue(value);
        const short = text.length > 40 ? `${text.slice(0, 37)}…` : text;
        return (
          <span key={key} className="badge" title={`${key}: ${text}`}>
            <span className="muted">{key.replace(/_/g, " ")}:</span> <span className="mono">{short}</span>
          </span>
        );
      })}
    </div>
  );
}

export function AuditLog() {
  const { isAdmin } = useAuth();
  const lookups = useLookups();
  const [params, setParams] = useSearchParams();
  const [action, setAction] = useState("");
  const [offset, setOffset] = useState(0);
  const orgId = params.get("org") ?? "";

  const actions = useAsync(() => api.audit.actions(), [], { enabled: isAdmin });
  const events = useAsync(
    () => api.audit.list({ org_id: orgId || undefined, action: action || undefined, offset, limit: LIMIT }),
    [orgId, action, offset],
    { enabled: isAdmin },
  );

  const actionOptions = useMemo(() => {
    const known = actions.data ?? [];
    return [...PREFIXES, ...known.filter((a) => !PREFIXES.includes(a))];
  }, [actions.data]);

  if (!isAdmin) {
    return (
      <div className="page">
        <PageHeader title="Audit log" />
        <div className="notice warning">The audit log needs an admin key.</div>
      </div>
    );
  }

  const columns: Column<AuditEvent>[] = [
    {
      key: "at",
      header: "When",
      render: (e) => (
        <div className="stack tight">
          <span className="nowrap">{ago(e.at)}</span>
          <span className="faint small nowrap">{date(e.at)}</span>
        </div>
      ),
    },
    { key: "actor", header: "Who", render: (e) => <span title={e.actor}>{e.actor_name ?? <span className="mono">{e.actor}</span>}</span> },
    { key: "org", header: "Organization", render: (e) => (e.org_id ? <Link to={`/orgs/${e.org_id}`}>{lookups.orgName(e.org_id)}</Link> : <span className="faint">—</span>) },
    { key: "action", header: "Action", render: (e) => <Badge tone={actionTone(e.action)}>{e.action}</Badge> },
    {
      key: "target",
      header: "Target",
      render: (e) => {
        const path = targetPath(e);
        const text = e.target_type ? `${e.target_type.replace(/_/g, " ")} ${e.target_id?.slice(0, 8) ?? ""}` : "—";
        return path ? (
          <Link to={path} className="nowrap">
            {text}
          </Link>
        ) : (
          <span className="faint">{text}</span>
        );
      },
    },
    { key: "details", header: "Details", render: (e) => <Details details={e.details} /> },
  ];

  return (
    <div className="page">
      <PageHeader title="Audit log" subtitle="Every change to organizations, keys, corpora, detectors, test mailboxes and runs, with who made it." />
      <Card flush>
        <div className="card-body">
          <div className="grid cols-2">
            <Field label="Action">
              {(id) => (
                <select
                  id={id}
                  className="select"
                  value={action}
                  onChange={(e) => {
                    setAction(e.target.value);
                    setOffset(0);
                  }}
                >
                  <option value="">All actions</option>
                  {actionOptions.map((a) => (
                    <option key={a} value={a}>
                      {a.endsWith(".") ? `${a.slice(0, -1)} (all)` : a}
                    </option>
                  ))}
                </select>
              )}
            </Field>
            <Field label="Organization">
              {(id) => (
                <select
                  id={id}
                  className="select"
                  value={orgId}
                  onChange={(e) => {
                    const next = new URLSearchParams(params);
                    if (e.target.value) next.set("org", e.target.value);
                    else next.delete("org");
                    setParams(next);
                    setOffset(0);
                  }}
                >
                  <option value="">All organizations</option>
                  {lookups.orgs.map((o) => (
                    <option key={o.id} value={o.id}>
                      {o.name}
                    </option>
                  ))}
                </select>
              )}
            </Field>
          </div>
        </div>
        {events.error ? (
          <div className="card-body">
            <ErrorBox error={events.error} onRetry={events.reload} />
          </div>
        ) : !events.data ? (
          <Loading />
        ) : (
          <>
            <Table columns={columns} rows={events.data.items} rowKey={(e) => e.id} empty={<EmptyState title="No events match" body="Try clearing the filters." />} />
            <Pagination offset={offset} limit={LIMIT} total={events.data.total} onChange={setOffset} />
          </>
        )}
      </Card>
    </div>
  );
}
